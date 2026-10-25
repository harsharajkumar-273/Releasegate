'use strict';
const $ = id => document.getElementById(id);
const money = cents => new Intl.NumberFormat('en-US', {style:'currency', currency:'USD'}).format(cents/100);
const escapeHtml = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let releaseToken = '';
let evidence = null;
let busy = false;
let verificationRunning=false;
let verificationFailed=false;
let verificationPoll=null;
const eventId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), value => value.toString(16).padStart(2,'0')).join('');
const safeUrl = value => {
  try { const url = new URL(value); return url.protocol === 'https:' && url.hostname === 'gitlab.com' ? url.href : '#repair'; }
  catch { return '#repair'; }
};
async function api(path, data) {
  const response = await fetch(path, data ? {method:'POST', headers:{'Content-Type':'application/json','X-Release-Token':releaseToken}, body:JSON.stringify(data)} : {});
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || 'Request failed');
  return body;
}
function showError(error) { $('notice').textContent = error.message; }
function updateControls() {
  $('reverify').disabled=busy || !releaseToken || verificationRunning;
  document.querySelectorAll('[data-scenario]').forEach(button => button.disabled = busy || !releaseToken);
  $('approve').disabled = busy || verificationRunning || verificationFailed || !releaseToken || !evidence?.ready_for_review || !!evidence?.review;
  $('reject').disabled = busy || !releaseToken || !evidence?.available || !!evidence?.review;
}
async function checkout() {
  const result = await api('/api/checkout', {subtotal_cents:10000,discount_percent:20,tax_percent:10});
  $('charge').textContent = money(result.charged_cents);
}
function gate(label, passed, success = 'PASS', failure = 'NOT VERIFIED') {
  return `<div class="gate"><span>${escapeHtml(label)}</span><strong class="${passed?'pass':'pending'}">${escapeHtml(passed?success:failure)}</strong></div>`;
}
async function refreshEvidence() {
  evidence = await api('/api/evidence');
  $('evidence-empty').hidden = evidence.available;
  $('evidence-content').hidden = !evidence.available;
  if (!evidence.available) { updateControls(); return; }
  const {repair,validation,pipeline} = evidence;
  $('repair-status').textContent = `MR !${repair.iid ?? 1} · ${repair.state}`;
  $('gate-status').textContent = evidence.verification_policy_current ? (evidence.independent_ci ? 'Verified in GitLab CI' : 'Verified locally') : 'Historical checks · revalidate';
  $('mr-title').textContent = repair.title;
  $('mr-state').textContent = repair.draft ? 'DRAFT MR' : repair.state.toUpperCase();
  $('commit').textContent = repair.sha;
  $('branches').textContent = `${repair.source_branch} → ${repair.target_branch}`;
  $('collected').textContent = new Date(evidence.collected_at).toLocaleString()+' · snapshot, not live';
  $('evidence-links').innerHTML = `<a href="${safeUrl(repair.url)}" target="_blank" rel="noopener noreferrer">Open merge request ↗</a><a href="${safeUrl(pipeline.url)}" target="_blank" rel="noopener noreferrer">Pipeline ↗</a><a href="/api/evidence" download="repair-evidence.json">Export evidence ↓</a>`;
  $('files').innerHTML = repair.files.map(file => `<div>${escapeHtml(file)}</div>`).join('');
  const stages = validation.stages;
  $('gates').innerHTML = gate('GitLab pipeline',pipeline.status==='success') + gate('Published source matches validation',validation.bound_to_source) + gate('Regression on defective baseline',stages.before.exit_code===1,'FAILS AS EXPECTED') + gate('Regression on repair',stages.after.exit_code===0) + gate('Existing test suite',stages.existing_tests.exit_code===0) + gate(`${validation.property_cases ?? 'Unknown'} independent pricing cases`,stages.contracts.exit_code===0) + gate('Source unchanged in every stage',Object.values(stages).every(stage=>stage.source_unchanged));
  $('scope').textContent = evidence.scope;
  $('review-heading').textContent = evidence.review ? `Candidate ${evidence.review.decision}` : 'Review this exact evidence bundle';
  $('review-state').textContent = evidence.review ? `${new Date(evidence.review.at).toLocaleString()} · ${evidence.review.scope}` : 'This records a local decision. It does not approve the GitLab MR, merge code, or deploy.';
  updateControls();
}
async function refresh() {
  const state = await api('/api/state');
  releaseToken = state.release_token || '';
  $('revision').textContent = state.active_revision;
  $('incidents').innerHTML = state.incidents.slice().reverse().map(incident => `<div class="event"><span class="kind">#${incident.id}</span><div>${escapeHtml(incident.status)}<br><a class="evidence-link" href="/api/incidents/${incident.id}" download="incident-${incident.id}.json">Download incident evidence ↓</a><div class="hint">Local fixture · ${escapeHtml(incident.candidate)}</div></div></div>`).join('') || '<p>No local incidents captured.</p>';
  $('events').innerHTML = state.events.slice().reverse().map(event => `<div class="event"><span class="kind ${escapeHtml(event.kind)}">${escapeHtml(event.kind)}</span><div>${escapeHtml(event.message)}<div class="hint">${escapeHtml(new Date(event.at).toLocaleTimeString())}</div></div></div>`).join('') || '<p>No local events yet.</p>';
  await Promise.all([checkout(), refreshEvidence()]);
  await refreshDeployment();
  updateControls();
}
document.querySelectorAll('[data-scenario]').forEach(button => {
  button.addEventListener('click', async () => {
    busy = true; updateControls(); $('notice').textContent = '';
    try {
      const result = await api('/api/releases', {scenario:button.dataset.scenario,event_id:eventId()});
      $('results').innerHTML = result.results.length ? `<table><thead><tr><th>JOURNEY</th><th>EXPECTED</th><th>CANDIDATE</th><th>RESULT</th></tr></thead><tbody>${result.results.map(row => `<tr><td>${escapeHtml(row.name)}</td><td>${money(row.expected_cents)}</td><td>${money(row.actual_cents)}</td><td class="${row.passed?'pass':'fail'}">${row.passed?'PASS':'FAIL'}</td></tr>`).join('')}</tbody></table>` : '<p>Promotion held: insufficient verification evidence.</p>';
      await refresh();
    } catch (error) { showError(error); }
    finally { busy = false; updateControls(); }
  });
});
for (const decision of ['approved','rejected']) {
  $(decision==='approved'?'approve':'reject').addEventListener('click', async () => {
    busy=true; updateControls();
    try { await api('/api/reviews', {fingerprint:evidence.fingerprint,decision}); await refreshEvidence(); }
    catch(error) { showError(error); }
    finally { busy=false; updateControls(); }
  });
}
$('checkout').addEventListener('click', () => checkout().catch(showError));
$('refresh').addEventListener('click', () => refresh().catch(showError));
async function pollVerification() {
  try {
    const job=await api('/api/verification-jobs');
    verificationRunning=job.status==='running';
    verificationFailed=job.status==='failed';
    $('verification-status').classList.toggle('running',verificationRunning);
    $('verification-status').classList.toggle('failed',verificationFailed);
    $('verification-status').textContent=!releaseToken ? 'Read-only demo. Verification and review run in the trusted local environment.' : verificationRunning ? 'Running real GitLab source fetch and independent Docker validation…' : (job.message || 'No verification job running.');
    if (!verificationRunning) {
      clearInterval(verificationPoll); verificationPoll=null;
      if (job.status==='passed') await refreshEvidence();
    }
    updateControls();
  } catch(error) { clearInterval(verificationPoll); verificationPoll=null; showError(error); }
}
$('reverify').addEventListener('click',async()=>{
  verificationRunning=true;updateControls();
  try {
    await api('/api/verification-jobs',{});
    await pollVerification();
    if (verificationRunning && !verificationPoll) verificationPoll=setInterval(pollVerification,2000);
  } catch(error) {verificationRunning=false;updateControls();showError(error);}
});
refresh().then(pollVerification).then(()=>{
  if (verificationRunning && !verificationPoll) verificationPoll=setInterval(pollVerification,2000);
}).catch(showError);

