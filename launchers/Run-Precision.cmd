@echo off
setlocal DisableDelayedExpansion
echo ISIS x64 - Round 6 - 14 investigations and 4 regression checks
echo No network required. Connect AC power. Keep this drive attached until FINISHED 18 / 18.
echo HiRISE checks the upstream default and optional pitch correction. It can take many minutes.
echo Original REVIEW results remain visible. Wait for FINISHED 18 / 18.
echo Independent controls will be saved in diagnosis.tsv. Keep all results.
call "%~dp0Run-All.cmd" --offline --ids "tests\precision-ids.txt" --keep-logs
exit /b %ERRORLEVEL%
