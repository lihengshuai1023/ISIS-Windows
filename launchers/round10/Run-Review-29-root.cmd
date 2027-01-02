@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0ISIS-Full-Test" || exit /b 2
if not defined ISIS_NONINTERACTIVE set "ISIS_PAUSE_29=1"
set "ISIS_NONINTERACTIVE=1"
set "ISIS_LAST_BEFORE_29="
if exist "results\LATEST.txt" set /p "ISIS_LAST_BEFORE_29="<"results\LATEST.txt"
echo Two stages. Stay connected after FINISHED 29 / 29 for two MOC edge projections.
call "%~dp0ISIS-Full-Test\Run-Review-29.cmd"
set "primary=%ERRORLEVEL%"
if %primary% GEQ 2 goto :incomplete
set "PYTHONUTF8=1"
set "OPENBLAS_NUM_THREADS=1"
set "PATH=%CD%\bin;%PATH%"
"bin\python.exe" -I -B -X utf8 -u "validation\patch-edge\edge_check.py" 2>>"results\launcher-errors.log"
if errorlevel 1 goto :incomplete
echo REVIEW RUN COMPLETE. Keep results and use Safely Remove Hardware.
set "rc=%primary%"
goto :end
:incomplete
echo CHECK REQUIRED. Keep results including logs for diagnosis.
set "rc=2"
:end
popd
if defined ISIS_PAUSE_29 pause
exit /b %rc%
