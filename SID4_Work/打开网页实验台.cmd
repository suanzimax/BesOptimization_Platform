@echo off
setlocal
pushd "%~dp0BO" || exit /b 1
python -B -X utf8 -u station_server.py --open
if errorlevel 1 pause
popd
