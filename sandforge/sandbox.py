"""SandForge sandbox client. See package docstring for usage."""
import hashlib
import hmac
import io
import json
import os
import tarfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional, Union
from urllib.parse import quote

import requests


class APIError(RuntimeError):
    """An HTTP failure from the PillDrops API, with the status and the response body."""

    def __init__(self, message: str, response: requests.Response):
        super().__init__(message)
        self.status = response.status_code
        self.body = response.text


class AuthError(APIError, PermissionError):
    """The API refused the key (401). Still a PermissionError, as before."""

DEFAULT_API_URL = "https://pilldrops.com"
_CONFIG_PATH = os.environ.get("SANDFORGE_CONFIG") or str(Path.home() / ".sandforge" / "config.json")


def config() -> Dict[str, str]:
    """Resolve (api_url, key) from env, then ~/.sandforge/config.json, then the hosted API.

    Env wins over the config file so CI can override a developer login. E2B_/
    SANDBOX_ names are accepted so code written against those keeps working.
    """
    url = (os.environ.get("PILLDROPS_API_URL") or os.environ.get("SANDFORGE_API_URL")
           or os.environ.get("E2B_API_URL") or os.environ.get("SANDBOX_API_URL") or "")
    key = (os.environ.get("PILLDROPS_API_KEY") or os.environ.get("SANDFORGE_API_KEY")
           or os.environ.get("E2B_API_KEY") or os.environ.get("SANDBOX_API_KEY") or "")
    if not (url and key):
        try:
            with open(_CONFIG_PATH) as f:
                c = json.load(f)
            url = url or c.get("api_url", "")
            key = key or c.get("key", "")
        except (OSError, ValueError):
            pass
    return {"api_url": (url or DEFAULT_API_URL).rstrip("/"), "key": key}


@dataclass
class ExecResult:
    stdout: str
    stderr: str
    exit_code: int
    truncated: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0

    def check(self) -> "ExecResult":
        """Raise if the command failed (like subprocess.check_call)."""
        if not self.ok:
            raise RuntimeError(f"command exited {self.exit_code}:\n{self.stderr or self.stdout}")
        return self


class _Filesystem:
    def __init__(self, sb: "Sandbox"):
        self._sb = sb

    def write(self, path: str, content: Union[str, bytes]) -> None:
        if isinstance(content, str):
            content = content.encode()
        self._sb._req("POST", f"/v1/sandboxes/{self._sb.id}/files", params={"path": path},
                      data=content, headers={"Content-Type": "application/octet-stream"})

    def read(self, path: str) -> str:
        r = self._sb._req("GET", f"/v1/sandboxes/{self._sb.id}/files", params={"path": path})
        return r.text

    def list(self, path: str = ".") -> List[Dict]:
        r = self._sb._req("GET", f"/v1/sandboxes/{self._sb.id}/filesystem/list", params={"path": path})
        body = r.json()
        return body.get("entries", []) if isinstance(body, dict) else body


