@echo off
setlocal DisableDelayedExpansion
set "PATH=%~dp0bin;%PATH%"
set "folder=%~dp0data"
if not "%~1"=="" set "folder=%~f1"
"%~dp0bin\python.exe" -B -I -X utf8 -u "%~dp0launcher\environment.py" "%folder%" %2
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" if not defined ISIS_NONINTERACTIVE pause
exit /b %rc%
