"""Helper for Test.bat: checks that port 8000 is free before testing, then waits until the test server answers.

    python -m scripts.wait_ready --free     exit 1 if StartupGauge is already running (close it first)
    python -m scripts.wait_ready            wait up to 3 minutes for the test server
"""
import sys
import time

import httpx

URL = "http://localhost:8000/api/health"

if "--free" in sys.argv:
    try:
        httpx.get(URL, timeout=2)
        print("  StartupGauge is already running. Close its window, then run Test.bat again.")
        sys.exit(1)
    except httpx.HTTPError:
        sys.exit(0)

for _ in range(180):
    try:
        if httpx.get(URL, timeout=2).status_code == 200:
            print("  Test server is ready.")
            sys.exit(0)
    except httpx.HTTPError:
        pass
    time.sleep(1)
print("  The test server did not start. Run Start_StartupGauge.bat once to see the error.")
sys.exit(1)
