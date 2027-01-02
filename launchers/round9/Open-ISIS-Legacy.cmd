@echo off
setlocal DisableDelayedExpansion
set "ISIS_STABLE_WARP=0"
echo Original ISIS quad interpolation in this shell. Type exit to close.
call "%~dp0Open-ISIS.cmd" %*
exit /b %ERRORLEVEL%
