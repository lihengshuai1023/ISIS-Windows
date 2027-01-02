@echo off
setlocal DisableDelayedExpansion
call "%~dp0ISIS-Full-Test\Run-Review-3.cmd" %*
exit /b %ERRORLEVEL%
