"""Start StartupGauge:  python run.py   ->  opens http://localhost:8000 in the browser.

The browser address uses "localhost" (not 127.0.0.1) because Google sign-in only accepts the
address registered in Google Cloud, and http://localhost:8000 is the one in docs/GOOGLE_SIGN_IN.md."""
import sys
import webbrowser
from pathlib import Path
from threading import Timer

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

import uvicorn  # noqa: E402

from app.config import settings  # noqa: E402

if __name__ == "__main__":
    url = f"http://{settings.public_host}:{settings.port}"
    print(f"\n  StartupGauge is starting... open {url}\n  (keep this window open; press Ctrl+C to stop)\n")
    if "--no-browser" not in sys.argv:
        def open_when_ready():
            # the models take a few seconds to load; open the browser only once the app answers,
            # otherwise the first page loads without its settings (and without the Google button)
            import time
            import urllib.request
            for _ in range(120):
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{settings.port}/api/auth/config", timeout=2)
                    break
                except Exception:
                    time.sleep(1)
            webbrowser.open(url)
        Timer(1, open_when_ready).start()
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, log_level="warning")
