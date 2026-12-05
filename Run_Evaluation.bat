@echo off
title StartupGauge evaluation
cd /d "%~dp0"
echo  Running the 60-question evaluation. Uses the AI keys if they are set, otherwise offline mode.
python -m scripts.run_eval
python -m scripts.write_benchmarks
echo.
echo  Results are on the Evaluation page and in eval\reports\.
echo.
echo  Updating the CSV tables in eval\results_csv...
python -m scripts.export_results
pause
