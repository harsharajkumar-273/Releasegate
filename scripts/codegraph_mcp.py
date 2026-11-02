"""Small bounded MCP stdio client for CodeGraph's read-only reasoning tools."""
import json
import os
from pathlib import Path
import selectors
import subprocess
import tempfile
from scripts.resource_limits import limited
import time

TOOLS = ('codegraph_impact', 'codegraph_callers_callees')


class CodeGraphMCP:
    def __init__(self, command, root, timeout=60):
        self.timeout = timeout
        self.serial = 0
        self.buffer = b''
        self.errors = tempfile.TemporaryFile()
        self.process = subprocess.Popen(limited(command), cwd=root, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=self.errors, bufsize=0,
            env={'PATH':os.environ.get('PATH',''), 'HOME':str(root)})

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=3)
        self.process.stdout.close()
        self.errors.close()

    def request(self, method, params):
        if method not in {'initialize','tools/list','tools/call'}:
            raise ValueError('MCP operation is not allowed')
        if method=='tools/call' and params.get('name') not in TOOLS:
            raise ValueError('Only read-only CodeGraph reasoning tools are allowed')
        self.serial += 1
        payload={'jsonrpc':'2.0','id':self.serial,'method':method,'params':params}
        self.process.stdin.write(json.dumps(payload).encode()+b'\n')
        deadline=time.monotonic()+self.timeout
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            while b'\n' not in self.buffer:
                remaining=deadline-time.monotonic()
                if remaining<=0 or not selector.select(remaining):
                    raise ValueError('CodeGraph MCP timed out')
                chunk=os.read(self.process.stdout.fileno(),65536)
                if not chunk:
                    raise ValueError('CodeGraph MCP closed before responding')
                self.buffer+=chunk
                if len(self.buffer)>1_000_000:
                    raise ValueError('CodeGraph MCP response exceeds budget')
        line,self.buffer=self.buffer.split(b'\n',1)
        reply=json.loads(line)
        if reply.get('id')!=self.serial or reply.get('jsonrpc')!='2.0' or 'error' in reply:
            raise ValueError('CodeGraph MCP returned an invalid response')
        result=reply.get('result')
        if not isinstance(result,dict) or result.get('isError'):
            raise ValueError('CodeGraph MCP tool failed')
        return result

    def context(self, target):
        hello=self.request('initialize',{'protocolVersion':'2024-11-05',
            'capabilities':{},'clientInfo':{'name':'release-recovery','version':'1'}})
        if hello.get('serverInfo',{}).get('name')!='codegraph':
            raise ValueError('Unexpected MCP server')
        self.process.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        available=self.request('tools/list',{})
        names={row.get('name') for row in available.get('tools',[])}
        if not set(TOOLS)<=names:
            raise ValueError('CodeGraph reasoning tools unavailable')
        results=[]
        for name in TOOLS:
            response=self.request('tools/call',{'name':name,'arguments':{'target':target}})
            blocks=response.get('content',[])
            if not blocks or any(row.get('type')!='text' or not isinstance(row.get('text'),str) for row in blocks):
                raise ValueError('Unexpected CodeGraph tool content')
            text='\n'.join(row['text'] for row in blocks)
            if len(text)>40000 or text.startswith(('No symbol','error:')):
                raise ValueError('CodeGraph target context unavailable')
            results.append({'tool':name,'text':text})
        return {'transport':'stdio','server':hello['serverInfo'],
                'tools_called':list(TOOLS),'results':results}


def read_context(cli, root, target):
    client=CodeGraphMCP(['node',str(Path(cli)),'mcp',str(root)],root)
    try:
        return client.context(target)
    finally:
        client.close()
