"""With only a key set, the SDK talks to the hosted API; a URL still overrides it."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sandforge import sandbox  # noqa: E402

NAMES = [f"{p}_API_{k}" for p in ("PILLDROPS", "SANDFORGE", "E2B", "SANDBOX") for k in ("URL", "KEY")]


def _clean(monkeypatch, **env):
    for n in NAMES:
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setattr(sandbox, "_CONFIG_PATH", "/nonexistent/config.json")
    for k, v in env.items():
        monkeypatch.setenv(k, v)


def test_key_alone_uses_hosted_api(monkeypatch):
    _clean(monkeypatch, PILLDROPS_API_KEY="sf_live_x")
    assert sandbox.config() == {"api_url": "https://pilldrops.com", "key": "sf_live_x"}


def test_url_overrides_default(monkeypatch):
    _clean(monkeypatch, PILLDROPS_API_URL="http://localhost:8080/", PILLDROPS_API_KEY="k")
    assert sandbox.config()["api_url"] == "http://localhost:8080"
