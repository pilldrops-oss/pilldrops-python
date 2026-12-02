[English](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.md) · [Español](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.es.md) · [Português](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.pt-BR.md) · **Deutsch** · [Français](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.fr.md) · [日本語](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.ja.md)

# PillDrops Python-SDK

Der Python-Client für [PillDrops](https://github.com/pilldrops-oss/pilldrops), eine
Engine zum Selbst-Hosten, die nicht vertrauenswürdigen Code in isolierten microVMs
ausführt. Erstelle eine Sandbox, führe darin Befehle und Code aus, verschiebe Dateien,
starte einen Server und hol dir seine Preview-URL, pausiere die Sandbox und setze sie fort.

```bash
pip install pilldrops
```

## Anmelden

```bash
export PILLDROPS_API_KEY=sf_live_...                     # from pilldrops.com/dashboard
```

Du hostest selbst? Dann richte das SDK zusätzlich auf deinen eigenen Server aus:

```bash
export PILLDROPS_API_URL=http://localhost:8080          # your PillDrops server
export PILLDROPS_API_KEY=$(cat /var/lib/sandboxd/bootstrap.key)
```

Einstellungen werden zuerst aus expliziten Argumenten gelesen, dann aus `PILLDROPS_API_URL` /
`PILLDROPS_API_KEY` (`E2B_*`, `SANDFORGE_*` und `SANDBOX_*` dienen als
Fallback, sodass für das E2B-SDK geschriebener Code unverändert läuft), dann aus
`~/.sandforge/config.json`. Ist keine URL gesetzt, wird `https://pilldrops.com` verwendet.

## Verwenden

```python
from pilldrops import Sandbox

with Sandbox.create(template="python-3.11") as sb:          # destroyed on exit
    print(sb.run("python3 -c 'print(6*7)'").stdout)          # 42
    sb.files.write("app/main.py", "print('hello')")           # relative to the sandbox home
    print(sb.run("python3 app/main.py").stdout)              # hello
    sb.upload("./project", "/project")                       # a whole directory
    sb.pause()
    sb.resume()                                              # same memory, same processes

# A server, reachable at a preview URL
app = Sandbox.create(template="python-3.11", start="python3 -m http.server 8080", ports=[8080])
print(app.url)
app.kill()
```

| | |
|---|---|
| `Sandbox.create(template, *, image, start, ports, env, vcpu, mem_mb, storage_mb, timeout, public)` | eine neue Sandbox; `public=True` öffnet ihre Previews ohne Token |
| `Sandbox.connect(id)` · `Sandbox.list()` | eine bestehende · alle |
| `sb.run(cmd, cwd, timeout, env)` · `sb.run_code(code, lang)` | `ExecResult` mit `stdout`, `stderr`, `exit_code`, `.ok`, `.check()` |
| `sb.run_stream(cmd, cwd, timeout, env, on_stdout=, on_stderr=)` | dasselbe Ergebnis; die Ausgabe geht laufend an die Callbacks, sobald sie erscheint |
| `sb.files.write/read/list` · `sb.upload` · `sb.download` | Dateien und Verzeichnisse |
| `sb.url` · `sb.host(port)` | Preview-URLs |
| `sb.pause()` · `sb.resume()` · `sb.set_timeout(s)` · `sb.kill()` | Lebenszyklus |
| `sb.logs()` · `sb.metrics()` | Observability |
| `build_image(context_dir, tag)` | baut ein eigenes Image aus einem Dockerfile; starte es mit `Sandbox.create(image=…)` |

## Agenten

Sandboxes aus einem Agent-Template (`claude`, `codex`, ...) führen einen Coding-Agent aus,
mit dem du in Chats sprichst. Das reicht, um deine eigene Chat- oder
Codegenerierungs-App zu bauen.

```python
from pilldrops import Sandbox

sb = Sandbox.create(template="claude", secret_refs=["ANTHROPIC_API_KEY"], agent_mode="autonomous")

turn = sb.agent.run("write a fizzbuzz in fizz.py and run it", thread="new",
                    on_text=lambda text: print(text, end="", flush=True))   # live output
print(turn["state"], turn["response"], turn.get("cost_usd"))

sb.agent.run("now make it go to 30", thread=turn["chat"])   # same chat, same memory
print(sb.agent.chats())                                     # title, turns, state, cost
```

`secret_refs` nennt Secrets aus dem Vault, die in die Umgebung der Sandbox gelegt werden.
Speichere zuerst den Key deines Modells im Vault.

| | |
|---|---|
| `sb.agent.run(message, thread=, mode=, priority=, wake=, repo=, ref=, on_text=)` | stellt eine Aufgabe in die Queue, streamt ihre Ausgabe und gibt den fertigen Turn zurück |
| `sb.agent.ask(message, ...)` | stellt eine Aufgabe in die Queue und kehrt sofort mit `{"turn_id", "seq"}` zurück |
| `sb.agent.events(since_seq=0)` | Iterator über Live-Events (`turn.output`, `turn.finished`, `tool.started`, `approval.requested`, ...); mit break oder `.close()` beenden |
| `sb.agent.turn(id)` · `sb.agent.turns()` · `sb.agent.interrupt(id, grace_seconds=)` | ein Turn mit `response` und `cost_usd` · alle, neueste zuerst · einen laufenden stoppen |
| `sb.agent.chats()` · `sb.agent.update_chat(id, title=, archived=)` | Chats, gelesen ohne eine pausierte Sandbox aufzuwecken · umbenennen oder archivieren |
| `sb.agent.pull_request(chat_id, title=, body=, draft=)` | für einen mit `repo` gestarteten Chat: committen, seinen Branch pushen, einen GitHub-Pull-Request öffnen; `{"url", "number", "branch", "base"}` |
| `sb.agent.approvals()` · `sb.agent.decide(id, "allow" \| "deny", remember=)` | Tool-Aufrufe, die im Modus `guided` auf Freigabe warten |
| `sb.agent.status()` | `{"agent", "session"}`: der Agent, dann Session-Status, aktueller Turn und Länge der Queue |
| `sb.agent.create_token(scopes, label=, ttl_seconds=)` | ein Token nur für diese Sandbox (`agent:read`, `agent:write`, `agent:approve`, ...); `token.secret` wird nur einmal zurückgegeben |

`thread` ist `latest` (Standard), `new` oder eine Chat-ID, um diesen Chat fortzusetzen.
`Agent(sandbox_id)` erreicht den Agent einer bestehenden Sandbox ohne `Sandbox.connect`.

Ein Chat kann an einem Repo arbeiten. Er bekommt einen eigenen Clone auf einem eigenen
`claude/...`-Branch, und seine Änderungen können ein Pull Request werden. Setze `GIT_TOKEN`
in der Sandbox, zum Beispiel mit `secret_refs=["GIT_TOKEN"]`:

```python
turn = sb.agent.run("fix the failing test", thread="new", repo="https://github.com/you/app")
pr = sb.agent.pull_request(turn["chat"], draft=True)
print(pr["url"])
```

Gib einem Skript, einem CI-Job oder einer Person aus deinem Team ein Token statt deines
Org-Keys. Ein Token funktioniert nur auf dem eigenen Origin der Sandbox:

```python
from pilldrops import Agent

token = sb.agent.create_token(["agent:read", "agent:write"], ttl_seconds=3600)["token"]
agent = Agent(sb.id, api_url=f"https://agent-{sb.id}.pilldrops.app", api_key=token["secret"])
agent.run("run the tests")
```

## Webhooks

Erhalte einen signierten POST, wenn eine Sandbox in deiner Org ihren Status ändert. Diese
Methoden brauchen den API-Key der Org.

```python
from pilldrops import Webhooks, verify_webhook_signature

hooks = Webhooks()
created = hooks.create("https://example.com/hook", ["sandbox.ended"])
secret = created["secret"]                                   # store it now: returned only here

# in your endpoint, with the raw request body
ok = verify_webhook_signature(secret, headers["x-pilldrops-timestamp"],
                              headers["x-pilldrops-signature"], raw_body)
```

| | |
|---|---|
| `hooks.list()` · `hooks.create(url, events)` · `hooks.delete(id)` | Endpoints verwalten |
| `hooks.test(id)` | eine signierte Testanfrage senden: `{"ok", "status", "error"}` |
| `hooks.set_enabled(id, enabled)` | Zustellungen pausieren oder fortsetzen |
| `hooks.deliveries()` | letzte Zustellungen, neueste zuerst |
| `verify_webhook_signature(secret, timestamp, signature, body, tolerance=300)` | `True`, wenn die Signatur passt und der Timestamp aktuell ist |

Events: `sandbox.created`, `sandbox.ended`, `sandbox.paused`, `sandbox.resumed`,
`sandbox.checkpointed`, `sandbox.forked`, `sandbox.restarted`, `sandbox.crashed`,
`sandbox.out_of_memory`, `sandbox.unreachable`. Der Body ist
`{"id", "type", "at", "sandbox": {"id", "template"}, "data"}`. Wiederholungen verwenden dieselbe
`id` (auch in `x-pilldrops-delivery`), also dedupliziere anhand dieses Werts.

## Functions

Code, der auf Anfrage startet und im Leerlauf auf null skaliert. Diese Methoden brauchen
den API-Key der Org.

```python
from pilldrops import Functions

fns = Functions()
fn = fns.create("hello", "python app.py", port=8000,
                files=[{"path": "app.py", "content": open("app.py").read()}])
r = fns.invoke("hello", "/greet", json={"name": "Ada"})   # a requests.Response, any status
print(r.status_code, r.headers["content-type"], r.text)    # r.content for bytes

fns.update("hello", public=True)                          # only the fields given change
pub = fns.get("hello")["public_id"]
fns.invoke_public(pub, method="GET")                      # no API key sent
```

| | |
|---|---|
| `fns.list()` · `fns.get(name)` · `fns.delete(name)` | lesen und entfernen |
| `fns.create(name, start, template=, port=, vcpu=, memory_mb=, max_replicas=, replica_concurrency=, idle_timeout=, public=, env=, files=)` | deployen; `idle_timeout=0` hält eine Replica warm |
| `fns.update(name, **same fields)` | ändert nur, was übergeben wird; `public=False` schaltet den Aufruf ohne Key ab, `env={}` leert die Umgebung |
| `fns.invoke(name, path="", method="POST", **requests_kwargs)` | aufrufen; gibt die rohe Antwort des Handlers zurück und wirft nie wegen ihres Status |
| `fns.public_url(public_id)` · `fns.invoke_public(public_id, path="", method="POST", ...)` | Aufruf einer öffentlichen Function ohne Key |
| `fns.rename(name, new_name)` | die alte Aufruf-URL leitet bis `old_name_forwards_until` (7 Tage) weiter |
| `fns.deployments(name)` · `fns.rollback(name, deployment_id)` | neueste zuerst, die erste läuft; rollback wirft `APIError` mit Status 409, wenn dieser Code nicht aufbewahrt wurde |

`import sandforge` und `import yoursandbox` funktionieren weiterhin: Sie sind in diesem
Paket als Aliase der früheren Namen enthalten.

## Tests

```bash
python3 -m pytest tests            # unit tests; the integration test skips without a server
```

## Lizenz

[MIT](LICENSE).
