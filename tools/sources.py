"""Fetch the remaining upstream source releases, without running downloaded scripts."""
import concurrent.futures,hashlib,json,subprocess,sys,tarfile,shutil
from pathlib import Path
sources={
"spiceql":("oleg-alexandrov/SpiceQL","f967aad4289df0188967cfa9220e50eaef481f1c","14b473cac9cdaeac3da711d0dccf8e314d1db05165d14bf1ed307a5db1508f46"),
"ale":("oleg-alexandrov/ale","b8b6ea7d15d163f68b85b611b5d813fb1d0f5b34","a3e52144f3b6d550619d96380cd8bc3a628c7275ddd7653740c41d7d2762bf88"),
"usgscsm":("oleg-alexandrov/usgscsm","03d91844be580bb1c50d5d7c94b04673219d0bc9","02ca5888d93510d3be97e99e43846c513c81bf9521bdfa02d0f77129df52353b"),
"csm":("sminster/csm","v3.0.3.3","dcb2f1bbdfd3b506a9646a5bfcc00026ed161cd1bbb61452498d2537f3b8706e"),
"nn":("sakov/nn-c","33cbf70dec4f64836a26dcb4a885cb09b7279dd3","eb00f951bbe36e933d16de520db44acf93e9becf6e0182e391c1c7f98441972b"),
"filesystem":("gulrak/filesystem","fcea331ebb8273581cef3e91a131e3d7877f7dfd","9899c9e0341ee32e7221db8afbdfbe2483c814ace0f777a2157199df92b101a0"),
"btree":("frozenca/BTree","924230033c9696758958e7ea6877c21da24ea2da","621eae1c9ad1d26c1b992cec0efc6fe119ea563e79ce71761728eeb0076a63e4"),
}
def fetch(name):
    repo,ver,ref=sources[name]
    url=f'https://codeload.github.com/{repo}/tar.gz/{ver}'
    path=Path('net')/(name+'-'+ver+'.tar.gz')
    if not path.exists() or not path.with_suffix('.sha256').exists():
        subprocess.run(['curl','--proto','=https','--connect-timeout','25','--max-time','480','-fsSL','--retry','3',url,'-o',path],check=True)
    with path.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    if ref and ref!=sha:raise ValueError(name,sha)
    path.with_suffix('.sha256').write_text(sha+'\n')
    print(name,path.stat().st_size,sha,flush=True)
def unpack(name):
    repo,ver,ref=sources[name]
    path=Path('net')/(name+'-'+ver+'.tar.gz')
    with path.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    assert sha==(ref or path.with_suffix('.sha256').read_text().strip())
    dest=Path('deps')/name
    if dest.is_dir():return
    with tarfile.open(path) as t:
        root=t.getmembers()[0].name.split('/')[0]
        assert root and root not in ('.','..')
        t.extractall('deps',filter='data')
        (Path('deps')/root).rename(dest)
    print('Extracted',name)
if __name__=="__main__":
    with concurrent.futures.ThreadPoolExecutor(4) as workers:
        list(workers.map({'get':fetch,'unpack':unpack}[sys.argv[1]],sys.argv[2:] or sources))
