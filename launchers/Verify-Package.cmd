@echo off
setlocal DisableDelayedExpansion
echo This optional check reads all files on the drive listed in SHA256SUMS. It can take a while.
"%~dp0bin\python.exe" -B -I -X utf8 -u "%~dp0tests\verify_package.py"
set "rc=%errorlevel%"
if not "%rc%"=="0" echo Package check failed. Please keep this message with your report.
if not defined ISIS_NONINTERACTIVE pause
exit /b %rc%
