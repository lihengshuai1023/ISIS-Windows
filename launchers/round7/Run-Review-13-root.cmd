@echo off
setlocal DisableDelayedExpansion
echo Stage 1 of 2. Comparing all four CaSSIS bands in both interpolation modes.
echo Keep this drive attached until the second stage finishes.
call "%~dp0ISIS-Full-Test\validation\cassis-pixels\CaSSIS-Compare.cmd"
if errorlevel 1 echo Keep CaSSIS reports for review. Continuing with the 13 cases.
echo Stage 2 of 2. Please wait for FINISHED 13 / 13.
call "%~dp0ISIS-Full-Test\Run-Review-13.cmd"
exit /b %ERRORLEVEL%
