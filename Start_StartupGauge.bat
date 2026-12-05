@echo off
title StartupGauge
cd /d "%~dp0"
echo.
echo  Starting StartupGauge. Your browser opens at http://localhost:8000 in a few seconds.
echo  Keep this window open while you use it. Close it to stop StartupGauge.
echo.
python run.py
if errorlevel 1 (
  echo.
  echo  StartupGauge stopped with an error. If this is the first run, double-click Setup_StartupGauge.bat first.
)
pause
