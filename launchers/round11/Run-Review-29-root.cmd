@echo off
setlocal DisableDelayedExpansion
call "%~dp0ISIS-Full-Test\Run-Review-29.cmd" %*
exit /b %ERRORLEVEL%
