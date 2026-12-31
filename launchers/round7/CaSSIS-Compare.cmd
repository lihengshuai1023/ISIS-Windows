@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0..\.." || exit /b 2
set "PATH=%CD%\bin;%PATH%"
set "ISISROOT=%CD%"
set "ISISDATA=%CD%\data"
set "GDAL_DATA=%CD%\share\gdal"
set "PROJ_DATA=%CD%\share\proj"
set "OPENBLAS_NUM_THREADS=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
"bin\python.exe" -I -B -X utf8 -u "validation\cassis-pixels\cassis_pixels.py" %*
set "rc=%ERRORLEVEL%"
popd
exit /b %rc%
