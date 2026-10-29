"""Owner-managed project grants. Registry stores hashes; tokens stay in private env files."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
from service.policy import load


def read(path, projects):
    path=Path(path)
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        raise ValueError('Grant registry must be an owner-only regular file')
    with path.open('rb') as stream:raw=stream.read(100_001)
    if len(raw)>100_000:raise ValueError('Grant registry exceeds budget')
    value=json.loads(raw)
    if (not isinstance(value,dict) or set(value)!={'version','grants'} or
            type(value['version']) is not int or value['version']!=1):
        raise ValueError('Unsupported grant registry')
    grants=value['grants']
    if not isinstance(grants,list) or len(grants)>100:raise ValueError('Invalid grant list')
    ids=set();digests=set()
    for row in grants:
        if not isinstance(row,dict) or set(row)!={'id','token_sha256','projects'}:
            raise ValueError('Grant requires identity, digest and explicit projects')
        if not isinstance(row['id'],str) or not re.fullmatch('[A-Za-z0-9_-]{1,80}',row['id']):
            raise ValueError('Invalid grant ID')
        if not isinstance(row['token_sha256'],str) or not re.fullmatch('[0-9a-f]{64}',row['token_sha256']):
            raise ValueError('Invalid token digest')
        allowed=row['projects']
        if (not isinstance(allowed,list) or not allowed or
                any(not isinstance(p,str) or p not in projects for p in allowed) or len(set(allowed))!=len(allowed)):
            raise ValueError('Grant must name registered projects explicitly')
        if row['id'] in ids or row['token_sha256'] in digests:raise ValueError('Duplicate grant')
        ids.add(row['id']);digests.add(row['token_sha256'])
    return value


def principal(header, owner_token, registry):
    if hmac.compare_digest(header.encode(),('Bearer '+owner_token).encode()):
        return {'owner':True,'projects':frozenset()}
    if not header.startswith('Bearer '):return None
    token=header[7:]
    if not 32<=len(token)<=256:return None
    digest=hashlib.sha256(token.encode()).hexdigest()
    for grant in registry['grants']:
        if hmac.compare_digest(digest,grant['token_sha256']):
            return {'owner':False,'projects':frozenset(grant['projects'])}
    return None


@contextmanager
def locked(path):
    lock=Path(str(path)+'.lock')
    lock.parent.mkdir(parents=True,exist_ok=True)
    descriptor=os.open(lock,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        info=os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:raise ValueError('Grant lock must be owner-only')
        fcntl.flock(descriptor,fcntl.LOCK_EX)
        yield
    finally:os.close(descriptor)


def write(path, value):
    path=Path(path)
    descriptor,temporary=tempfile.mkstemp(prefix='.grants-',dir=path.parent)
    try:
        with os.fdopen(descriptor,'w') as stream:
            json.dump(value,stream,indent=2);stream.write('\n');stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
        directory=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        if os.path.exists(temporary):os.unlink(temporary)


def issue(registry, env_file, grant_id, projects, registered):
    registry,env_file=Path(registry),Path(env_file)
    if (not re.fullmatch('[A-Za-z0-9_-]{1,80}',grant_id) or not projects or
            len(set(projects))!=len(projects) or any(p not in registered for p in projects)):
        raise ValueError('Grant requires an ID and explicit registered projects')
    if env_file.resolve() in (registry.resolve(),Path(str(registry)+'.lock').resolve()):
        raise ValueError('Token file must be separate from registry and lock')
    with locked(registry):
        value=read(registry,registered) if registry.exists() else {'version':1,'grants':[]}
        if len(value['grants'])>=100 or any(row['id']==grant_id for row in value['grants']):
            raise ValueError('Grant ID already exists or capacity reached')
        token=secrets.token_hex(32)
        env_file.parent.mkdir(parents=True,exist_ok=True)
        descriptor=os.open(env_file,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            with os.fdopen(descriptor,'w') as stream:
                stream.write('export RECOVERY_API_TOKEN='+token+'\n');stream.flush();os.fsync(stream.fileno())
            value['grants'].append({'id':grant_id,'token_sha256':hashlib.sha256(token.encode()).hexdigest(),'projects':sorted(projects)})
            write(registry,value)
        except BaseException:
            env_file.unlink(missing_ok=True);raise
    return {'id':grant_id,'projects':sorted(projects),'token_saved':True,'scope':'Project repair submission and evidence read only.'}


def revoke(registry, grant_id, registered):
    with locked(registry):
        value=read(registry,registered)
        kept=[row for row in value['grants'] if row['id']!=grant_id]
        if len(kept)==len(value['grants']):raise ValueError('Unknown grant')
        value['grants']=kept;write(registry,value)
    return {'id':grant_id,'revoked':True,'scope':'Effective for subsequent API requests; in-flight work is not cancelled.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy',required=True)
    parser.add_argument('--registry',default='artifacts/client-grants.json')
    commands=parser.add_subparsers(dest='action',required=True)
    create=commands.add_parser('issue');create.add_argument('--id',required=True)
    create.add_argument('--project',action='append',required=True);create.add_argument('--env-file',required=True)
    remove=commands.add_parser('revoke');remove.add_argument('--id',required=True)
    args=parser.parse_args()
    try:
        registered=set(load(args.policy))
        result=(issue(args.registry,args.env_file,args.id,args.project,registered) if args.action=='issue'
                else revoke(args.registry,args.id,registered))
    except (OSError,ValueError,TypeError,KeyError):
        parser.error('Invalid or inaccessible registry/grant; existing credential files are never overwritten')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
