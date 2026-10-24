"""Trusted operator API client. Never import this into candidate containers."""
import json
import os
import subprocess
from urllib.error import HTTPError
from urllib.request import Request,build_opener,HTTPRedirectHandler

SHOWCASE=87405874
VALIDATOR=87894424


class GitLabAPIError(RuntimeError):
    def __init__(self,status):
        self.status=status
        super().__init__(f'GitLab API returned HTTP {status}')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


class GitLab:
    def __init__(self,token=None,opener=None):
        if token is None:
            result=subprocess.run(['git','-c','credential.helper=osxkeychain','credential','fill'],
                input='protocol=https\nhost=gitlab.com\nusername=harsharajkumar-273\n\n',
                text=True,capture_output=True,timeout=15,env={**os.environ,'GIT_TERMINAL_PROMPT':'0'})
            if result.returncode:raise RuntimeError('Existing GitLab authentication unavailable')
            fields=dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)
            token=fields.get('password')
        if not token:raise RuntimeError('GitLab authentication unavailable')
        self._token=token
        self._open=opener or build_opener(NoRedirect()).open

    def request(self,path,method='GET',data=None):
        import re
        if not (path=='/user' or re.match(r'^/projects/(87405874|87894424)(?:/|\?|$)',path)):
            raise ValueError('Only the approved Showcase and validator projects are permitted')
        if method not in ('GET','POST'):
            raise ValueError('This operator client cannot change settings, merge, or deploy')
        headers={'PRIVATE-TOKEN':self._token,'Content-Type':'application/json'}
        req=Request('https://gitlab.com/api/v4'+path,method=method,headers=headers,
                    data=None if data is None else json.dumps(data).encode())
        try:
            with self._open(req,timeout=25) as response: raw=response.read(2000001)
        except HTTPError as exc:
            raise GitLabAPIError(exc.code) from None
        if len(raw)>2000000:raise ValueError('GitLab response exceeds limit')
        return json.loads(raw) if raw else {}

    def verify_identity(self):
        user=self.request('/user')
        if user.get('id')!=43176085:raise ValueError('Expected project owner identity')
