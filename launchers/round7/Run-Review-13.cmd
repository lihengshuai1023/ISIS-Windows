@echo off
setlocal DisableDelayedExpansion
echo ISIS x64 - Round 7 - 11 investigations and 2 VIMS regression cases
echo Offline. Connect AC power and keep the drive attached.
echo Please wait for FINISHED 13 / 13 even when REVIEW is reported.
echo See terrain.tsv and logs in the new results folder. Keep all files.
call "%~dp0Run-All.cmd" --offline --ids "tests\terrain-ids.txt" --keep-logs %*
exit /b %ERRORLEVEL%
