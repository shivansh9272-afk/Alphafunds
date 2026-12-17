"""
run.py
------
Start Alphafunds (API + web pages) with one command:

    python run.py                 live Yahoo Finance data  ->  http://localhost:8100
    python run.py --synthetic     offline simulated market (no internet needed)
    python run.py --port 8200 --no-browser

The first live start downloads ~19 years of daily prices for ~160 symbols
(a few minutes); the desks are then computed in the background.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import webbrowser


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Alphafunds model hedge fund")
    parser.add_argument("--synthetic", action="store_true", help="use the offline market simulator")
    parser.add_argument("--host", default=None, help="bind address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="port (default 8100)")
    parser.add_argument("--data-dir", default=None, help="where the price database is stored")
    parser.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()
    if args.synthetic:
        os.environ["ALPHAFUNDS_DATA_MODE"] = "synthetic"
    if args.host:
        os.environ["ALPHAFUNDS_HOST"] = args.host
    if args.port:
        os.environ["ALPHAFUNDS_PORT"] = str(args.port)
    if args.data_dir:
        os.environ["ALPHAFUNDS_DATA_DIR"] = args.data_dir

    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")
    for noisy in ("yfinance", "peewee", "urllib3", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    missing = []
    for mod in ("numpy", "pandas", "fastapi", "uvicorn", "pydantic"):
        try:
            __import__(mod)
        except Exception as exc:                 # ImportError, or a DLL blocked by Windows
            missing.append(f"  - {mod}: {exc}")
    if os.environ.get("ALPHAFUNDS_DATA_MODE", "live") != "synthetic":
        try:
            __import__("yfinance")
        except Exception as exc:
            missing.append(f"  - yfinance: {exc}")
    if missing:
        sys.exit("Alphafunds can't start - these packages are missing or blocked:\n" + "\n".join(missing)
                 + "\nRun:  pip install -r requirements.txt   (start.bat does this for you)")

    import uvicorn

    from backend.config import load_settings
    from backend.main import create_app

    settings = load_settings()
    app = create_app(settings)
    url = f"http://{'localhost' if settings.host in ('127.0.0.1', '0.0.0.0') else settings.host}:{settings.port}"
    print(f"\n  Alphafunds is starting ({settings.data_mode} data)  ->  {url}\n")
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