class Sandbox:
    """A running sandbox. Prefer `Sandbox.create(...)` and use it as a context
    manager so it is always killed."""

    def __init__(self, sandbox_id: str, session: requests.Session, base: str, info: Optional[dict] = None):
        self.id = sandbox_id
        self._s = session
        self._base = base
        self._info = info or {}
        self.files = _Filesystem(self)

    # ── construction ─────────────────────────────────────────────────────────
    @classmethod
    def create(
        cls,
        template: str = "python-3.11",
        *,
        image: Optional[str] = None,
        start: Optional[str] = None,
        ports: Optional[List[int]] = None,
        env: Optional[Union[Dict[str, str], List[str]]] = None,
        vcpu: int = 0,
        mem_mb: int = 0,
        storage_mb: int = 0,
        timeout: int = 0,
        secret_refs: Optional[List[str]] = None,
        agent_mode: Optional[str] = None,
        public: bool = False,
        api_url: Optional[str] = None,
        api_key: Optional[str] = None,
    ) -> "Sandbox":
        cfg = config()
        base = (api_url or cfg["api_url"]).rstrip("/")
        key = api_key or cfg["key"]
        if not base:
            raise RuntimeError("no API URL — set PILLDROPS_API_URL to your PillDrops server")
        s = requests.Session()
        if key:
            s.headers["Authorization"] = f"Bearer {key}"

        # client:"sdk" tags this create as agent-originated for attribution.
        body: Dict[str, object] = {"template": template, "client": "sdk"}
        if image:
            body["image"] = image
        if start:
            body["start"] = start
        if ports:
            body["ports"] = list(ports)
        if env:
            body["env"] = ([f"{k}={v}" for k, v in env.items()] if isinstance(env, dict) else list(env))
        if vcpu:
            body["vcpu"] = vcpu
        if mem_mb:
            body["memory_mb"] = mem_mb
        if storage_mb:
            body["storage_mb"] = storage_mb
        if timeout:
            body["timeout"] = timeout
        if secret_refs:
            body["secret_refs"] = list(secret_refs)
        if agent_mode:
            body["agent_mode"] = agent_mode
        if public:
            # Previews open without a token, so the URL can be shared or opened in any browser.
            body["public"] = True

        r = s.post(f"{base}/v1/sandboxes", json=body, timeout=180)
        if r.status_code == 401:
            raise AuthError("invalid API key — check PILLDROPS_API_KEY", r)
        if not r.ok:
            raise APIError(f"create failed ({r.status_code}): {r.text}", r)
        data = r.json()
        return cls(data["id"], s, base, info=data)

    @classmethod
    def connect(cls, sandbox_id: str, *, api_url: Optional[str] = None,
                api_key: Optional[str] = None) -> "Sandbox":
        """Reattach to an existing sandbox by id (E2B Sandbox.connect parity).
        Agent processes restart; this recovers the handle without losing state."""
        cfg = config()
        base = (api_url or cfg["api_url"]).rstrip("/")
        key = api_key or cfg["key"]
        s = requests.Session()
        if key:
            s.headers["Authorization"] = f"Bearer {key}"
        r = s.get(f"{base}/v1/sandboxes/{sandbox_id}", timeout=30)
        if r.status_code == 404:
            raise APIError(f"sandbox not found: {sandbox_id}", r)
        if not r.ok:
            raise APIError(f"connect failed ({r.status_code}): {r.text[:200]}", r)
        return cls(sandbox_id, s, base, info=r.json())

    @classmethod
    def list(cls, *, api_url: Optional[str] = None,
             api_key: Optional[str] = None) -> List[Dict]:
        """List the caller's sandboxes (E2B Sandbox.list parity)."""
        cfg = config()
        base = (api_url or cfg["api_url"]).rstrip("/")
        key = api_key or cfg["key"]
        s = requests.Session()
        if key:
            s.headers["Authorization"] = f"Bearer {key}"
        r = s.get(f"{base}/v1/sandboxes", timeout=30)
        if not r.ok:
            raise APIError(f"list failed ({r.status_code}): {r.text[:200]}", r)
        data = r.json()
        # The API returns either a bare list or {"sandboxes": [...]}.
        return data.get("sandboxes", data) if isinstance(data, dict) else data

    # ── properties ───────────────────────────────────────────────────────────
    @property
    def url(self) -> Optional[str]:
        """Public preview URL for the app port (None until a port is published)."""
        return self._info.get("url") or self._info.get("app_url")

    @property
    def cdp_url(self) -> Optional[str]:
        """WebSocket URL for Chrome DevTools Protocol on `browser` sandboxes (Playwright, Puppeteer,
        browser-use); it carries its own token. None for other templates."""
        return self._info.get("cdp_url")

    @property
    def template(self) -> str:
        return self._info.get("template", "")

    @property
    def status(self) -> str:
        return self._info.get("status") or self._info.get("state", "")

    @property
    def agent(self) -> "Agent":
        """The agent API of this sandbox (agent templates such as `claude`)."""
        return Agent(self.id, session=self._s, api_url=self._base)

    # ── execution ────────────────────────────────────────────────────────────
    def run(self, cmd: str, cwd: str = "", timeout: int = 60,
            env: Optional[Dict[str, str]] = None) -> ExecResult:
        """Run a command. `env` injects per-command environment variables (E2B
        SDK `envs=` parity) on top of the sandbox's create-time env."""
        body: Dict[str, object] = {"cmd": cmd, "cwd": cwd, "timeout": timeout}
        if env:
            body["env"] = dict(env)
        r = self._req("POST", f"/v1/sandboxes/{self.id}/exec",
                      json=body, timeout=timeout + 20)
        d = r.json()
        return ExecResult(d.get("stdout", ""), d.get("stderr", ""),
                          d.get("exit_code", -1), d.get("truncated", False))

    def run_stream(self, cmd: str, cwd: str = "", timeout: int = 60,
                   env: Optional[Dict[str, str]] = None,
                   on_stdout: Optional[Callable[[str], None]] = None,
                   on_stderr: Optional[Callable[[str], None]] = None) -> ExecResult:
        """Like run(), but calls on_stdout and on_stderr with output as the command prints it."""
        body: Dict[str, object] = {"cmd": cmd, "cwd": cwd, "timeout": timeout}
        if env:
            body["env"] = dict(env)
        path = f"/v1/sandboxes/{self.id}/exec/stream"
        r = self._s.post(f"{self._base}{path}", json=body, stream=True, timeout=(30, timeout + 20))
        try:
            if not r.ok:
                raise APIError(f"POST {path} → {r.status_code}: {r.text[:200]}", r)
            out: Dict[str, str] = {"stdout": "", "stderr": ""}
            exit_code, truncated = -1, False
            for line in r.iter_lines(decode_unicode=True):
                if not line.startswith("data: "):
                    continue
                frame = json.loads(line[6:])
                kind = frame.get("type")
                if kind in out:
                    out[kind] += frame["data"]
                    callback = on_stdout if kind == "stdout" else on_stderr
                    if callback:
                        callback(frame["data"])
                elif kind == "exit":
                    exit_code, truncated = frame.get("code", -1), frame.get("truncated", False)
                elif kind == "error":
                    raise APIError(f"exec failed: {frame.get('error')}", r)
        finally:
            r.close()
        return ExecResult(out["stdout"], out["stderr"], exit_code, truncated)

    def host(self, port: int) -> str:
        """Public preview URL for any guest port (E2B get_host parity). With
        multi-port sandboxes every bound port is reachable at <port>-<id>."""
        u = self.url or ""
        if "://" in u:
            scheme, rest = u.split("://", 1)
            hostpart = rest.split("/", 1)[0]
            dot = hostpart.find(".")
            if dot > 0 and "-" in hostpart[:dot]:  # hostpart == <port>-<id>.<domain>
                domain = hostpart[dot + 1:]
                return f"{scheme}://{port}-{self.id}.{domain}"
        return f"{self._base}/preview/{self.id}/{port}/"

    def run_code(self, code: str, lang: str = "python") -> ExecResult:
        """Write a snippet to a workspace file and run it — the E2B-style convenience."""
        ext = {"python": "py", "node": "js", "bash": "sh"}.get(lang, "txt")
        runner = {"python": "python3", "node": "node", "bash": "bash"}.get(lang, "cat")
        # A relative path: the /files API and exec's cwd both start at the
        # sandbox home, so it is visible to both.
        name = f"_sf_{int(time.time()*1000)}.{ext}"
        self.files.write(name, code)
        return self.run(f"{runner} {name}")

    # ── files (directory-aware; relative paths start at the sandbox home) ────
    def upload(self, local: str, remote: str) -> None:
        """Upload a file or an entire directory. A relative remote is under the
        sandbox home; an absolute one is used as given."""
        p = Path(local)
        if p.is_dir():
            self._upload_tar(p, remote)
        else:
            self.files.write(remote, p.read_bytes())

    def _upload_tar(self, local_dir: Path, remote: str) -> None:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            tar.add(str(local_dir), arcname=".")
        buf.seek(0)
        # Upload the tar into the home, then untar it via exec (cwd is the home,
        # so the relative tar path resolves).
        tmp = f"_sf_up_{int(time.time()*1000)}.tgz"
        self.files.write(tmp, buf.read())
        self.run(f"mkdir -p {remote} && tar -xzf {tmp} -C {remote} && rm -f {tmp}").check()

    def download(self, remote: str, local: str) -> None:
        """Download a file (to a local path) or a directory (unpacked into local)."""
        if self.run(f"test -d {remote} && echo DIR || echo FILE").stdout.startswith("DIR"):
            tmp = f"_sf_dl_{int(time.time()*1000)}.tgz"
            self.run(f"tar -czf {tmp} -C {remote} .").check()
            r = self._req("GET", f"/v1/sandboxes/{self.id}/files?path={tmp}")
            self.run(f"rm -f {tmp}")
            with tarfile.open(fileobj=io.BytesIO(r.content), mode="r:gz") as t:
                members = [m for m in t.getmembers()
                           if not (m.name.startswith("..") or os.path.isabs(m.name))]
                Path(local).mkdir(parents=True, exist_ok=True)
                t.extractall(local, members=members)
        else:
            r = self._req("GET", f"/v1/sandboxes/{self.id}/files", params={"path": remote})
            Path(local).write_bytes(r.content)

    # ── lifecycle ────────────────────────────────────────────────────────────
    def pause(self) -> None:
        self._req("POST", f"/v1/sandboxes/{self.id}/pause")

    def resume(self) -> None:
        self._req("POST", f"/v1/sandboxes/{self.id}/resume")

    def set_timeout(self, seconds: int) -> None:
        self._req("POST", f"/v1/sandboxes/{self.id}/timeout", json={"seconds": seconds})

    def logs(self) -> list:
        return self._req("GET", f"/v1/sandboxes/{self.id}/logs").json()

    def metrics(self) -> dict:
        return self._req("GET", f"/v1/sandboxes/{self.id}/metrics").json()

    def kill(self) -> None:
        try:
            self._s.delete(f"{self._base}/v1/sandboxes/{self.id}", timeout=30)
        except requests.RequestException:
            pass

    # ── plumbing ─────────────────────────────────────────────────────────────
    def _req(self, method: str, path: str, timeout: int = 30, **kw) -> requests.Response:
        r = self._s.request(method, f"{self._base}{path}", timeout=timeout, **kw)
        if r.status_code == 404:
            raise APIError(f"not found: {path}", r)
        if not r.ok:
            raise APIError(f"{method} {path} → {r.status_code}: {r.text[:200]}", r)
        return r

    def __enter__(self) -> "Sandbox":
        return self

    def __exit__(self, *_):
        self.kill()

    def __repr__(self) -> str:
        return f"Sandbox(id={self.id!r}, template={self.template!r})"


