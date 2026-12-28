@echo off
setlocal DisableDelayedExpansion
echo ISIS Windows x64 - 23 checks including 3 Internet checks
echo Connect to the Internet and AC power. Keep the drive attached until FINISHED 23 / 23.
echo HiRISE image processing may take 10-20 minutes per task.
call "%~dp0Run-All.cmd" --ids "tests\review-ids.txt" --keep-logs
exit /b %ERRORLEVEL%
