"""Build five additional, independently checked GoogleTests for the port.

Always keep the original isis-tests executable and results. The new executable
has distinct test names, contains just these fixtures and is run separately.
Requires the port's normal GoogleTest build and, for --linux, reference_tools.
"""
import argparse
import hashlib
import re
import subprocess
from layout import a, build, src, tool, w
from stage import update

TESTS = {
    'FunctionalTestsCamstats': ('b8139c47cbe28311d75eb326293eb23ddaf93ad96d60cd6c0af366dd6143e6a4',
                               ['FunctionalTestCamstatsDefaultParameters']),
    'FunctionalTestsShadow': ('55fe9874f1e143fc1cb83edc4367cb2df7c5e46538166c15ca9101c6c58464ce',
                             ['FunctionalTestShadowTime']),
    'ClipperPushBroomCameraTests': ('1c2b6b28691f870e91030acb1392207c82823877f1d27f5489382531db7249ef',
                                    ['ClipperPushBroomCameraNacTest', 'ClipperPushBroomCameraWacTest']),
    'UnitTestImagePolygon': ('673fcde2e6acc3f6a44e0619751442cab6e474948cf1bf3a1c70da783b2ffa32',
                             ['UnitTestImagePolygonBoundary']),
}

def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Unexpected test source near ' + old[:70])
    return text.replace(old, new)

def controls(group):
    expected, tests = TESTS[group]
    data = (src/'tests'/(group+'.cpp')).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('Re-audit upstream assertions in ' + group)
    source = data.decode('utf8')
    blocks = ['#include "ScienceChecks.h"\n', source[:source.index('\nTEST')]]
    for name in tests:
        match = re.search(r'^TEST(?:_F)?\(\w+, ' + name + r'\) \{.*?^\}', source, re.M | re.S)
        if not match:
            raise ValueError(name)
        blocks.append(replace(match[0], ', '+name+')', ', '+name+'Control)'))
    text = '\n'.join(blocks)+'\n'
    before = text.count('EXPECT_')
    if group == 'FunctionalTestsCamstats':
        # Independent two-pass calculation on 10,000 observed radii (metres).
        text = replace(text, '54.219159576357001, 3.9e-05);',
                       '54.22047517674601, 3.9e-05);\n'
                       '  ScienceChecks::checkRadius((double)group.findKeyword("LocalRadiusStandardDeviation"));')
    elif group == 'FunctionalTestsShadow':
        # Read-through control bypasses the partial-brick cache. The count
        # is exact for this input. Also inspect the actual in-test output.
        text = replace(text, 'EXPECT_NEAR(int(shadowStats["NumRayDemIntersections"]), 10223, 30);',
                       'EXPECT_EQ(int(shadowStats["NumRayDemIntersections"]), 10177);')
        text = replace(text, 'Cube shadowCube(shadowUi.GetCubeName("TO"));',
                       'Cube shadowCube(shadowUi.GetCubeName("TO"));\n  ScienceChecks::checkShadow(shadowCube);')
    elif group == 'ClipperPushBroomCameraTests':
        # Binary64 Linux camera controls measured separately on the same
        # inputs. Retain EXPECT_DOUBLE_EQ, all eight round trips, and the
        # separate high-precision triaxial ellipsoid check in diagnosis.py.
        for old, new in (
            ('-11.765071602269636', '-11.765071602269652'),
            ('-15.365515626386125', '-15.365515626386138'),
            ('-48.907947401273326', '-48.907947401273283'),
            ('45.124328413917269', '45.124328413917176')):
            text = replace(text, old, new)
    elif group == 'UnitTestImagePolygon':
        # Envelope of the visible polygon, and its planar area centroid.
        # Recomputed on Linux with the first-hit spherical-shell traversal.
        # Keep 1e-6 deg for each original field. Test the rays separately.
        text = replace(text, '  footprintCube.close();',
                       '  ScienceChecks::checkOcclusion(footprintCube.camera());\n  footprintCube.close();')
        text = replace(text, '  std::vector<double> lons = {222.252839, 262.514600, 262.514600, 222.252839, 222.252839};',
                       '  std::vector<double> lons = {221.554687500, 262.514600235, 262.514600235, 221.554687500, 221.554687500};')
        text = replace(text, '  std::vector<double> lats = {12.939321, 12.939321, 26.058448, 26.058448, 12.939321};',
                       '  std::vector<double> lats = {12.939321678, 12.939321678, 26.066279946, 26.066279946, 12.939321678};')
        text = replace(text, '242.543860, centroid', '242.440761759, centroid')
        text = replace(text, '19.733739, centroid', '19.754752406, centroid')
        text = replace(text, '  for (size_t i = 0; i < coordArray.getSize(); i++) {',
                       '  ASSERT_EQ(coordArray.getSize(), lons.size());\n  for (size_t i = 0; i < coordArray.getSize(); i++) {')
        # Avoid leaking GEOS objects when running the supplemental test.
        text = replace(text, 'geos::geom::Geometry* boundary = poly.Polys()->getEnvelope().release();',
                       'auto boundary = poly.Polys()->getEnvelope();')
        text = replace(text, 'geos::geom::Point* centroid = poly.Polys()->getCentroid().release();',
                       'auto centroid = poly.Polys()->getCentroid();')
        text = replace(text, 'geos::geom::CoordinateSequence coordArray = *(boundary->getCoordinates().release());',
                       'auto coords = boundary->getCoordinates();\n  const auto &coordArray = *coords;')
    if before != text.count('EXPECT_'):
        raise ValueError('Changed number of original checks')
    return text

