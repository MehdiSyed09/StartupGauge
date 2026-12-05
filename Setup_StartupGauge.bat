@echo off
title StartupGauge setup
cd /d "%~dp0"
echo.
echo  StartupGauge setup (one time). Installs the app and the free local AI model.
echo  Needs internet: about 2 minutes for the app, then about 2 GB for the local AI (8 GB RAM).
echo  ---------------------------------------------------------------
where python >nul 2>nul
if errorlevel 1 (
  echo  Python is not installed. Install Python 3.11 or 3.12 from https://www.python.org/downloads/
  echo  and tick "Add python.exe to PATH" during the install. Then run this file again.
  pause
  exit /b 1
)
python -c "import sys; exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
  echo  Your Python is older than 3.10. Install Python 3.11 or 3.12 and run this file again.
  pause
  exit /b 1
)
echo  [1/2] Installing StartupGauge...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo  Install failed. Check the internet connection and run this file again.
  echo  On slow Wi-Fi, try a mobile hotspot.
  pause
  exit /b 1
)
echo.
echo  Checking the search models and the knowledge base...
python -c "import sys; sys.path.insert(0,'backend'); from app.store import db; db.init_db(); from app.retrieval import models; models.embedder(); models.reranker(); from app.retrieval.index import INDEX; INDEX.load(); print('  Ready:', INDEX.stats()['documents'], 'documents,', INDEX.stats()['chunks'], 'passages.')"
if errorlevel 1 (
  echo  The check failed. Send a screenshot of this window to the team.
  pause
  exit /b 1
)
if not exist ".env" copy ".env.example" ".env" >nul
echo.
echo  StartupGauge is installed.
echo.
echo  [2/2] Installing the local AI (Ollama + Qwen 2.5 3B), so answers are still written
echo        with no internet or when the Gemini and Groq keys stop working.
where ollama >nul 2>nul
if not errorlevel 1 goto pullmodel
echo  Installing Ollama...
winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
if errorlevel 1 goto localfail
set "PATH=%PATH%;%LOCALAPPDATA%\Programs\Ollama"
:pullmodel
echo  Downloading the Qwen 2.5 3B model (one time, about 2 GB)...
ollama pull qwen2.5:3b
if errorlevel 1 goto localfail
echo.
echo  Testing the local model with StartupGauge (3 questions, a few minutes)...
python -m scripts.test_local_ai
echo.
echo  Setup finished. Double-click Start_StartupGauge.bat to run StartupGauge.
echo  It uses Gemini and Groq when online, and the local AI automatically when offline.
pause
exit /b 0

:localfail
echo.
echo  The local AI could not be installed automatically. StartupGauge is installed and works
echo  without it (online AI, or exact passages when offline). To add the local AI later, install
echo  Ollama from https://ollama.com/download and run this file again.
start https://ollama.com/download
echo.
echo  Double-click Start_StartupGauge.bat to run StartupGauge.
pause
exit /b 0