def build_image(context_dir: str, tag: str, *,
                api_url: Optional[str] = None, api_key: Optional[str] = None) -> str:
    """Build a custom image from a local context (Dockerfile at its root) on the
    fleet and return the launchable tag:

        img = build_image("./myapp", "myapp")
        with Sandbox.create(image=img) as sb:
            ...
    """
    cfg = config()
    base = (api_url or cfg["api_url"]).rstrip("/")
    key = api_key or cfg["key"]
    if not base:
        raise RuntimeError("no API URL — set PILLDROPS_API_URL to your PillDrops server")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        tar.add(context_dir, arcname=".")
    buf.seek(0)
    s = requests.Session()
    if key:
        s.headers["Authorization"] = f"Bearer {key}"
    r = s.post(f"{base}/v1/images/build", params={"name": tag}, data=buf.read(),
               headers={"Content-Type": "application/octet-stream"}, timeout=1500)
    if not r.ok:
        raise APIError(f"image build request failed ({r.status_code}): {r.text[:300]}", r)
    d = r.json()
    if not d.get("ok"):
        raise RuntimeError("image build failed:\n" + (d.get("log") or "")[-2000:])
    return d["tag"]


class Templates:
    """List available templates."""

    def __init__(self, api_url: Optional[str] = None, api_key: Optional[str] = None):
        cfg = config()
        self._base = (api_url or cfg["api_url"]).rstrip("/")
        self._s = requests.Session()
        key = api_key or cfg["key"]
        if key:
            self._s.headers["Authorization"] = f"Bearer {key}"

    def list(self) -> list:
        return self._s.get(f"{self._base}/v1/templates", timeout=15).json()


