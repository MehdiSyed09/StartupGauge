@echo off
title StartupGauge experiments
cd /d "%~dp0"
echo  Installing the extra libraries used only by the experiments...
python -m pip install faiss-cpu chromadb qdrant-client psycopg2-binary
echo  Running: top-3 vs top-6, index types, vector databases, embeddings, search parts,
echo  and plain AI vs StartupGauge (the last one needs a Gemini or Groq key). About 20 to 30 minutes...
python -m scripts.experiments
python -m scripts.write_benchmarks
echo.
echo  Results are on the Experiments page (Admin menu) and in eval\experiments\.
echo.
echo  Updating the CSV tables in eval\results_csv...
python -m scripts.export_results
pause
