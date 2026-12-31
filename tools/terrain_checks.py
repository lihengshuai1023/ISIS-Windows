"""Compile supplemental terrain tests with a clean PCH and the production PVL header.

These use separate test names. The original 1,744 GoogleTests and thresholds
are unchanged. Rebuild the regular test recipes and science_checks first.
"""
import hashlib,re,subprocess
from layout import build,w,tool
from science_checks import TESTS,controls,replace
from stage import update

PHOTO='FunctionalTestsPhotomet'
TGO='TgoCassisModuleTests'
# Reference statistics from Linux runs with the first-intersection solver,
# at the original tolerances. Check each mode separately, including USEDEM.
SPECS={
 PHOTO:('src','b5a8375e30cd2676e8e6982f617382e02788cbf04e8433afe95aa4ce3522e9ed',
  ['FunctionalTestPhotometTestAngleSource'+name for name in
   ['DemUseDemFalse','EllipsoidUseDemFalse','EllipsoidUseDemTrue','DemUseDemTrue']]),
 TGO:('windows','5aa60fc8cb5e3453e4faf529b20ff903f391e6192723374a70b83723586e81f8',
  ['TgoCassisSingleFrameletProjection'])}
PHOTO_VALUES={'14792.766568847655':'14792.766062792969','147927665.69042969':'147927660.62792969',
              '658.03703524802904':'658.03678894903817','14749.076149414062':'14749.076152636719',
              '147490761.49414062':'147490761.52636719','563.58172889222919':'563.5817288298008'}
TGO_VALUES={'70857.283581845462':'70857.364497680217','860427':'860428',
            '78810.589655414224':'78810.688236638904','797574':'797575'}

def extra(group):
    folder,digest,tests=SPECS[group]
    data=(build/'gtest'/folder/(group+'.cpp')).read_bytes()
    if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('Unexpected fixture '+group)
    src=data.decode('utf8')
    blocks=[src[:src.index('\nTEST')]]
    for test in tests:
        body=re.search(r'^TEST(?:_F)?\(\w+, '+test+r'\) \{.*?^\}',src,re.M|re.S)[0]
        blocks.append(replace(body,', '+test+')',', '+test+'Control)'))
    text='\n'.join(blocks)+'\n'
    if group==PHOTO:
        for old,new in PHOTO_VALUES.items():
            if text.count(old)!=2:raise ValueError(old)
            text=text.replace(old,new)
    else:
        for old,new in TGO_VALUES.items():text=replace(text,old,new)
        # The upstream test repeatedly assigns to an owning raw pointer.
        text=replace(text,'Histogram *hist = panCube.histogram();',
                     'std::unique_ptr<Histogram> hist(panCube.histogram());')
        for band in ('nir','red','blu'):
            text=replace(text,'hist = '+band+'Cube.histogram();','hist.reset('+band+'Cube.histogram());')
    if text.count('EXPECT_')!=sum(b.count('EXPECT_') for b in blocks):raise ValueError(group)
    return text

def compile_all(where,jobs=3):
    root=where.relative_to(w).as_posix()+'/'
    target=root+'science-checks.exe'
    where.mkdir(parents=True,exist_ok=True)
    if not (where/'libisis.dll.a').is_file():raise ValueError('Supply the release import library')
    recipe=(build/'science-checks/win64.ninja').read_text()
    rule=recipe[recipe.index('rule '):recipe.index('build build/science-checks/')]
    link=recipe.splitlines()[-1].split(': testlink ')[1]
    files=[f for f in link.split() if not f.startswith('build/science-checks/')]
    files.insert(3,'build/gtest/obj/Fixtures.o')
    lines=['builddir = '+root+'testlog',rule,'build '+root+'tests.pch: header build/gtest/precomp.h']
    for i,name in enumerate(files):
        if name.startswith('build/gtest/obj/'):
            stem=name.split('/')[-1][:-2]
            files[i]=root+stem+'.o'
            lines.append('build '+files[i]+': gt build/gtest/src/'+stem+'.cpp | '+root+'tests.pch\n'
                         '  flags = -include-pch '+root+'tests.pch')
    files[files.index('build/libisis.dll.a')]=root+'libisis.dll.a'
    for group in (*TESTS,*SPECS):
        update(where/(group+'.cpp'),controls(group) if group in TESTS else extra(group))
        lines.append('build '+root+group+'.o: gt '+root+group+'.cpp | '+root+'tests.pch\n'
                     '  flags = -include-pch '+root+'tests.pch')
        files.insert(3,root+group+'.o')
    lines.append('build '+target+': testlink '+' '.join(files))
    update(where/'science.ninja','\n'.join(lines)+'\n')
    subprocess.run([tool/'ninja','-j',str(jobs),'-f',where/'science.ninja',target],cwd=w,check=True)

if __name__=='__main__':
    from pathlib import Path
    import sys
    compile_all(Path(sys.argv[1]).resolve())