class Webhooks:
    """Org-level webhooks: a signed POST for sandbox lifecycle events."""

    def __init__(self, api_url: Optional[str] = None, api_key: Optional[str] = None):
        cfg = config()
        self._base = (api_url or cfg["api_url"]).rstrip("/")
        if not self._base:
            raise RuntimeError("no API URL — set PILLDROPS_API_URL to your PillDrops server")
        self._s = requests.Session()
        key = api_key or cfg["key"]
        if key:
            self._s.headers["Authorization"] = f"Bearer {key}"

    def _req(self, method: str, path: str, **kw) -> dict:
        r = self._s.request(method, f"{self._base}{path}", timeout=30, **kw)
        if r.status_code == 404:
            raise APIError(f"not found: {path}", r)
        if not r.ok:
            raise APIError(f"{method} {path} → {r.status_code}: {r.text[:200]}", r)
        return r.json()

    def list(self) -> List[Dict]:
        return self._req("GET", "/v1/webhooks").get("webhooks", [])

    def create(self, url: str, events: List[str]) -> dict:
        """Register an endpoint. The reply's "secret" signs every delivery and
        is not returned again."""
        return self._req("POST", "/v1/webhooks", json={"url": url, "events": list(events)})

    def delete(self, webhook_id: str) -> None:
        self._req("DELETE", f"/v1/webhooks/{webhook_id}")

    def test(self, webhook_id: str) -> dict:
        """Send one signed probe. A failing endpoint returns ok=False, it does not raise."""
        return self._req("POST", f"/v1/webhooks/{webhook_id}/test")

    def set_enabled(self, webhook_id: str, enabled: bool) -> dict:
        return self._req("POST", f"/v1/webhooks/{webhook_id}/toggle", json={"enabled": enabled})

    def deliveries(self) -> List[Dict]:
        """Recent deliveries, newest first."""
        return self._req("GET", "/v1/webhooks/deliveries").get("deliveries", [])


