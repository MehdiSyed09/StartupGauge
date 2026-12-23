@echo off
title StartupGauge tests
cd /d "%~dp0"
echo.
echo  StartupGauge tests. This takes about 8 minutes. Keep this window open.
echo  ----------------------------------------------------------------
python -m scripts.wait_ready --free
if errorlevel 1 (
  pause
  exit /b 1
)
set FAILED=0
echo.
echo  1 of 4: pipeline tests (no server needed)
python -m scripts.smoke_test
if errorlevel 1 set FAILED=1
echo.
echo  Small rules: section numbers, sums, fact check, confidence (skipped if pytest is not installed)
python -c "import pytest" >nul 2>nul
if errorlevel 1 (echo  skipped) else (
  python -m pytest tests -q
  if errorlevel 1 set FAILED=1
)
echo.
echo  Index types: FAISS Flat, FAISS HNSW, IVF (no server needed)
python -m scripts.index_test
if errorlevel 1 set FAILED=1
echo.
echo  Query routing: greetings, off-topic, live data, unlawful requests (no server needed)
python -m scripts.route_eval
if errorlevel 1 set FAILED=1
echo.
echo  Starting a test server (sign-in limit raised so the tests can run)...
set RATE_LIMIT_AUTH_PER_10MIN=150
start "StartupGauge test server" /min python run.py --no-browser
python -m scripts.wait_ready
if errorlevel 1 goto stop
echo.
echo  2 of 4: Module 1 tests (sign up, workspaces, invites, plans, uploads, filter, onboarding, console)
python -m scripts.module1_test
if errorlevel 1 set FAILED=1
echo.
echo  Organizations: super admin, org admin and team, each organization's own documents, segregation, question quality
python -m scripts.org_test
if errorlevel 1 set FAILED=1
echo.
echo  3 of 4: every page in English and Urdu in a real browser (skipped if Playwright is not installed)
python -m scripts.ui_test
if errorlevel 1 set FAILED=1
echo.
echo  Layout at 4 screen sizes, light and dark
python -m scripts.layout_test
if errorlevel 1 set FAILED=1
echo.
echo  4 of 4: account and security tests (runs last: it uses up the sign-in limit on purpose)
python -m scripts.api_test
if errorlevel 1 set FAILED=1
:stop
taskkill /fi "WINDOWTITLE eq StartupGauge test server*" /t /f >nul 2>nul
echo.
if "%FAILED%"=="0" (echo  All tests passed. The pass or fail table is in docs\module1_test_results.md) else (echo  Some tests failed. Scroll up to see which ones, and send a screenshot to the team.)
pause
