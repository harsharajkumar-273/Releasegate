"""Bounded static Python-route/SQL observations, never proof of runtime behavior."""
import ast
import hashlib
from pathlib import Path
import re


def extract(root, source_identity):
    root=Path(root);nodes=[];edges=[];gaps=[]
    paths=sorted(p for p in root.rglob('*') if p.is_file() and not p.is_symlink()
                 and p.suffix in ('.py','.sql')
                 and not any(x in {'.git','node_modules','artifacts','.venv','__pycache__'} for x in p.relative_to(root).parts))
    if len(paths)>150:gaps.append('Cross-layer file discovery truncated at 150')
    def add(path,line,kind,label,**extra):
        name=path.relative_to(root).as_posix()
        identity=f'{name}:{line}:{kind}:{label}'
        nodes.append({'id':identity,'kind':kind,'label':label,'file':name,'line':line,
                      'file_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                      'source_identity':source_identity,'evidence':'static_observation',**extra})
        return identity
    for path in paths[:150]:
        if path.stat().st_size>200_000:
            gaps.append('Cross-layer file exceeds budget: '+path.relative_to(root).as_posix());continue
        try:text=path.read_text()
        except UnicodeError:continue
        if path.suffix=='.py':
            try:tree=ast.parse(text)
            except SyntaxError:
                gaps.append('Python parse unavailable: '+path.relative_to(root).as_posix());continue
            functions={node.name:node for node in ast.walk(tree) if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))}
            ids={name:add(path,node.lineno,'function',name) for name,node in functions.items()}
            for name,node in functions.items():
                for call in ast.walk(node):
                    if not isinstance(call,ast.Call):continue
                    if isinstance(call.func,ast.Name) and call.func.id in ids:
                        edges.append({'from':ids[name],'to':ids[call.func.id],'kind':'calls','confidence':'static_name_match'})
                    if not (isinstance(call.func,ast.Attribute) and call.func.attr in ('execute','executemany','executescript')):continue
                    if not call.args or not isinstance(call.args[0],ast.Constant) or not isinstance(call.args[0].value,str):continue
                    sql=call.args[0].value
                    statement=add(path,call.lineno,'sql_statement',sql[:300])
                    edges.append({'from':ids[name],'to':statement,'kind':'contains_sql','confidence':'literal_in_function'})
                    if re.match(r'\s*(BEGIN|COMMIT|ROLLBACK)\b',sql,re.I):
                        nodes[-1]['kind']='transaction_statement'
                    match=re.search(r'\b(?:INTO|FROM|UPDATE)\s+([A-Za-z_]\w*)',sql,re.I)
                    if match:nodes[-1]['table_reference']=match.group(1).lower()
            for node in ast.walk(tree):
                if not isinstance(node,ast.Dict):continue
                for key,value in zip(node.keys,node.values):
                    if (isinstance(key,ast.Constant) and isinstance(key.value,str) and key.value.startswith('/')
                            and isinstance(value,ast.Name) and value.id in ids):
                        route=add(path,key.lineno,'route',key.value)
                        edges.append({'from':route,'to':ids[value.id],'kind':'declares_handler','confidence':'literal_route_mapping'})
            for name,node in functions.items():
                for decorator in node.decorator_list:
                    if (isinstance(decorator,ast.Call) and isinstance(decorator.func,ast.Attribute)
                            and decorator.func.attr in ('route','post','get','put','delete','patch') and decorator.args
                            and isinstance(decorator.args[0],ast.Constant) and isinstance(decorator.args[0].value,str)):
                        route=add(path,decorator.lineno,'route',decorator.args[0].value)
                        edges.append({'from':route,'to':ids[name],'kind':'declares_handler','confidence':'decorator_shape_only'})
        else:
            # Intentionally a narrow SQL recognizer, not a complete SQL parser.
            for match in re.finditer(r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_]\w*)\s*\((.*?)\)\s*;',text,re.I|re.S):
                table=match.group(1).lower();line=text[:match.start()].count('\n')+1
                table_id=add(path,line,'table',table)
                for constraint in re.finditer(r'\b(UNIQUE|PRIMARY\s+KEY)\s*\(([^)]+)\)',match.group(2),re.I):
                    columns=[x.strip().lower() for x in constraint.group(2).split(',')]
                    if not all(re.fullmatch(r'[A-Za-z_]\w*',column) for column in columns):continue
                    constraint_line=text[:match.start(2)+constraint.start()].count('\n')+1
                    identifier=add(path,constraint_line,'unique_constraint',table+':'+','.join(columns),table=table,columns=columns)
                    edges.append({'from':table_id,'to':identifier,'kind':'declares_constraint','confidence':'limited_sql_pattern'})
    tables={}
    for node in nodes:
        if node['kind']=='table':tables.setdefault(node['label'],[]).append(node['id'])
    for node in nodes:
        if node.get('table_reference') in tables:
            for table_id in tables[node['table_reference']]:
                edges.append({'from':node['id'],'to':table_id,
                              'kind':'references_table','confidence':'table_name_match_not_database_resolution'})
    kept=nodes[:300];ids={node['id'] for node in kept}
    kept_edges=[edge for edge in edges if edge['from'] in ids and edge['to'] in ids]
    return {'schema_version':1,'source_identity':source_identity,'nodes':kept,
            'edges':kept_edges[:500],'truncated':len(nodes)>300 or len(edges)>500,'gaps':gaps,
            'scope':'Bounded Python literal routes/SQL and simple SQL table constraints. ORM/dynamic SQL, imports and other dialects may be unresolved.',
            'can_authorize_repair':False}
