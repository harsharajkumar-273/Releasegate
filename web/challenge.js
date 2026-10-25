'use strict';
// Independent browser arithmetic. All accepted inputs are bounded integers;
// BigInt preserves half-cent boundaries without floating-point rounding.
const ChallengeMath = (() => {
  const specs = {
    checkout: {endpoint:'/api/checkout', result:'charged_cents',
      keys:['subtotal_cents','discount_percent','tax_percent'],
      labels:['Subtotal (cents)','Discount (%)','Tax (%)'], max:[10000000,100,100], min:[0,0,0],
      presets:{incident:[10000,20,10],rounding:[1,50,0],zero:[10000,100,10]},
      explanation:'Apply the discount, then tax the discounted amount. Round the final result to the nearest cent, with half cents rounded up.'},
    refund: {endpoint:'/api/refund', result:'refund_cents',
      keys:['paid_cents','days_used','days_total'],
      labels:['Amount paid (cents)','Days used','Total days'], max:[10000000,366,366], min:[0,0,1],
      presets:{incident:[10000,1,3],rounding:[1,1,2],zero:[10000,30,30]},
      explanation:'Multiply the amount paid by the unused fraction of the period. Round to the nearest cent, with half cents rounded up.'}
  };
  function spec(target) {
    if (!Object.hasOwn(specs,target)) throw new Error('Choose checkout or refunds.');
    return specs[target];
  }
  function values(target,inputs) {
    const s=spec(target), row=s.keys.map(key=>inputs[key]);
    if (row.some((v,i)=>!Number.isSafeInteger(v)||v<s.min[i]||v>s.max[i]))
      throw new Error('Enter whole numbers within the displayed limits.');
    if (target==='refund' && row[1]>row[2]) throw new Error('Days used cannot exceed total days.');
    return row;
  }
  function fraction(target,inputs) {
    const [a,b,c]=values(target,inputs).map(BigInt);
    return target==='checkout' ? [a*(100n-b)*(100n+c),10000n] : [a*(c-b),c];
  }
  function expected(target,inputs) {
    const [n,d]=fraction(target,inputs);
    return Number((2n*n+d)/(2n*d));
  }
  function plausibleWrong(target,inputs) {
    // A controlled demonstration of round-half-to-even, not an agent execution.
    const [n,d]=fraction(target,inputs), q=n/d, r=n%d;
    return Number(q+(2n*r>d || (2n*r===d && q%2n===1n) ? 1n : 0n));
  }
  function fresh(target,rng) {
    const s=spec(target);
    const number=max=>{const bytes=new Uint32Array(1);rng(bytes);return bytes[0]%(max+1);};
    const row=target==='checkout' ? [number(10000000),number(100),number(100)] :
      (()=>{const days=number(365)+1;return [number(10000000),number(days),days];})();
    return Object.fromEntries(s.keys.map((key,i)=>[key,row[i]]));
  }
  return Object.freeze({spec,values,expected,plausibleWrong,fresh});
})();
if (typeof module!=='undefined') module.exports=ChallengeMath;

