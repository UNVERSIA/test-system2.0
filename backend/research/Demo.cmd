@echo off
setlocal
cd /d "%~dp0"
echo Local synthetic demo only. Windows x64 Python 3.10 required.
if exist "runtime\installed.txt" goto launch
echo Installing offline dependencies. This may take a few minutes.
python -I -B station.py install
if errorlevel 1 goto done
:launch
python -I -B station.py demo
:done
pause
