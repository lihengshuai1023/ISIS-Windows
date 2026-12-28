@echo off
setlocal DisableDelayedExpansion
call "%~dp0Open-ISIS.cmd" "%~1" --viewer
exit /b %ERRORLEVEL%
