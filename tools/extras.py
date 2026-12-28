"""Install both distributed scripts and the optional SWIG feature-segmentation app."""
from layout import *
from stage import update
import shutil
wrapper=r'''@echo off
setlocal
for %%I in ("%~dp0..") do set "ISISROOT=%%~fI"
set "CONDA_PREFIX=%ISISROOT%"
if not defined ISISDATA set "ISISDATA=%ISISROOT%\data"
if not defined SPICEROOT set "SPICEROOT=%ISISDATA%"
if not defined ALESPICEROOT set "ALESPICEROOT=%SPICEROOT%"
if not defined HOME set "HOME=%USERPROFILE%"
if not defined SPICEQL_CACHE_DIR if /i "%SPICEROOT%"=="%ISISROOT%\data" set "SPICEQL_CACHE_DIR=%ISISROOT%\etc\SpiceQL"
if not defined SPICEQL_CACHE_DIR set "SPICEQL_CACHE_DIR=%HOME%\.Isis\spiceql"
set "PATH=%~dp0;%PATH%"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"
set "PROJ_DATA=%ISISROOT%\share\proj"
set "GDAL_DATA=%ISISROOT%\share\gdal"
set "CSPICE_SHARED_LIB=%~dp0libcspice.dll"
"%~dp0python.exe" -I -B -X utf8 "%~dp0%~n0.py" %*
exit /b %errorlevel%
'''
def scripts(sites):
    binary=out/'bin'
    # USGS publishes hyb2oncal in the XML and manual. The actual program
    # installed by the pinned Linux package has an additional c.
    update(binary/'hyb2oncal.cmd',('@echo off\nsetlocal DisableDelayedExpansion\n'
            '"%~dp0hyb2onccal.exe" %*\nexit /b %errorlevel%\n').replace('\n','\r\n'))
    shutil.copy2(ucrt/'bin/rclone.exe',binary/'rclone.exe')
    update(out/'etc/isis/rclone.conf',(src/'config/rclone.conf').read_bytes())
    for name,path in [('downloadIsisData',src/'scripts/downloadIsisData'),
                      ('isisdata_mockup',src/'src/system/apps/isisdataeval/tools/isisdata_mockup'),
                      ('findFeaturesSegment',src/'python_bindings/apps/findFeaturesSegment/findFeaturesSegment.py')]:
        body=path.read_text()
        if name=='downloadIsisData':
            from download_cli import windows_process
            body=windows_process(body)
            body=body.replace('result[0].decode("utf-8").split("\\n")','result[0].decode("utf-8").splitlines()')
            body=body.replace('if config_sources == [\'\']:', 'if not config_sources:')
            from download_cli import select
            body=select(body)
        if name=='isisdata_mockup':
            # fpath.as_posix() is compared to this value verbatim upstream.
            # A drive with backslashes silently produced an empty inventory.
            body=body.replace('    isisdatadir = args.isisdata',
                '    isisdatadir = pathlib.Path(args.isisdata).resolve(strict=True).as_posix()')
            body=body.replace('    outpath     = args.outpath',
                '    outpath     = pathlib.Path(args.outpath).resolve().as_posix() if args.outpath else None')
        if name=='findFeaturesSegment':
            body=body.replace('workdir = Path(tempfile.TemporaryDirectory().name)', 'workdir = Path(tempfile.mkdtemp()) if is_workdir_temp else None')
            body=body.replace('ui.GetFileName("From")','ui.GetCubeName("From")')
            body=body.replace('        log.debug(err.stderr)\n\n\ndef read_cubelist',
                              '        log.debug(err.stderr)\n        raise\n\n\ndef read_cubelist')
            body=body.replace('        return "No Overlaps From FindImageOverlaps"',
                              '''        if "no overlaps were found" not in (str(err.stdout)+str(err.stderr)).lower():
            raise
        return "No Overlaps From FindImageOverlaps"''')
            body=body.replace('            log.debug(err.stderr)\n    elif len(onets) == 1:',
                              '            log.debug(err.stderr)\n            raise\n    elif len(onets) == 1:')
            # Distinct match segments may be processed by different workers.
            # Each needs a fully written list even when from-segments repeat.
            body=body.replace('    from_stem = fromlist_path.stem',
                              '    from_stem = fromlist_path.stem\n    fromlist_path = workdir / f"match{match_segment_n}_{fromlist_path.name}"')
            body=body.replace('ThreadPool(int(nthreads/len(job_dicts)))',
                              'ThreadPool(max(1, int(nthreads/len(job_dicts))))')
            body=body.replace('cnet.to_isis(segmented_net, new_params["ONET"], targetname="moon")',
                '''info = pvl.load(new_params["ONET"])["ProtoBuffer"]["ControlNetworkInfo"]
            cnet.to_isis(segmented_net, new_params["ONET"], targetname=str(info["TargetName"]),
                         networkid=str(info["NetworkId"]), description=str(info["Description"]))''')
            body=body.replace('if "debuglog" in new_params:', 'if new_params.get("DEBUGLOG"):')
            body=body.replace('    new_params["ONET"] = f', '    new_params["ONET"] = str(workdir / f').replace('_{from_stem}.net"','_{from_stem}.net")')
            body=body.replace('    new_params["TOLIST"] = f', '    new_params["TOLIST"] = str(workdir / f').replace('_{from_stem}.lis"','_{from_stem}.lis")')
            body=body.replace('        except subprocess.CalledProcessError as err:\n            log.debug(\'Find Features', '        except subprocess.CalledProcessError as err:\n            log.info(err.stderr)\n            log.debug(\'Find Features')
            for p in (src/'python_bindings/apps').rglob('*'):
                if p.suffix in ('.py','.xml'):
                    update(sites/'astroset'/p.relative_to(src/'python_bindings'),body.encode() if path==p else p.read_bytes())
            update(binary/'xml'/path.with_suffix('.xml').name,path.with_suffix('.xml').read_bytes())
        update(binary/(name+'.py'),body)
        update(binary/(name+'.cmd'),wrapper.replace('\n','\r\n'))
