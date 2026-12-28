@echo off
setlocal DisableDelayedExpansion
set "ISIS_SDK_RUNTIME=%~1"
if not defined ISIS_SDK_RUNTIME set "ISIS_SDK_RUNTIME=%ISISROOT%"
if not defined ISIS_SDK_RUNTIME goto :usage
if not exist "%ISIS_SDK_RUNTIME%\bin\python.exe" goto :usage
if not exist "%ISIS_SDK_RUNTIME%\tests\plan.json" goto :usage
pushd "%~dp0" || exit /b 2
set "PATH=%ISIS_SDK_RUNTIME%\bin;%SystemRoot%\System32;%SystemRoot%"
set "OPENBLAS_NUM_THREADS=1"
"%ISIS_SDK_RUNTIME%\bin\python.exe" -I -B -X utf8 -u check_examples.py
set "rc=%ERRORLEVEL%"
popd
if not defined ISIS_NONINTERACTIVE pause
exit /b %rc%
:usage
echo Usage: Check-Examples.cmd "E:\ISIS-Full-Test"
echo Or start the script from the terminal opened by Open-ISIS.cmd.
if not defined ISIS_NONINTERACTIVE pause
exit /b 2
