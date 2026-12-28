@echo off
setlocal DisableDelayedExpansion
call "%~dp0Run-All.cmd" --resume %*
exit /b %errorlevel%
