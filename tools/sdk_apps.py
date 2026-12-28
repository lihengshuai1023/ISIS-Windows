"""Stage the Windows command translation units against the already built native DLL."""
from pathlib import Path
import json
import re
import shlex
from layout import a, build
from stage import update
from bootstrap import sha


TRIALS = tuple("""S-apollo-metric-import
S-process-cubeatt
S-ciss2isis-03
S-chan1m32isis-01
T-clemnirnoise-default
S-eis2isis-07
T-cnet2dem-default
S-dem-NaturalNeighborRadius
T-dawnfc2isis-case01
S-process-camtest
T-gllssi2isis-go_0022_I24_IO_repairedImage
T-amica2isis-mars
T-hyb2onccal-w2NoCorrection
S-juno-methane
S-kaguyami2isis-17
S-shadowcamcal-cal-05
S-lo2isis-22
T-lromakeflat-linescan
T-mar102isis-default
T-mer2isis-case02
T-mdis2isis-orbit
S-hrsc2isis-14
T-mocuncompress-case01
S-CTX-P01-chain
S-near-msi
S-leisa2isis-19
S-thm2isis-41
S-ocams2isis-32
T-rolo2isis-default
T-rososiris2isis-osiwac
S-process-socetlinescankeywords
S-cassini-bodies
S-tgocassis2isis-40
T-vdcomp-default
T-voy2isis-importIMQ
S-CaSSIS-beneath""".splitlines())


def driver():
    # All fixture handling, CLI arguments, thresholds, file and pixel checks
    # are the same as in the full kit. The SDK selects its own entry points.
    source = (a/'tests/driver.py').read_text(encoding='utf8')
    line = "    executable=Path(env['ISISROOT'])/'bin'"
    if source.count(line)!=1:
        raise ValueError('Unexpected driver executable selection')
    return source.replace(line,"    executable=Path(__file__).resolve().parent/'out/apps'")


def stage(dest, item):
    # These two ISIS headers are included with angle brackets. Keep the rest
    # under -iquote, as the CRT's process.h conflicts with the ISIS Process.h.
    for header in ('nanoflann.hpp','ControlNetVitals.h'):
        if not (dest/'include/isis'/header).is_file():
            raise FileNotFoundError(header)
        # A forwarding include is important for #pragma once. The same source
        # also uses the quoted form, which already resolves under include/isis.
        update(dest/'include'/header, '#pragma once\n#include "isis/'+header+'"\n')
    source = build/'stage'
    apps = json.loads((build/'inventory.json').read_bytes())['apps']
    if len(apps) != 367:
        raise ValueError('Recheck the native command inventory')
    compiled = {line.split(':', 1)[0][6:]: line.split()[3] for line in
                (build/'isis.ninja').read_text().splitlines() if line.startswith('build build/win64/') and ': obj ' in line}
    targets = (build/'link.ninja').read_text().splitlines()
    table = {}
    variants = {}
    for name, spec in sorted(apps.items()):
        if not re.fullmatch('[A-Za-z][A-Za-z0-9_]*', name):
            raise ValueError('Unsafe application name')
        path = source/spec['path']
        cpp = path/'main.cpp'
        obj = 'build/win64/main/' + name + '.o'
        if compiled[obj] != cpp.relative_to(build.parent).as_posix():
            raise ValueError('Missing native source for ' + name)
        link, = [s.split(': app ', 1)[1] for s in targets if s.startswith('build install/bin/' + name + '.exe:')]
        parts = shlex.split(link.partition(' | ')[0])
        objects = [s for s in parts if s.startswith('build/win64/')]
        if not objects or objects[0] != obj:
            raise ValueError('Unexpected link recipe for ' + name)
        variant = 'apps-raw.rsp' if name in ('vdcomp', 'mocuncompress') else 'apps-link.rsp'
        common = [s for s in parts if s not in objects and s != 'build/support/manifest.o']
        if variants.setdefault(variant, common) != common:
            raise ValueError('Inconsistent executable dependencies for ' + name)
        folder = Path('apps')/name
        units = {}
        for part in objects:
            unit = build.parent/compiled[part]
            if unit.parent != path or unit.suffix != '.cpp' or unit.name in units:
                raise ValueError('Unexpected translation unit ' + str(unit))
            item(unit, folder/unit.name)
            units[unit.name] = sha(unit)
        for pattern in ('*.h', '*.hh', '*.hpp', '*.inc'):
            for header in path.glob(pattern):
                item(header, folder/header.name)
        table[name] = dict(module=spec['module'], path=spec['path']+'/main.cpp',
                           original=spec['source_sha256'], units=units, link=variant)
    # GCC supplies the manifest using ucrt64/lib/default-manifest.o. Resolve
    # all other dependencies from the extracted SDK using only relative paths.
    if sum(len(x['units']) for x in table.values()) != 394:
        raise ValueError('Expected 367 entry points and 27 extra translation units')
    for variant, objects in variants.items():
        inputs = objects + shlex.split((build/'libs.rsp').read_text())
        link = ['-municode', '-Wl,--no-insert-timestamp', '-Wl,--stack,33554432', '-Wl,--gc-sections', '-Wl,-s',
                '-Wl,--start-group']
        for arg in inputs:
            if arg.startswith('-l'):
                link.append(arg)
                continue
            local = 'lib/' + Path(arg).name
            if not (dest/local).is_file():
                raise FileNotFoundError(local)
            link.append(local)
        link.append('-Wl,--end-group')
        update(dest/variant, '\n'.join(link) + '\n')
    update(dest/'apps.json', json.dumps(table, indent=1, sort_keys=True) + '\n')
    update(dest/'gcc_driver.py', driver())
    update(dest/'data-trials.json',json.dumps(TRIALS,indent=1)+'\n')
    return table
