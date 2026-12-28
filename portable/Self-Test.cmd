@echo off
setlocal DisableDelayedExpansion
set "ISIS_NONINTERACTIVE=1"
call "%~dp0Open-ISIS.cmd" "" --smoke
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" echo FAILED
if /i not "%~1"=="--quiet" pause
exit /b %rc%
