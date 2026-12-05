@echo off
cd /d "%~dp0"
echo  Adds a Windows scheduled task that runs the evaluation every Monday at 09:00.
schtasks /Create /F /SC WEEKLY /D MON /ST 09:00 /TN "StartupGauge weekly evaluation" /TR "\"%~dp0Run_Evaluation.bat\""
if errorlevel 1 ( echo  Could not create the task. Right-click this file and choose Run as administrator. ) else ( echo  Done. )
echo  The app also runs the evaluation weekly by itself while it is open.
pause
