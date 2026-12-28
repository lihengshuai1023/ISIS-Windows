@echo off
setlocal DisableDelayedExpansion
if not "%~1"=="" goto build
echo Supply the location of an external ISIS data tree, for example
echo Index-Data.cmd "D:\ISIS_DATA"
if not defined ISIS_NONINTERACTIVE pause
exit /b 2
:build
call "%~dp0Open-ISIS.cmd" "%~f1" --reindex
exit /b %ERRORLEVEL%
