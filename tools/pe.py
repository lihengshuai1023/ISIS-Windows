"""Resolve release dependencies from linked Windows PE images. Never load a target binary."""
from pathlib import Path
import sys,struct,collections,re,json
from layout import ucrt,build,out
def imports(path):
    raw=path.read_bytes()
    u32=lambda at:struct.unpack_from('<I',raw,at)[0]
    assert raw[:2]==b'MZ',path
    off=u32(60)
    assert raw[off:off+4]==b'PE\0\0' and struct.unpack_from('<H',raw,off+4)[0]==0x8664,path
    n=struct.unpack_from('<H',raw,off+6)[0]
    opt=off+24
    sec=opt+struct.unpack_from('<H',raw,off+20)[0]
    regions=[struct.unpack_from('<IIII',raw,sec+40*i+8) for i in range(n)]
    def addr(rva):
        for size,start,len_,at in regions:
            if start<=rva<start+len_:return rva-start+at
        raise ValueError((path,rva))
    def string(rva):
        i=addr(rva)
        return raw[i:raw.index(0,i)].decode('ascii')
    if not u32(opt+120):return []
    start=addr(u32(opt+120))
    dep=[]
    while u32(start+12):
        dep.append(string(u32(start+12)))
        start+=20
    return dep
def resolve(roots,libdirs):
    index={}
    for p in libdirs:
        index.update({f.name.lower():f for f in p.glob('*') if f.is_file()})
    graph={}
    external=collections.defaultdict(set)
    todo=list(map(Path,roots))
    while todo:
        file=todo.pop()
        if file in graph:continue
        graph[file]=imports(file)
        for name in graph[file]:
            if name.lower() in index:todo.append(index[name.lower()])
            elif not name.lower().startswith(('api-ms-','ext-ms-')):external[name.lower()].add(file.name)
    return graph,external
if __name__=='__main__':
    paths=[Path(p) if Path(p).is_file() else ucrt/'bin'/p for p in sys.argv[1:]]
    graph,external=resolve(paths,[ucrt/'bin',out/'bin'])
    print('Bundled',len(graph), sum(x.stat().st_size for x in graph)//(1024**2),'MiB')
    print('External',' '.join(sorted(external)))
    for n,files in external.items():
        if n.startswith(('lib','qt6')):print(n,','.join(sorted(files))[:110])