if (typeof document!=='undefined') (()=>{
  const byId=id=>document.getElementById(id);
  const form=byId('challenge-form');
  let receipt=null;
  const cents=value=>`${value.toLocaleString()} ${value===1?'cent':'cents'}`;
  function clear() {
    receipt=null;byId('challenge-export').disabled=true;
    byId('challenge-results').hidden=true;
    byId('challenge-status').textContent='Ready for your test. Results come from this running application.';
    byId('challenge-batch').replaceChildren();
  }
  function preset(name) {
    const s=ChallengeMath.spec(byId('challenge-target').value);
    s.presets[name].forEach((value,i)=>{byId(`challenge-input-${i}`).value=value;});
    clear();
  }
  function changeTarget() {
    const s=ChallengeMath.spec(byId('challenge-target').value);
    s.keys.forEach((key,i)=>{
      const input=byId(`challenge-input-${i}`);
      byId(`challenge-label-${i}`).textContent=s.labels[i];
      input.min=s.min[i];input.max=s.max[i];
      byId(`challenge-range-${i}`).textContent=`${s.min[i].toLocaleString()}–${s.max[i].toLocaleString()}, whole numbers`;
    });
    byId('challenge-rule').textContent=s.explanation;
    preset('incident');
  }
  async function request(target,inputs) {
    const s=ChallengeMath.spec(target);
    ChallengeMath.values(target,inputs);
    const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),10000);
    try {
      const response=await fetch(s.endpoint,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(inputs),signal:controller.signal});
      if (!response.ok) throw new Error(`The application returned HTTP ${response.status}. This is not a passing test.`);
      const body=await response.json(),actual=body[s.result];
      if (!Number.isSafeInteger(actual)) throw new Error('The application did not return a valid amount.');
      const expected=ChallengeMath.expected(target,inputs);
      return {inputs,expected_cents:expected,actual_cents:actual,passed:actual===expected,
        comparison_cents:ChallengeMath.plausibleWrong(target,inputs)};
    } finally {clearTimeout(timer);}
  }
  async function run(batch=false) {
    if (!form.reportValidity()) return;
    const target=byId('challenge-target').value,s=ChallengeMath.spec(target);
    const inputs=Object.fromEntries(s.keys.map((key,i)=>[key,Number(byId(`challenge-input-${i}`).value)]));
    clear();
    try {ChallengeMath.values(target,inputs);} catch(error) {byId('challenge-status').textContent=error.message;return;}
    byId('challenge-fields').disabled=true;
    byId('challenge-status').textContent=batch?'Testing your input and 7 fresh cases…':'Calling the running application…';
    try {
      const rows=[await request(target,inputs)];
      if (batch) for(let i=0;i<7;i++) rows.push(await request(target,ChallengeMath.fresh(target,b=>crypto.getRandomValues(b))));
      const first=rows[0];
      byId('challenge-expected').textContent=cents(first.expected_cents);
      byId('challenge-actual').textContent=cents(first.actual_cents);
      byId('challenge-comparison').textContent=cents(first.comparison_cents);
      byId('challenge-live-verdict').textContent=first.passed?'PASS':'FAIL';
      byId('challenge-live-verdict').className=first.passed?'pass':'fail';
      byId('challenge-comparison-verdict').textContent=first.comparison_cents===first.expected_cents ?
        'Matches this case. Try the rounding preset.':'Wrong rounding rule exposed.';
      byId('challenge-results').hidden=false;
      byId('challenge-status').textContent=`${rows.filter(row=>row.passed).length}/${rows.length} live checks passed. These checks do not invoke Duo, approve a repair, or change a release.`;
      rows.forEach((row,index)=>{
        const item=document.createElement('p');item.className='hint challenge-case';
        item.textContent=`${index+1}. ${JSON.stringify(row.inputs)} → expected ${row.expected_cents}, received ${row.actual_cents} cents · ${row.passed?'PASS':'FAIL'}`;
        byId('challenge-batch').append(item);
      });
      receipt={schema_version:1,checked_at:new Date().toISOString(),origin:location.origin,
        endpoint:s.endpoint,target,results:rows,passed:rows.every(row=>row.passed),
        comparison_scope:'Browser-only demonstration of a wrong round-half-to-even policy.',
        scope:'Visitor-run HTTP calculation checks. Not CI attestation, Duo execution, or repair approval.'};
      byId('challenge-export').disabled=false;
    } catch(error) {
      byId('challenge-status').textContent=error.name==='AbortError'?'The request timed out. No passing result was recorded.':error.message;
    } finally {byId('challenge-fields').disabled=false;}
  }
  byId('challenge-target').addEventListener('change',changeTarget);
  form.addEventListener('submit',event=>{event.preventDefault();run();});
  form.querySelectorAll('input').forEach(input=>input.addEventListener('input',clear));
  document.querySelectorAll('[data-challenge-preset]').forEach(button=>button.addEventListener('click',()=>preset(button.dataset.challengePreset)));
  byId('challenge-random').addEventListener('click',()=>run(true));
  byId('challenge-export').addEventListener('click',()=>{
    if(!receipt)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(receipt,null,2)],{type:'application/json'}));
    const anchor=document.createElement('a');anchor.href=url;anchor.download='my-repair-challenge.json';anchor.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  changeTarget();
})();
