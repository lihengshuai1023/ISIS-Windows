@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 2
echo Native Windows x64 ISIS test suite
set "ISIS_STABLE_WARP="
set "ISIS_MOC_EDGE="
echo MOC edge recovery is on. Read the final results in REPORT.txt and baseline.tsv.
echo ISIS quad interpolation defaults to extended precision. W- cases are double controls.
echo Keep this drive connected until FINISHED. The GUI checks close themselves.
echo Live checks use the public CTX label, an MRO time range, and USGS Mars elevation data.
echo For a fully offline run use Run-Offline.cmd.
if not exist "results" mkdir "results"
if not exist "results" goto :writeerror
if not exist "bin\python.exe" goto :incomplete
set "PYTHONUTF8=1"
set "OPENBLAS_NUM_THREADS=1"
set "PYTHONNOUSERSITE=1"
set "PATH=%CD%\bin;%PATH%"
set "ISISROOT=%CD%"
set "ISISDATA=%CD%\data"
set "GDAL_DATA=%CD%\share\gdal"
set "PROJ_DATA=%CD%\share\proj"
set "CSPICE_SHARED_LIB=%CD%\bin\libcspice.dll"
"bin\python.exe" -I -B -X utf8 -u "tests\run_suite.py" %* 2>>"results\launcher-errors.log"
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" echo Check results\REPORT.txt and results\launcher-errors.log for details.
echo Leave all report files on this drive. Use Safely Remove Hardware before unplugging.
goto :end
:incomplete
echo Missing bin\python.exe. This package is incomplete.
set "rc=2"
goto :end
:writeerror
echo Cannot create results. The drive must be writable.
set "rc=2"
:end
popd
if not defined ISIS_NONINTERACTIVE pause
exit /b %rc%
