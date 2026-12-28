@echo off
setlocal DisableDelayedExpansion
call "%~dp0Run-All.cmd" --offline %*
exit /b %errorlevel%
