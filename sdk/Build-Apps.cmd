@echo off
setlocal DisableDelayedExpansion
if not defined ISISROOT goto :usage
if not exist "%ISISROOT%\bin\python.exe" goto :usage
if not exist "%ISISROOT%\IsisPreferences" goto :usage
pushd "%~dp0" || exit /b 2
set "PATH=%ISISROOT%\bin;%SystemRoot%\System32;%SystemRoot%"
set "OPENBLAS_NUM_THREADS=1"
"%ISISROOT%\bin\python.exe" -I -B -X utf8 -u build_apps.py %*
set "rc=%ERRORLEVEL%"
popd
exit /b %rc%
:usage
echo Open a terminal with Open-ISIS.cmd and run Build-Apps.cmd from there.
echo Example: D:\ISIS-GCC\Build-Apps.cmd spiceinit cam2map cnet2dem
if not defined ISIS_NONINTERACTIVE pause
exit /b 2
