@echo off
setlocal DisableDelayedExpansion
call "%~dp0ISIS-Full-Test\Run-All.cmd" %*
exit /b %ERRORLEVEL%
