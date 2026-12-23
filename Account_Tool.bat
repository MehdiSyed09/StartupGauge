@echo off
title StartupGauge - accounts
cd /d "%~dp0"
echo  StartupGauge account tool: lists the accounts in THIS folder, resets a password, makes an admin or puts back a daily copy of the database.
python -m scripts.account_tool
echo.
pause
