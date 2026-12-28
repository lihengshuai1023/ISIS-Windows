"""Offline x64 import table check for the portable package, without loading any DLL."""
from pathlib import Path
import struct,hashlib,collections,json,sys
from runtime import syslibs

class Image:
    def __init__(self,file):
        self.file=file
        self.data=file.read_bytes()
        h=self.u32(60)
        if self.data[:2]!=b'MZ' or self.data[h:h+4]!=b'PE\0\0' or self.u16(h+4)!=0x8664:
            raise ValueError('Expected x64 PE file '+str(file))
        self.opt=h+24
        if self.u16(self.opt)!=0x20b:raise ValueError('Expected PE32+ '+str(file))
        off=self.opt+self.u16(h+20)
        self.sections=[struct.unpack_from('<IIII',self.data,off+40*i+8) for i in range(self.u16(h+6))]
    def u16(self,k):return struct.unpack_from('<H',self.data,k)[0]
    def u32(self,k):return struct.unpack_from('<I',self.data,k)[0]
    def lookup(self,v):
        for virtual_size,base,raw_size,start in self.sections:
            if base<=v<base+raw_size:return start+v-base
        raise ValueError((self.file,v))
    def cstr(self,v):
        offset=self.lookup(v)
        return self.data[offset:self.data.index(0,offset)].decode('ascii')
    def directory(self,index):
        if index>=self.u32(self.opt+108):return 0,0
        return struct.unpack_from('<II',self.data,self.opt+112+8*index)
    def exports(self):
        base,size=self.directory(0)
        if not base:return {}
        header=self.lookup(base)
        first,count,names,funcs,strings,ids=struct.unpack_from('<IIIIII',self.data,header+16)
        table={}
        for idx in range(count):
            addr=self.u32(self.lookup(funcs)+idx*4)
            if addr:table[first+idx]=self.cstr(addr) if base<=addr<base+size else None
        for idx in range(names):
            key=self.cstr(self.u32(self.lookup(strings)+4*idx))
            table[key]=table[first+self.u16(self.lookup(ids)+2*idx)]
        return table
    def requests(self):
        for index,stride in ((1,20),(13,32)):
            base,size=self.directory(index)
            if not base:continue
            for pos in range(0,size,stride):
                ptr=self.lookup(base+pos)
                if index==1:
                    thunk,_,_,name,iat=struct.unpack_from('<IIIII',self.data,ptr)
                else:
                    attrs,name,_,iat,thunk=struct.unpack_from('<IIIII',self.data,ptr)
                    if name and not attrs&1:raise ValueError('Unsupported non-RVA delay import')
                if not name:break
                dll=self.cstr(name).lower()
                addr=self.lookup(thunk or iat)
                while True:
                    entry=struct.unpack_from('<Q',self.data,addr)[0]
                    if not entry:break
                    symbol=(entry&65535) if entry>>63 else self.cstr(entry+2)
                    yield dll,symbol,index==13
                    addr+=8

def audit(root,files):
    index={}
    for f in files:
        if f.suffix.lower()!='.dll':continue
        name=f.name.casefold()
        if name in index and index[name]!=f and index[name].read_bytes()!=f.read_bytes():
            raise ValueError('Conflicting DLLs named '+name)
        index[name]=f
    exports={name:Image(f).exports() for name,f in index.items()}
    def check(dll,key,chain):
        if dll.removesuffix('.dll') in syslibs or dll.startswith(('api-ms-','ext-ms-')):
            return 'system'
        if dll in chain:raise ValueError('Circular DLL export '+dll)
        if key not in exports.get(dll,{}):raise ValueError('Missing import '+dll+' '+str(key))
        forwarded=exports[dll][key]
        if forwarded:
            name,k=forwarded.rsplit('.',1)
            if k.startswith('#'):k=int(k[1:])
            check(name.lower().removesuffix('.dll')+'.dll',k,[*chain,dll])
        return 'local'
    counts=collections.Counter()
    system=collections.Counter()
    graph={}
    distinct=set()
    for f in sorted(files):
        totals=collections.Counter()
        for dll,key,delay in Image(f).requests():
            try:kind=check(dll,key,[])
            except ValueError as e:raise ValueError((f.relative_to(root),str(e))) from e
            if kind=='system':system[dll]+=1
            else:distinct.add((dll,key))
            counts[kind+'_ordinal' if isinstance(key,int) else kind+'_named']+=1
            if delay:counts['delay']+=1
            totals[dll]+=1
        graph[f.relative_to(root).as_posix()]=dict(sorted(totals.items()))
    return dict(files=len(graph),imports=dict(counts),unique_local=len(distinct),
                scope='Static normal and delay imports. OS components must exist on the Windows host. '
                      'Runtime lookups and code paths need execution tests.',
                external=dict(sorted(system.items())),graph=graph)

def analyze(root):
    files=[f for folder in ('3rdParty','lib','bin','validation') for f in (root/folder).rglob('*')
            if f.suffix.lower() in ('.pyd','.exe','.dll') and f.is_file()]
    result=audit(root,files)
    print(result['files'],result['imports'],'unique local symbols',result['unique_local'],flush=True)
    return result
if __name__=='__main__':
    r=analyze(Path(sys.argv[1]))
    if len(sys.argv)>2:Path(sys.argv[2]).write_text(json.dumps(r,indent=1)+'\n')
