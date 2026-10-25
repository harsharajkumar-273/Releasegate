"""Compare the independent browser oracle against Python over valid input domains."""
import json
import random
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
NODE=shutil.which('node')


@unittest.skipUnless(NODE,'Node is optional; browser interaction also verifies this feature')
class BrowserOracleTests(unittest.TestCase):
    def node(self,code):
        result=subprocess.run([NODE,'-e',code],cwd=ROOT,text=True,capture_output=True,timeout=15,check=True)
        return json.loads(result.stdout)

    def test_browser_oracle_matches_independent_integer_cases(self):
        rng=random.Random(27)
        rows=[]
        for _ in range(120):
            s,d,t=rng.randrange(10000001),rng.randrange(101),rng.randrange(101)
            rows.append({'target':'checkout','inputs':dict(subtotal_cents=s,discount_percent=d,tax_percent=t),
                         'expected':(s*(100-d)*(100+t)+5000)//10000})
            p,total=rng.randrange(10000001),rng.randrange(1,367);used=rng.randrange(total+1)
            rows.append({'target':'refund','inputs':dict(paid_cents=p,days_used=used,days_total=total),
                         'expected':(2*p*(total-used)+total)//(2*total)})
        output=self.node("const m=require('./web/challenge.js');const rows="+json.dumps(rows)+";console.log(JSON.stringify(rows.map(r=>m.expected(r.target,r.inputs))));")
        self.assertEqual(output,[r['expected'] for r in rows])

    def test_rounding_demonstration_reveals_counterexamples(self):
        output=self.node("""const m=require('./web/challenge.js');
        console.log(JSON.stringify([
          [m.expected('checkout',{subtotal_cents:1,discount_percent:50,tax_percent:0}),m.plausibleWrong('checkout',{subtotal_cents:1,discount_percent:50,tax_percent:0})],
          [m.expected('refund',{paid_cents:1,days_used:1,days_total:2}),m.plausibleWrong('refund',{paid_cents:1,days_used:1,days_total:2})]
        ]));""")
        self.assertEqual(output,[[1,0],[1,0]])

    def test_invalid_inputs_never_reach_oracle(self):
        output=self.node("""const m=require('./web/challenge.js');
        const rows=[['refund',{paid_cents:100,days_used:2,days_total:1}],
        ['refund',{paid_cents:100,days_used:0,days_total:0}],
        ['checkout',{subtotal_cents:true,discount_percent:0,tax_percent:0}],
        ['checkout',{subtotal_cents:1.5,discount_percent:0,tax_percent:0}],
        ['checkout',{subtotal_cents:10000001,discount_percent:0,tax_percent:0}],
        ['unknown',{}]];
        console.log(JSON.stringify(rows.map(([target,input])=>{try{m.expected(target,input);return false;}catch{return true;}})));""")
        self.assertEqual(output,[True]*6)

    def test_fresh_inputs_stay_in_the_declared_domain(self):
        output=self.node("""const m=require('./web/challenge.js');let valid=true;
        for(const target of ['checkout','refund'])for(let i=0;i<100;i++){
          const row=m.fresh(target,b=>{b[0]=i*1234567;});
          try{m.values(target,row);}catch{valid=false;}
        }console.log(JSON.stringify(valid));""")
        self.assertTrue(output)