class Functions:
    """Functions: code that starts on request and scales to zero when idle."""

    def __init__(self, api_url: Optional[str] = None, api_key: Optional[str] = None):
        cfg = config()
        self._base = (api_url or cfg["api_url"]).rstrip("/")
        if not self._base:
            raise RuntimeError("no API URL — set PILLDROPS_API_URL to your PillDrops server")
        self._s = requests.Session()
        key = api_key or cfg["key"]
        if key:
            self._s.headers["Authorization"] = f"Bearer {key}"

    def _req(self, method: str, path: str, **kw) -> dict:
        r = self._s.request(method, f"{self._base}{path}", timeout=30, **kw)
        if r.status_code == 404:
            raise APIError(f"not found: {path}", r)
        if not r.ok:
            raise APIError(f"{method} {path} → {r.status_code}: {r.text[:200]}", r)
        return r.json()

    @staticmethod
    def _path(name: str) -> str:
        return f"/v1/functions/{quote(name, safe='')}"

    def list(self) -> List[Dict]:
        return self._req("GET", "/v1/functions").get("functions", [])

    def get(self, name: str) -> dict:
        return self._req("GET", self._path(name))

    def create(self, name: str, start: str, *, template: Optional[str] = None, port: Optional[int] = None,
               vcpu: Optional[int] = None, memory_mb: Optional[int] = None, max_replicas: Optional[int] = None,
               replica_concurrency: Optional[int] = None, idle_timeout: Optional[int] = None,
               public: Optional[bool] = None, env: Optional[Dict[str, str]] = None,
               files: Optional[List[Dict[str, str]]] = None) -> dict:
        """files is [{"path", "content"}]. idle_timeout=0 keeps one replica warm."""
        body = {k: v for k, v in locals().items() if k != "self" and v is not None}
        return self._req("POST", "/v1/functions", json=body)

    def update(self, name: str, *, start: Optional[str] = None, template: Optional[str] = None,
               port: Optional[int] = None, vcpu: Optional[int] = None, memory_mb: Optional[int] = None,
               max_replicas: Optional[int] = None, replica_concurrency: Optional[int] = None,
               idle_timeout: Optional[int] = None, public: Optional[bool] = None,
               env: Optional[Dict[str, str]] = None, files: Optional[List[Dict[str, str]]] = None) -> None:
        """Send only the fields given; the rest keep their stored values. env={} clears env."""
        body = {k: v for k, v in locals().items() if k not in ("self", "name") and v is not None}
        self._req("PUT", self._path(name), json=body)

    def delete(self, name: str) -> None:
        self._req("DELETE", self._path(name))

    def invoke(self, name: str, path: str = "", *, method: str = "POST", **kw) -> requests.Response:
        """Call the function with the API key. Returns the handler's response as
        is, whatever its status; kw goes to requests (json=, data=, headers=, params=)."""
        return self._call(self._s, f"{self._base}{self._path(name)}/invoke", path, method, kw)

    def public_url(self, public_id: str) -> str:
        """Key-less invoke URL of a public function (its "public_id")."""
        return f"{self._base}/v1/public/functions/{quote(public_id, safe='')}/invoke"

    def invoke_public(self, public_id: str, path: str = "", *, method: str = "POST", **kw) -> requests.Response:
        """Like invoke, through the public URL and without the API key."""
        return self._call(requests, self.public_url(public_id), path, method, kw)

    @staticmethod
    def _call(client, url: str, path: str, method: str, kw: dict) -> requests.Response:
        if path.strip("/"):
            url += "/" + quote(path.lstrip("/"), safe="/")
        kw.setdefault("timeout", 60)
        return client.request(method, url, **kw)

    def rename(self, name: str, new_name: str) -> dict:
        """The old invoke URL keeps working until "old_name_forwards_until" (unix seconds)."""
        return self._req("POST", f"{self._path(name)}/rename", json={"name": new_name})

    def deployments(self, name: str) -> List[Dict]:
        """Deployments, newest first; the first one is what runs."""
        return self._req("GET", f"{self._path(name)}/deployments").get("deployments", [])

    def rollback(self, name: str, deployment_id: str) -> None:
        """Raises APIError with status 409 when that deployment's code was not kept."""
        self._req("POST", f"{self._path(name)}/deployments/{quote(deployment_id, safe='')}/rollback")


