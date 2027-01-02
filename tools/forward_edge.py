"""Build the MOC cam2map default, or reproduce the original ungated edge trial."""
import hashlib,subprocess
from layout import a,src,build,w,tool
from warp import adapt
from import_audit import Image

def refine(text,*,production=True):
    mark='        oBrick[brickIndex] = dn;'
    if text.count(mark)!=1:raise ValueError('Unexpected transformPatch layout')
    solver=(a/'src/ForwardEdge.inc').read_text()
    if production:
        predicate='iline < last+0.5) {'
        if solver.count(predicate)!=1:raise ValueError('Unexpected edge solver layout')
        solver=solver.replace(predicate,'iline < last+0.5 &&\n              recoverMocEdge(*InputCubes[0], trans)) {')
        text=(a/'src/MocEdgeMode.inc').read_text()+'\n'+text
    return text.replace(mark,solver+mark)

def compile_edge(previous,target,*,production=True):
    source=adapt((src/'src/base/objs/ProcessRubberSheet/ProcessRubberSheet.cpp').read_text())
    if source!=(previous/'ProcessRubberSheet.cpp').read_text():raise ValueError('Unexpected base source')
    target.mkdir(exist_ok=True,parents=True)
    (target/'ProcessRubberSheet.cpp').write_text(refine(source,production=production))
    old=previous.relative_to(w).as_posix()+'/'
    new=target.relative_to(w).as_posix()+'/'
    commands=(previous/'new.ninja').read_text()
    (target/'control').mkdir(exist_ok=True)
    control=commands[:commands.index('rule obj\n')]+commands[commands.index('build '+old+'isis.dll'):]
    control=control.replace(old,new+'control/').replace(new+'control/warp.o',old+'warp.o')
    for mode,text in [('control',control),('new',commands.replace(old,new))]:
        path=target/(mode+'.ninja')
        path.write_text(text)
        subprocess.run([tool/'ninja','-f',path.relative_to(w)],cwd=w,check=True)
        if (target/'control/isis.dll').read_bytes()!=(previous/'isis.dll').read_bytes():
            raise ValueError('Did not reproduce original DLL')
    x,y=Image(target/'isis.dll'),Image(previous/'isis.dll')
    if x.exports()!=y.exports() or sorted(x.requests())!=sorted(y.requests()):raise ValueError('ABI changed')
    print('Matched original DLL and checked imports and exports. Edge build',
          hashlib.sha256((target/'isis.dll').read_bytes()).hexdigest())
if __name__=='__main__':compile_edge(build/'round9',build/'round11/engine')
