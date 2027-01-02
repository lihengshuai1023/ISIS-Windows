@echo off
setlocal DisableDelayedExpansion
echo ISIS x64 - Round 10 - 29 independent reviews - offline
echo Default and legacy warps are checked against separate Linux results.
echo Original REVIEW and C++ assertions remain visible. See review-29.tsv.
echo Plug in AC power. Wait for FINISHED 29 / 29 and keep all returned files.
call "%~dp0Run-All.cmd" --offline --cassis-check --ids "tests\review-29-ids.txt" --keep-logs %*
exit /b %ERRORLEVEL%
