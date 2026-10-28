from pathlib import Path
import sys
import tempfile
import unittest
from scripts.codegraph_mcp import CodeGraphMCP, TOOLS


SERVER = '''
import json,sys
for line in sys.stdin:
 r=json.loads(line)
 if 'id' not in r:continue
 method=r['method']
 if method=='initialize':result={'serverInfo':{'name':'codegraph','version':'test'}}
 elif method=='tools/list':result={'tools':[{'name':n} for n in ['codegraph_impact','codegraph_callers_callees','codegraph_reindex']]}
 else:
  target=r['params']['arguments']['target']
  result={'content':[{'type':'text','text':target}]}
  if target=='fail':result['isError']=True
 response={'jsonrpc':'2.0','id':r['id'],'result':result}
 if r.get('params',{}).get('arguments',{}).get('target')=='wrong-id':response['id']=999
 print(json.dumps(response),flush=True)
'''


class CodeGraphMCPTests(unittest.TestCase):
    def client(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        client=CodeGraphMCP([sys.executable,'-u','-c',SERVER],Path(directory.name),timeout=3)
        self.addCleanup(client.close)
        return client

    def test_discovers_tools_and_calls_only_read_only_allowlist(self):
        client=self.client()
        report=client.context('app/checkout.py#total')
        self.assertEqual(report['tools_called'],list(TOOLS))
        self.assertTrue(all(r['text']=='app/checkout.py#total' for r in report['results']))
        with self.assertRaises(ValueError):client.request('tools/call',{'name':'codegraph_reindex'})
        with self.assertRaises(ValueError):client.request('arbitrary-method',{})

    def test_tool_failure_cannot_become_usable_context(self):
        with self.assertRaisesRegex(ValueError,'tool failed'):self.client().context('fail')

    def test_mismatched_request_identity_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'invalid response'):self.client().context('wrong-id')
