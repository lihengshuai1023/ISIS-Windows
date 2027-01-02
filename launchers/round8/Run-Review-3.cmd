@echo off
setlocal DisableDelayedExpansion
echo ISIS x64 - Round 8 - offline. Keep this drive attached until FINISHED 3 / 3.
echo Stage 1 of 2. CaSSIS regression check. Four bands, default and extended.
call "%~dp0validation\cassis-pixels\CaSSIS-Compare.cmd"
set "pairs=%ERRORLEVEL%"
if not "%pairs%"=="0" echo Keep CaSSIS reports for review. Continuing with the three cases.
echo Stage 2 of 2. Two MOC scenes and camera angles. Saving 19 full cubes.
echo Old REVIEW verdicts are retained. See terrain.tsv and raster-check.tsv.
call "%~dp0Run-All.cmd" --offline --ids "tests\review3-ids.txt" --headless --keep-logs %*
set "main=%ERRORLEVEL%"
if not "%main%"=="0" exit /b %main%
exit /b %pairs%
