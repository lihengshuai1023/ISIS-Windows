"""Build NAIF, CSM, natural neighbour interpolation and ALE math from source."""
from layout import *
naif=vendor/'cspice'
(build/'nn').mkdir(exist_ok=True)
(build/'nn/config.h').write_text('#define NO_TIMER\n')
n=[f'''rule c
  command = {cc} {basic} -std=gnu90 -fcommon -fno-data-sections $opts -c $in -o $out
rule cxx
  command = {cpp} $opts -c $in -o $out
rule ar
  command = {ar} rcsD $out @$out.rsp
  rspfile = $out.rsp
  rspfile_content = $in
rule dll
  command = {cpplink} -shared $in -o $out -Wl,--out-implib,build/libcsm.dll.a -Wl,--export-all-symbols''']
def group(name,files,flags,extra={},dll=False):
    objs=[]
    for f in files:
        obj='build/'+name+'/'+f.stem+'.o'
        objs.append(obj)
        rule="c" if f.suffix=='.c' else "cxx"
        n.append(f'build {obj}: {rule} {f}\n  opts = {flags} {extra.get(f.name,"")}')
    n.append(('build install/bin/csm.dll: dll ' if dll else f'build build/lib{name}.a: ar ')+' '.join(objs))
    print(name,len(objs))
group('csm',sorted((dep/'csm').glob("*.cpp")),f'-I{dep}/csm -DCSM_LIBRARY',dll=True)
# Triangle stores tagged and aligned pointers as unsigned long. An LP64
# address cannot round-trip through the 32-bit long used on Windows LLP64.
# Match Linux's width for both alignment calculations and the orientation mask.
from stage import update
triangle=build/'nn/triangle.c'
body=(dep/'nn/nn/triangle.c').read_text()
assert 'unsigned long alignptr;' in body
body=body.replace('(unsigned long)','(uintptr_t)').replace('unsigned long alignptr;', 'uintptr_t alignptr;').replace('%lx','%llx')
assert 'unsigned long randomseed;' in body and 'unsigned long randomnation(' in body
notice='/* Modified for this ISIS Win64 port on 2026-12-28. Pointer tags, address masks, */\n/* alignment and hexadecimal address formatting use the Windows x64 width. */\n'
update(triangle,notice+'#include <stdint.h>\n_Static_assert(sizeof(uintptr_t)==sizeof(void *), "pointer size");\n'+body)
group('nn',[triangle if p.name=='triangle.c' else p for p in sorted((dep/'nn/nn').glob('*.c')) if p.stem!='nnbathy'],
      f'-std=gnu11 -I{build}/nn -I{dep}/nn/nn -DNO_TIMER -DTRILIBRARY -DNN_SERIAL -DANSI_DECLARATORS -Werror=pointer-to-int-cast -Werror=int-to-pointer-cast')
group('ale',[p for p in sorted((dep/'ale/src').glob('*.cpp')) if p.stem!='Load'],
      f'-I{dep}/ale/include -I{linux}/include/eigen3 -I{naif}/include -ffile-prefix-map={linux}/include/eigen3=./eigen3')
def spice_io(p):
    # Adapt f2c's small set of filename-taking CRT calls in build copies only.
    # The file comparison and the data written by the original code stay intact.
    if p.name not in ('open.c','inquire.c','close.c','err.c','endfile.c'):return p
    import re
    text=p.read_text()
    if p.name in ('open.c','inquire.c'):
        # The f2c helper copies the unpadded part of the filename to buf.
        # Allow room for a multi-byte path and check the length before copying.
        assert text.count('char buf[256]')==1
        text=text.replace('char buf[256]', 'char buf[4096]')
        if p.name=='open.c':
            at='f__curunit = b = &f__units[a->ounit];'
            guard='if (a->ofnm && (size_t)a->ofnmlen >= sizeof(buf)) err(a->oerr,ENAMETOOLONG,"open")'
        else:
            at='byfile=1;'
            guard='if ((size_t)a->infilen >= sizeof(buf)) err(a->inerr,ENAMETOOLONG,"inquire")'
        assert text.count(at)==1
        text=text.replace(at,at+'\n        '+guard)
    text=re.sub(r'\b(fopen|freopen|access)\(',r'isis_spice_\1(',text)
    text=text.replace('unlink(b->ufnm);','isis_spice_remove(b->ufnm);')
    header='''#include <stdio.h>
extern FILE *isis_spice_stream(const char *, const char *, FILE *);
extern int isis_spice_access(const char *, int);
extern int isis_spice_remove(const char *);
#define isis_spice_fopen(p, m) isis_spice_stream(p, m, NULL)
#define isis_spice_freopen(p, m, f) isis_spice_stream(p, m, f)
'''
    dest=build/'spice-io'/p.name
    update(dest,header+text)
    return dest
group('cspice',[spice_io(p) for p in sorted((naif/'src/cspice').glob('*.c'))]+[a/'src/rotation_cos.c',a/'src/spice_file.c'],
      f'-I{naif}/include -D_COMPLEX_DEFINED -DMSDOS -DOMIT_BLANK_CC -DNON_ANSI_STDIO',
      {"zzsecprt.c":"-O0","vrotv.c":"-Dcos=isis_rotation_cos"})
(build/'foundation.ninja').write_text('\n'.join(n)+'\n')
