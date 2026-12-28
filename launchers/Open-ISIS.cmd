@echo off
setlocal DisableDelayedExpansion
set "native_data=%~dp0data"
if not "%~1"=="" set "native_data=%~f1"
set "PATH=%~dp0bin;%PATH%"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "OPENBLAS_NUM_THREADS=1"
"%~dp0bin\python.exe" -B -I -X utf8 -u "%~dp0tests\data_environment.py" "%native_data%" %2
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" if not defined ISIS_NONINTERACTIVE pause
exit /b %rc%
