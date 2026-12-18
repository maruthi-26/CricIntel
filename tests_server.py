"""Run the production app against a disposable classroom database for Playwright."""

from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from backend import store
from backend.app import app

if __name__ == "__main__":
    store.DB.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=store.DB.parent) as temp:
        store.DB = Path(temp) / "browser.sqlite"
        uvicorn.run(app, host="127.0.0.1", port=8031, log_level="warning")
