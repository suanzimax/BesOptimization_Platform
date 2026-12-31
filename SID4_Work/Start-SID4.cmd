@echo off
setlocal
chcp 65001 >nul
set "OPENBLAS_NUM_THREADS=1"
set "OMP_NUM_THREADS=1"
set "MKL_NUM_THREADS=1"
pushd "%~dp0BO"
python -B -X utf8 -u experiment.py menu
popd
pause
endlocal