_FINAL_TURN_EVENTS = {"turn.finished", "turn.failed", "turn.interrupted"}


class Agent:
    """The agent API of one sandbox. With an agent token from `create_token`, pass the
    sandbox's own origin as `api_url`: `https://agent-<sandbox id>.pilldrops.app`."""

    def __init__(self, sandbox_id: str, api_url: Optional[str] = None, api_key: Optional[str] = None,
                 session: Optional[requests.Session] = None):
        cfg = config()
        self.sandbox_id = sandbox_id
        self._base = (api_url or cfg["api_url"]).rstrip("/")
        if not self._base:
            raise RuntimeError("no API URL — set PILLDROPS_API_URL to your PillDrops server")
        key = api_key or cfg["key"]
        if session is None:
            session = requests.Session()
            if key:
                session.headers["Authorization"] = f"Bearer {key}"
        self._s = session

    # An agent token is honoured only on the sandbox's own origin, where the host names the sandbox.
    def _path(self, sub: str) -> str:
        if self._s.headers.get("Authorization", "").startswith("Bearer sfa_"):
            return f"/v1/agent{sub}"
        return f"/v1/sandboxes/{quote(self.sandbox_id, safe='')}/agent{sub}"

    def _req(self, method: str, sub: str, **kw) -> dict:
        path = self._path(sub)
        r = self._s.request(method, f"{self._base}{path}", timeout=30, **kw)
        if not r.ok:
            raise APIError(f"{method} {path} → {r.status_code}: {r.text[:200]}", r)
        return r.json()

    def ask(self, message: str, *, thread: Optional[str] = None, mode: Optional[str] = None,
            priority: bool = False, wake: Optional[bool] = None, repo: Optional[str] = None,
            ref: Optional[str] = None, startup_wait: float = 60) -> dict:
        """Queue a task and return at once: `{turn_id, state, seq, woke_sandbox, stream}`.
        `thread` is `latest` (default), `new`, or a chat id. With `thread="new"`, `repo`
        clones a git URL for the chat into its own folder on a new `claude/...` branch,
        at `ref` if given. Retries for up to `startup_wait` seconds while a just-created
        agent is still starting."""
        body: Dict[str, object] = {"message": message}
        if thread:
            body["thread"] = thread
        if mode:
            body["mode"] = mode
        if priority:
            body["priority"] = True
        if wake is not None:
            body["wake"] = wake
        if repo:
            body["repo"] = repo
        if ref:
            body["ref"] = ref
        deadline = time.monotonic() + startup_wait
        while True:
            try:
                return self._req("POST", "/turns", json=body)
            except APIError as err:
                # A 503 agent_unreachable was never queued, so retrying cannot run the task twice.
                starting = err.status == 503 and "agent_unreachable" in err.body
                if not starting or time.monotonic() >= deadline:
                    raise
                time.sleep(1)

    def run(self, message: str, *, on_text: Optional[Callable[[str], None]] = None, **ask) -> dict:
        """Queue a task and wait for it to end, passing each piece of output to `on_text`."""
        accepted = self.ask(message, **ask)
        events = self.events(since_seq=accepted["seq"])
        try:
            for ev in events:
                if ev.get("turn_id") != accepted["turn_id"]:
                    continue
                text = (ev.get("payload") or {}).get("text")
                if ev.get("type") == "turn.output" and on_text and isinstance(text, str):
                    on_text(text)
                if ev.get("type") in _FINAL_TURN_EVENTS:
                    break
        finally:
            events.close()
        return self.turn(accepted["turn_id"])

    def events(self, since_seq: int = 0) -> Iterator[dict]:
        """Live events after `since_seq` (0 replays everything kept). The stream does not
        end on its own: break out of the loop or call `.close()` on it."""
        path = self._path("/events")
        r = self._s.get(f"{self._base}{path}", params={"since_seq": since_seq},
                        headers={"Accept": "text/event-stream"}, stream=True, timeout=(30, None))
        try:
            if not r.ok:
                raise APIError(f"GET {path} → {r.status_code}: {r.text[:200]}", r)
            data: List[str] = []
            for line in r.iter_lines(decode_unicode=True):
                if line:
                    if line.startswith("data:"):
                        data.append(line[6:] if line.startswith("data: ") else line[5:])
                elif data:
                    yield json.loads("\n".join(data))
                    data = []
        finally:
            r.close()

    def turn(self, turn_id: str) -> dict:
        return self._req("GET", f"/turns/{quote(turn_id, safe='')}")

    def turns(self) -> List[Dict]:
        """Newest first."""
        return self._req("GET", "/turns").get("turns", [])

    def interrupt(self, turn_id: str, grace_seconds: Optional[int] = None) -> None:
        """Stop a running turn; output so far is kept."""
        self._req("POST", f"/turns/{quote(turn_id, safe='')}/interrupt",
                  json={} if grace_seconds is None else {"grace_seconds": grace_seconds})

    def chats(self) -> List[Dict]:
        """Newest activity first, archived ones included. Answers without waking a paused sandbox."""
        return self._req("GET", "/chats").get("chats", [])

    def pull_request(self, chat_id: str, *, title: Optional[str] = None, body: Optional[str] = None,
                     draft: bool = False) -> dict:
        """For a chat started with `repo`: commit its changes, push its branch and open a GitHub
        pull request with the sandbox's GIT_TOKEN. Returns `{url, number, branch, base}`."""
        payload: Dict[str, object] = {}
        if title:
            payload["title"] = title
        if body:
            payload["body"] = body
        if draft:
            payload["draft"] = True
        return self._req("POST", f"/chats/{quote(chat_id, safe='')}/pull-request", json=payload)

    def update_chat(self, chat_id: str, *, title: Optional[str] = None, archived: Optional[bool] = None) -> dict:
        """An empty title goes back to the chat's first message."""
        changes: Dict[str, object] = {}
        if title is not None:
            changes["title"] = title
        if archived is not None:
            changes["archived"] = archived
        return self._req("PATCH", f"/chats/{quote(chat_id, safe='')}", json=changes)

    def status(self) -> dict:
        """`{agent, session}`: which agent and whether it remembers chats, then session state."""
        return self._req("GET", "/status")

    def approvals(self) -> dict:
        """Pending and recent tool approvals (guided mode). A 501 APIError means this agent cannot ask."""
        return self._req("GET", "/approvals")

    def decide(self, approval_id: str, decision: str, remember: Optional[str] = None) -> dict:
        """`decision` is `allow` or `deny`; `remember` is `once`, `session` or `sandbox`."""
        body = {"decision": decision}
        if remember:
            body["remember"] = remember
        return self._req("POST", f"/approvals/{quote(approval_id, safe='')}", json=body)

    def create_token(self, scopes: List[str], *, label: Optional[str] = None,
                     ttl_seconds: Optional[int] = None) -> dict:
        """A token for this sandbox only, to hand out instead of the org key. Needs the org
        key. `token.secret` is returned only here."""
        body: Dict[str, object] = {"scopes": list(scopes)}
        if label:
            body["label"] = label
        if ttl_seconds:
            body["ttl_seconds"] = ttl_seconds
        return self._req("POST", "/tokens", json=body)


def verify_webhook_signature(secret: str, timestamp: str, signature: str,
                             body: Union[str, bytes], tolerance: int = 300) -> bool:
    """Check a delivery against its x-pilldrops-timestamp and
    x-pilldrops-signature headers. Pass the raw request body, not re-serialized
    JSON. False for a bad signature or a timestamp more than `tolerance` seconds
    from now."""
    if not (timestamp.isascii() and timestamp.isdigit()):
        return False
    if abs(time.time() - int(timestamp)) > tolerance:
        return False
    if isinstance(body, str):
        body = body.encode()
    expected = "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + body,
                                    hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())