// Keep navigation aligned with the section in view, including direct links.
const sectionLinks = Array.from(document.querySelectorAll('nav a'));
function selectSection(id) {
  sectionLinks.forEach(link => {
    const selected=link.getAttribute('href')==='#'+id;
    link.classList.toggle('active',selected);
    if (selected) link.setAttribute('aria-current','location');
    else link.removeAttribute('aria-current');
  });
}
selectSection(location.hash.slice(1) || 'overview');
window.addEventListener('hashchange',()=>selectSection(location.hash.slice(1) || 'overview'));
const sectionObserver=new IntersectionObserver(entries=>{
  const visible=entries.filter(entry=>entry.isIntersecting).sort((a,b)=>a.boundingClientRect.top-b.boundingClientRect.top);
  if (visible.length) selectSection(visible[0].target.id);
},{rootMargin:'-10% 0px -55% 0px',threshold:0});
document.querySelectorAll('main section[id]').forEach(section=>sectionObserver.observe(section));

async function refreshDeployment() {
  const deployment=await api('/api/deployment');
  const cloud=deployment.platform==='cloud_run';
  $('environment-badge').textContent=cloud ? 'CLOUD RUN · READ-ONLY VIEW' : 'LOCAL CONTROL ROOM';
  $('cloud-status').textContent=cloud ? 'On Cloud Run' : 'Local preview';
  $('cloud-status').classList.toggle('muted',!cloud);
  $('cloud-hint').textContent=cloud ? (deployment.revision || 'Cloud Run runtime') : 'This instance runs locally';
  $('checkout-environment').textContent=cloud ? 'LIVE CLOUD REQUEST' : 'LIVE LOCAL REQUEST';
  if (!deployment.demo_enabled) {
    $('verification-status').textContent='Read-only demo. Verification and review run in the trusted local environment.';
    $('review-state').textContent='Review controls are disabled on this public view. The owner reviews evidence in the trusted environment.';
  }
  if (cloud) $('footer-scope').textContent='Checkout Release Recovery · Running on Google Cloud Run · Published Duo repair evidence is a dated snapshot. Local simulation controls are disabled.';
}

