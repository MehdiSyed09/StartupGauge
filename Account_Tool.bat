@echo off
title StartupGauge - accounts
cd /d "%~dp0"
echo  StartupGauge account tool: lists the accounts in THIS folder, resets a password or makes an admin.
python -m scripts.account_tool
echo.
pause
