"""Fast ways to get clips into Studio without the slow trip through the internet tunnel.

* Wi-Fi / localhost link: the same Studio served straight from the notebook (http://<lan-ip>:<port>), logged
  in with a short-lived token. A phone on the same Wi-Fi uploads at Wi-Fi speed, and a browser on the
  notebook itself uploads instantly.
* "From this notebook": the owner picks files that already sit on the notebook (Downloads, Videos, …) and
  they are hard-linked (or copied) into the project: no upload at all.
"""

from __future__ import annotations

import os
import shutil
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from factory.studio import store

ROOT_NAMES = ("Downloads", "Videos", "Desktop", "Pictures", "Music", "Yuklanmalar", "Видео", "Загрузки")
MAX_LIST = 400
WORKERS = 4


def lan_ip() -> str | None:
    """The notebook's Wi-Fi/LAN address (no packet is sent: UDP connect only picks the route)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            sk.connect(("10.255.255.255", 1))
            ip = sk.getsockname()[0]
    except OSError:
        return None
    return None if ip.startswith("127.") else ip


def roots(home: Path | None = None) -> list[Path]:
    home = home or Path.home()
    out = [home / n for n in ROOT_NAMES if (home / n).is_dir()]
    return out or [home]


def _inside(path: Path, allowed: list[Path]) -> bool:
    rp = path.resolve()
    return any(rp == r.resolve() or rp.is_relative_to(r.resolve()) for r in allowed)


def listing(dir_: str = "", home: Path | None = None) -> dict[str, Any]:
    """Folders + media files of one allowed folder, newest first."""
    allowed = roots(home)
    d = Path(dir_).expanduser() if dir_ else allowed[0]
    if not d.is_dir() or not _inside(d, allowed):
        raise store.StudioError("folder_not_allowed")
    dirs, files = [], []
    with os.scandir(d) as it:
        for e in it:
            if e.name.startswith("."):
                continue
            try:
                if e.is_dir():
                    dirs.append({"path": e.path, "name": e.name})
                elif e.is_file() and store.kind_of(e.name):
                    st = e.stat()
                    files.append({"path": e.path, "name": e.name, "size": st.st_size,
                                  "mtime": st.st_mtime, "kind": store.kind_of(e.name)})  # fmt: skip
            except OSError:
                continue
    dirs.sort(key=lambda x: x["name"].lower())
    files.sort(key=lambda x: -x["mtime"])
    up = str(d.parent) if d.parent != d and _inside(d.parent, allowed) else None
    return {"dir": str(d), "up": up, "roots": [{"path": str(r), "name": r.name} for r in allowed],
            "dirs": dirs, "files": files[:MAX_LIST]}  # fmt: skip


def _bring(src: Path, dst: Path) -> None:
    """Hard link = instant and no extra disk; falls back to a copy across filesystems."""
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def import_files(pid: str, paths: list[str], home: Path | None = None) -> tuple[list[dict], list[dict]]:
    """Add notebook files to a project in parallel. Returns (assets, errors)."""
    allowed = roots(home)
    media = store.pdir(pid) / "media"
    p = store.load(pid)
    jobs = []
    for i, raw in enumerate(paths):
        src = Path(raw)
        if not src.is_file() or not _inside(src, allowed) or not store.kind_of(src.name):
            jobs.append((raw, None, None))
            continue
        jobs.append((raw, src, media / f"_up_local{i}_{os.getpid()}{src.suffix.lower()}"))

    def one(job: tuple[str, Path | None, Path | None]) -> tuple[str, dict | None, str]:
        raw, src, tmp = job
        if not src or not tmp:
            return raw, None, "not_allowed"
        try:
            _bring(src, tmp)
            return raw, store.add_asset(p, tmp, src.name), ""
        except (OSError, store.StudioError) as e:
            if tmp:
                tmp.unlink(missing_ok=True)
            return raw, None, str(e)

    with ThreadPoolExecutor(WORKERS) as ex:
        results = list(ex.map(one, jobs))  # keeps the picked order
    with store._lock:
        fresh = store.load(pid)  # parallel browser uploads may have added assets meanwhile
        for _, a, _ in results:
            if a:
                fresh["assets"][a["id"]] = a
        store.save(fresh)
    assets = [a for _, a, _ in results if a]
    errors = [{"path": raw, "error": err} for raw, a, err in results if not a]
    return assets, errors