const DECISIONS = {eligible_for_human_review:['REACHES A HUMAN','pass'], reject:['REJECTED','fail']};
async function refreshTrust() {
  const report = await api('/api/trust');
  $('trust-empty').hidden = report.available;
  if (!report.available) { $('trust-content').innerHTML = ''; return; }
  $('trust-badge').textContent = 'SNAPSHOT · ' + new Date(report.generated_at).toLocaleDateString();
  $('trust-scope').textContent = report.scope;
  $('trust-content').innerHTML = Object.values(report.targets).map(target => {
    const fix = target.subtle_fix;
    const canary = target.canary;
    const rows = target.candidates.map(row => {
      const [label, cls] = DECISIONS[row.decision] || [row.decision, 'pending'];
      return `<tr><td>${escapeHtml(row.candidate)}</td><td class="${row.gate==='pass'?'pass':'fail'}">${escapeHtml(row.gate.toUpperCase())}</td><td class="${row.adversarial==='pass'?'pass':row.adversarial==='fail'?'fail':'pending'}">${escapeHtml(row.adversarial.toUpperCase())}</td><td class="${cls}">${escapeHtml(label)}</td></tr>`;
    }).join('');
    return `<article class="panel"><div class="panel-top"><h3>${escapeHtml(target.title)}</h3><span class="badge">${escapeHtml(target.file)}</span></div>
      ${gate('Canary on correct code: '+canary.correct.failed+' of '+canary.correct.checks+' checks fail', canary.correct.failed===0, 'HEALTHY')}
      ${gate('Canary on seeded defect: '+canary.seeded_defect.failed+' of '+canary.seeded_defect.checks+' checks fail', canary.seeded_defect.failed>0, 'CAUGHT')}
      <div class="table-scroll"><table><thead><tr><th>CANDIDATE PATCH</th><th>GATE</th><th>ADVERSARIAL</th><th>DECISION</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="hint">Plausible-but-wrong fix, ${fix.trials} runs: the differential gate let it through ${fix.gate_let_through} times, the adversarial verifier ${fix.adversarial_let_through} times.</p></article>`;
  }).join('');
}
refreshTrust().catch(showError);

async function refreshIncidentProof() {
  const [trail,rejection] = await Promise.all([api('/api/timeline'),api('/api/rejection-demo')]);
  $('timeline-scope').textContent=(trail.recorded_at ? new Date(trail.recorded_at).toLocaleString()+' · ' : '')+trail.scope;
  $('incident-timeline').innerHTML=trail.stages.map((step,index)=>`<article class="panel"><span class="eyebrow">${index+1} / ${escapeHtml(step.actor)}</span><h3>${escapeHtml(step.name)}</h3><span class="badge">${escapeHtml(step.status.toUpperCase())}</span><p class="hint">${escapeHtml(step.detail)}</p>${step.url ? `<a href="${safeUrl(step.url)}" target="_blank" rel="noopener noreferrer">Inspect evidence ↗</a>` : ''}</article>`).join('');
  $('rejection-demo').innerHTML=rejection.available ? rejection.rows.map(row=>`<div class="event"><div><strong>${escapeHtml(row.target)} · ${escapeHtml(row.candidate)}</strong><p>Incident test: ${row.incident_passes?'PASS':'FAIL'} · Adversarial checks: ${row.adversarial_passed?'PASS':'REJECTED'}</p>${row.counterexamples.map(c=>`<p class="hint counterexample">Input: <code>${escapeHtml(JSON.stringify(Object.fromEntries(row.parameters.map((name,index)=>[name,c.input[index]]))))}</code><br>Expected: <strong>${escapeHtml(JSON.stringify(c.expected))}</strong> · Actual: <strong>${escapeHtml(JSON.stringify(c.actual))}</strong></p>`).join('')}</div></div>`).join('') : '<p>Rejection experiment has not been captured.</p>';
}
refreshIncidentProof().catch(showError);
