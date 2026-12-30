"""Public HTTPS address for the panel / Telegram Mini App, kept alive across reboots and sleep.

Modes
- permanent: CLOUDFLARE_TUNNEL_TOKEN (+ PUBLIC_URL) → `cloudflared tunnel run --token …`; the address never
  changes. PUBLIC_URL alone = an address routed here by something else (Tailscale Funnel, own proxy).
- quick: `cloudflared tunnel --url …` → random *.trycloudflare.com (changes on every start).

The supervisor waits for the network, never takes the API host from an error line for the address,
restarts cloudflared when it exits, and checks the public address every minute from outside: after
3 failures (e.g. the laptop woke up from sleep) the tunnel is restarted. A new quick address is published
to the bot (menu button + fresh Panel message)."""

from __future__ import annotations

import logging
import re
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable

log = logging.getLogger("factory")
QUICK_RE = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com")
CHECK_EVERY = 60
GRACE = 120  # a new quick hostname needs up to ~1-2 min of DNS before it answers
FAILS_TO_RESTART = 3


def network_up(host: str = "api.trycloudflare.com") -> bool:
    try:
        socket.getaddrinfo(host, 443)
        return True
    except OSError:
        return False


def reachable(url: str, timeout: float = 15) -> bool:
    """True when the public address answers (any HTTP status below 500 from our app)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=timeout) as r:
            return r.status < 500
    except urllib.error.HTTPError as e:
        return e.code < 500  # 401/403/404 still prove the tunnel reaches the panel
    except (urllib.error.URLError, OSError, TimeoutError):
        return False


def parse_quick(line: str) -> str | None:
    m = QUICK_RE.search(line)
    return m.group(0) if m else None


class Supervisor:
    def __init__(
        self,
        port: int,
        publish: Callable[[str], None],
        *,
        token: str = "",
        public_url: str = "",
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.port = port
        self.publish = publish
        self.token = token
        self.public_url = public_url.rstrip("/")
        self.sleep = sleep
        self.proc: subprocess.Popen | None = None
        self.url = ""
        self.stop = threading.Event()

    @property
    def permanent(self) -> bool:
        return bool(self.public_url)

    def cmd(self) -> list[str]:
        if self.token:
            return ["cloudflared", "tunnel", "--no-autoupdate", "run", "--token", self.token]
        return ["cloudflared", "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{self.port}"]

    def start(self) -> None:
        """Start cloudflared (if needed) and learn the address (returns once known or the process died)."""
        if self.public_url and not self.token:  # routed by something else: nothing to run
            self.url = self.public_url
            return
        self.proc = subprocess.Popen(self.cmd(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        assert self.proc.stdout
        if self.permanent:
            self.url = self.public_url
        else:
            self.url = ""
            for line in self.proc.stdout:
                url = parse_quick(line)
                if url:
                    self.url = url
                    break
        threading.Thread(target=self._drain, args=(self.proc,), daemon=True).start()

    @staticmethod
    def _drain(proc: subprocess.Popen) -> None:
        for _ in proc.stdout or []:
            pass

    def kill(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def run_forever(self) -> None:
        published = ""
        while not self.stop.is_set():
            while not network_up() and not self.stop.is_set():
                self.sleep(5)
            try:
                self.start()
            except OSError as e:
                log.warning("cloudflared ishga tushmadi: %s", e)
                self.sleep(15)
                continue
            if not self.url:
                log.warning("tunnel manzili olinmadi (cloudflared to'xtadi), qayta urinish")
                self.kill()
                self.sleep(10)
                continue
            if self.url != published:
                try:
                    self.publish(self.url)
                    published = self.url
                except Exception:  # noqa: BLE001 - Telegram down must not kill the tunnel
                    log.exception("tunnel manzili e'lon qilinmadi")
            self._watch()
            self.kill()
            if not self.stop.is_set():
                log.info("tunnel qayta ishga tushirilmoqda")
                self.sleep(5)

    def _watch(self) -> None:
        """Return when the tunnel should be restarted."""
        started, fails = time.time(), 0
        while not self.stop.is_set():
            self.sleep(CHECK_EVERY)
            if self.proc and self.proc.poll() is not None:
                log.warning("cloudflared to'xtadi (kod %s)", self.proc.returncode)
                return
            if time.time() - started < GRACE:
                continue
            if reachable(self.url + "/app"):
                fails = 0
                continue
            fails += 1
            log.warning("tunnel javob bermadi (%d/%d): %s", fails, FAILS_TO_RESTART, self.url)
            if fails >= FAILS_TO_RESTART and network_up():
                if self.proc is None:  # external route (Tailscale/proxy): nothing we can restart
                    fails = 0
                    continue
                return


def start(port: int, publish: Callable[[str], None], token: str = "", public_url: str = "") -> Supervisor:
    sup = Supervisor(port, publish, token=token, public_url=public_url)
    threading.Thread(target=sup.run_forever, name="tunnel", daemon=True).start()
    return sup
