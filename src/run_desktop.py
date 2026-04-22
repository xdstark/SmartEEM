from __future__ import annotations

import logging
import os
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.main import app


def _runtime_base_dirs() -> list[Path]:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass))
        exe_dir = Path(sys.executable).resolve().parent
        candidates.extend(
            [
                exe_dir,
                exe_dir.parent / "Frameworks",
                exe_dir.parent / "Resources",
            ]
        )
    else:
        candidates.append(Path(__file__).resolve().parent)

    unique: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(resolved)
    return unique


def _default_log_path() -> Path:
    override = os.environ.get("SMARTEEM_LOG_PATH")
    if override:
        override_path = Path(override).expanduser()
        override_path.parent.mkdir(parents=True, exist_ok=True)
        return override_path.resolve()

    home = Path.home()
    if sys.platform == "darwin":
        log_dir = home / "Library" / "Logs" / "SmartEEM"
    elif os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        log_dir = root / "SmartEEM" / "Logs"
    else:
        root = Path(os.environ.get("XDG_STATE_HOME", home / ".local" / "state"))
        log_dir = root / "smarteem"

    fallback_dir = Path(tempfile.gettempdir()) / "smarteem"
    for candidate in (log_dir, fallback_dir):
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate / "smarteem.log"
        except OSError:
            continue

    return Path("smarteem.log").resolve()


def _frontend_dist_dir() -> Path:
    dev_dist = Path(__file__).resolve().parent / "frontend" / "dist"
    for base_dir in _runtime_base_dirs():
        bundled_dist = base_dir / "frontend_dist"
        if bundled_dist.exists():
            return bundled_dist
    if dev_dist.exists():
        return dev_dist
    raise FileNotFoundError(
        "src/frontend/dist was not found. Run 'npm run build' in the src/frontend directory before packaging."
    )


DIST_DIR = _frontend_dist_dir()


if (DIST_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    icon_path = DIST_DIR / "favicon.ico"
    if icon_path.exists():
        return FileResponse(icon_path)
    raise HTTPException(status_code=404, detail="favicon.ico not found.")


@app.get("/", include_in_schema=False)
def root() -> FileResponse:
    return FileResponse(DIST_DIR / "index.html")


@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str) -> FileResponse:
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API route not found.")
    candidate = DIST_DIR / full_path
    if candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(DIST_DIR / "index.html")


def _app_url(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def _is_smarteem_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"{_app_url(port)}/api/workspace/summary", timeout=1.2) as response:
            return 200 <= response.status < 300
    except Exception:
        return False


def _open_browser(port: int) -> None:
    if os.environ.get("SMARTEEM_NO_BROWSER") == "1":
        return
    time.sleep(1.5)
    webbrowser.open(_app_url(port))


def _should_open_browser(host: str) -> bool:
    if os.environ.get("SMARTEEM_NO_BROWSER") == "1":
        return False
    return host in {"127.0.0.1", "localhost"}


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        filename=str(_default_log_path()),
        filemode="a",
    )

    host = os.environ.get("SMARTEEM_HOST", "127.0.0.1")
    port = int(os.environ.get("SMARTEEM_PORT", "8000"))

    if host in {"127.0.0.1", "localhost"} and _is_smarteem_running(port):
        webbrowser.open(_app_url(port))
        raise SystemExit(0)

    if _should_open_browser(host):
        threading.Thread(target=_open_browser, args=(port,), daemon=True).start()

    try:
        uvicorn.run(
            app,
            host=host,
            port=port,
            log_config=None,
            access_log=False,
        )
    except OSError:
        if host in {"127.0.0.1", "localhost"} and _is_smarteem_running(port):
            webbrowser.open(_app_url(port))
            raise SystemExit(0)
        raise
