"""Reuse generated Qt and SWIG files only for the matching development snapshot."""
import json,hashlib,os
from pathlib import Path
from layout import w,src,dep,build

root=Path(os.environ['ISIS_PORT_CODEGEN']).resolve() if os.environ.get('ISIS_PORT_CODEGEN') else None
catalog=json.loads((root/'index.json').read_bytes()) if root else None
def checksum(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def inputs(files):
    items={}
    for p in files:
        if p.is_relative_to(src.parent):key='source/'+p.relative_to(src.parent).as_posix()
        elif p.is_relative_to(dep):key='sdk/'+p.relative_to(dep).as_posix()
        elif p.is_relative_to(build):key=p.relative_to(build).as_posix()
        else:raise ValueError(p)
        items[key]=checksum(p)
    return items
def apply(target,files):
    if root is None:return False
    from stage import update
    ident=target.relative_to(w).as_posix()
    saved=catalog[ident]
    path=root/ident
    if saved['files']!=inputs(files) or saved['sha256']!=checksum(path):
        raise RuntimeError('Source or generated file changed for '+ident+'. Rebuild with native development tools and unset ISIS_PORT_CODEGEN.')
    update(target,path.read_bytes())
    return True
