"""Check all CK interval endpoints, names and dependencies in the MRO database."""
from pathlib import Path
import re

def parse(path,root):
    text=path.read_text(encoding='utf-8-sig')
    text=re.sub(r'-\n[ \t]+','',text)
    def source(raw):
        label=raw.strip().strip('"').replace('\\','/')
        prefix=root.as_posix().rstrip('/')+'/'
        if label.startswith(prefix):return label[len(prefix):]
        if label.startswith(('$mro/','$base/')):return label[1:]
        raise ValueError('CK file outside the selected data tree: '+label[-75:])
    names={}
    for kind in ('SpacecraftClockKernel','LeapsecondKernel'):
        found=re.findall(r'(?m)^[ \t]*'+kind+r'\s*=\s*([^\n]+)$',text)
        if len(found)!=1:raise ValueError('Invalid '+kind)
        names[kind]=source(found[0])
    spans={}
    for block in re.findall(r'Group\s*=\s*Selection(.*?)End_Group',text,re.S):
        entry=re.fullmatch(r'\s*Time\s*=\s*\("([^"]+ TDB)",\s*"([^"]+ TDB)"\)\s+File\s*=\s*([^\n]+)\s+Type\s*=\s*Reconstructed\s*',block)
        if not entry:raise ValueError('Malformed CK selection')
        key=source(entry[3])
        if key in spans:raise ValueError('Duplicate CK selection '+key)
        spans[key]=list(entry.groups()[:2])
    if not spans:raise ValueError('Empty CK database')
    return dict(dependencies=names,coverage=spans)

def verify(path,root):
    root=Path(root)
    folder=root/'mro/kernels/ck'
    reference=parse(folder/'kernels.0002.db',root)
    actual=parse(path,root)
    listed={f.relative_to(root).as_posix() for f in folder.glob('mro_sc_*.bc')}
    if (len(listed)!=6 or set(reference['coverage'])!=listed or
        not all((root/key).is_file() for key in reference['dependencies'].values())):
        raise ValueError('CK file inventory does not match the database')
    if actual!=reference:
        for field in ('dependencies','coverage'):
            expected=reference[field]
            received=actual[field]
            for key in sorted(set(expected)|set(received)):
                if expected.get(key)!=received.get(key):
                    raise ValueError(f'{key} expected {expected.get(key)}, received {received.get(key)}')
    return actual
