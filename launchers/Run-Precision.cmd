@echo off
setlocal DisableDelayedExpansion
echo ISIS x64 - Precision checks for the 18 cases under review
echo No network required. Connect AC power. Keep this drive attached until FINISHED 18 / 18.
echo HiRISE may run for many minutes. The original acceptance checks are retained.
call "%~dp0Run-All.cmd" --offline --ids "tests\precision-ids.txt" --keep-logs
exit /b %ERRORLEVEL%
