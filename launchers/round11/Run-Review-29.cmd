@echo off
setlocal DisableDelayedExpansion
echo ISIS round 11 - 29 historical cases only. Use Run-All.cmd for all 2050 cases.
call "%~dp0Run-All.cmd" --offline --cassis-check --ids "tests\review-29-ids.txt" --keep-logs %*
exit /b %ERRORLEVEL%
