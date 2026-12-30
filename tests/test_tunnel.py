"""Public address supervisor: no fake URL from error lines, restart on death / unreachable."""

from factory.panel import tunnel


def test_parse_quick_ignores_api_host_from_errors():
    err = 'ERR failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": no such host'
    assert tunnel.parse_quick(err) is None
    ok = "INF |  https://glow-attention-santa-fixes.trycloudflare.com  |"
    assert tunnel.parse_quick(ok) == "https://glow-attention-santa-fixes.trycloudflare.com"


class FakeProc:
    def __init__(self, lines, code=None):
        self.stdout = iter(lines)
        self.returncode = code

    def poll(self):
        return self.returncode

    def terminate(self):
        self.returncode = 0

    def wait(self, t=None):
        return 0


def test_quick_tunnel_restarts_and_republishes_new_address(monkeypatch):
    urls = iter(["https://one-two.trycloudflare.com", "https://three-four.trycloudflare.com"])
    published = []
    procs = []

    def popen(cmd, **k):
        assert "--url" in cmd
        p = FakeProc([f"INF | {next(urls)} |"])
        procs.append(p)
        return p

    monkeypatch.setattr(tunnel.subprocess, "Popen", popen)
    monkeypatch.setattr(tunnel, "network_up", lambda host="": True)
    monkeypatch.setattr(tunnel, "GRACE", 0)
    monkeypatch.setattr(tunnel, "reachable", lambda url, timeout=15: False)  # laptop woke from sleep

    sup = tunnel.Supervisor(8000, lambda u: (published.append(u), len(published) == 2 and sup.stop.set()))
    sup.sleep = lambda s: None
    sup.run_forever()
    assert published == ["https://one-two.trycloudflare.com", "https://three-four.trycloudflare.com"]
    assert procs[0].returncode == 0  # old cloudflared stopped


def test_permanent_token_keeps_one_address(monkeypatch):
    cmds, published = [], []

    def popen(cmd, **k):
        cmds.append(cmd)
        return FakeProc(["INF Registered tunnel connection"], code=1)  # dies -> restarted

    monkeypatch.setattr(tunnel.subprocess, "Popen", popen)
    monkeypatch.setattr(tunnel, "network_up", lambda host="": True)
    sup = tunnel.Supervisor(8000, published.append, token="tok", public_url="https://panel.example.com/")

    def sleep(s):
        if len(cmds) >= 2:
            sup.stop.set()

    sup.sleep = sleep
    sup.run_forever()
    assert cmds[0][-2:] == ["--token", "tok"] and len(cmds) >= 2
    assert published == ["https://panel.example.com"]  # same address, announced once


def test_waits_for_network(monkeypatch):
    state = {"n": 0}

    def up(host=""):
        state["n"] += 1
        return state["n"] > 3

    monkeypatch.setattr(tunnel, "network_up", up)
    sup = tunnel.Supervisor(8000, lambda u: sup.stop.set(), public_url="https://ts.example.net")
    sup.sleep = lambda s: None
    sup.run_forever()
    assert state["n"] == 4 and sup.url == "https://ts.example.net"
