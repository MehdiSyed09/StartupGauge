@echo off
title StartupGauge - export results
cd /d "%~dp0"
echo  Exporting every evaluation result to CSV files (open them in Excel)...
python -m scripts.export_results
echo.
echo  Done. The files are in eval\results_csv. Opening the folder...
start "" "eval\results_csv"
pause