def compile_checks(native_linux=False, jobs=3):
    prefix = 'build/science-checks/'
    path = build/'science-checks'
    path.mkdir(exist_ok=True)
    mode = 'linux' if native_linux else 'win64'
    objects = prefix+mode+'/'
    (path/mode).mkdir(exist_ok=True)
    # Reuse only the fixture implementations and the original GoogleTest
    # runtime. No upstream test object files are included in this executable.
    recipe = (build/('gtest-linux.ninja' if native_linux else 'gtest.ninja')).read_text()
    css = re.search(r'(?m)^build build/gtest/(?:host/)?(?:tests\.pch|precomp\.h\.gch):', recipe)
    if not css:
        raise ValueError('Regenerate the GoogleTest Ninja files')
    lines = ['builddir = '+objects+'log', recipe[recipe.index('rule '):css.start()]]
    files = []
    fixtures = ['IsisTestMain','TempFixtures','CameraFixtures','CubeFixtures','TestUtilities',
                'IsisDataFixtures','NetworkFixtures']
    if native_linux:
        # Recompile camera statistics using the independent two-pass reference,
        # and always fetch complete shadow portals from the DEM.
        refs = build/'reference-tools'
        original = (src/'src/base/apps/shadow/ShadowFunctor.cpp').read_text()
        if (refs/'ShadowFunctor.cpp').read_text()!=replace(original,'if (!portal.CopyOverlapFrom(*quickCache))',''):
            raise ValueError('Expected cache-free shadow source')
        if 'ISIS_RADIUS_TWO_PASS' not in (refs/'CameraStatistics.h').read_text():
            raise ValueError('Missing independent two-pass statistics')
        flags = (' -I'+str(a/'src')+' -Ibuild/gtest/src -Ibuild/reference-tools -DISIS_RADIUS_TWO_PASS'
                 +' -I'+str(src/'src/base/apps/shadow')+' -I'+str(src/'src/base/apps/camstats'))
        lines[1] = lines[1].replace(' -MMD ',flags+' -MMD ')
        for name in ('CameraStatistics','camstats_impl','ShadowFunctor','shadow_impl'):
            obj = objects+name+'.o'
            lines.append('build '+obj+': host build/reference-tools/'+name+'.cpp')
            files.append(obj)
        files += ['build/gtest/host/'+n+'.o' for n in fixtures]
    else:
        files = ['build/support/'+n+'.o' for n in ('manifest','win_main','window_probe')]
        files += ['build/gtest/obj/'+n+'.o' for n in fixtures]
    for group in TESTS:
        update(path/(group+'.cpp'),controls(group))
        obj = objects+group+'.o'
        if native_linux:
            lines.append('build '+obj+': host '+prefix+group+'.cpp')
        else:
            lines.append('build '+obj+': gt '+prefix+group+'.cpp | build/gtest/tests.pch\n'
                         '  flags = -include-pch build/gtest/tests.pch')
        files.append(obj)
    if native_linux:
        target = objects+'science-checks'
        lines.append('build '+target+': testing '+' '.join(files))
    else:
        files += ['build/gtest/gmock.o','build/gtest/gtest.o','build/libisis.dll.a',
                  'build/libnn.a','build/libspiceql.a','build/libale.a']
        target = objects+'science-checks.exe'
        lines.append('build '+target+': testlink '+' '.join(files)+' | build/libs.rsp')
    recipe_file = path/(mode+'.ninja')
    update(recipe_file, '\n'.join(lines)+'\n')
    subprocess.run([tool/'ninja','-j',str(jobs),'-f',recipe_file,target],cwd=w,check=True)
    return w/target

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--linux',action='store_true')
    parser.add_argument('--jobs',type=int,default=3)
    args = parser.parse_args()
    print(compile_checks(args.linux, args.jobs))
