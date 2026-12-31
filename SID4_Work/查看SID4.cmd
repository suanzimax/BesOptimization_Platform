@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0BO" || exit /b 1
python -B -X utf8 -u experiment.py view
set "RESULT=%ERRORLEVEL%"
popd
if not "%RESULT%"=="0" pause
exit /b %RESULT%
