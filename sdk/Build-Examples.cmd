@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 2
set "PATH=%CD%\ucrt64\bin;%SystemRoot%\System32;%SystemRoot%"
set "GCC_EXEC_PREFIX="
set "LIBRARY_PATH="
set "CPLUS_INCLUDE_PATH="
set "C_INCLUDE_PATH="
set "COMPILER_PATH="
set "CPATH="
set "INCLUDE="
set "LIB="
if not exist out mkdir out
if not exist out goto :bad
ucrt64\bin\g++.exe --version
if errorlevel 1 goto :bad
for %%I in (stats spiceinit campt) do (
    echo Compiling %%I
    ucrt64\bin\g++.exe @compile.rsp -c examples/%%I.cpp -o out/%%I.o
    if errorlevel 1 goto :bad
    echo Linking %%I
    ucrt64\bin\g++.exe out/%%I.o @link.rsp -o out/%%I.exe
    if errorlevel 1 goto :bad
)
echo Examples ready in out
popd
if not defined ISIS_NONINTERACTIVE pause
exit /b 0
:bad
echo Compiler or linker failed
popd
if not defined ISIS_NONINTERACTIVE pause
exit /b 1
