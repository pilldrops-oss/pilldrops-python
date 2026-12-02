[English](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.md) · **Español** · [Português](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.pt-BR.md) · [Deutsch](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.de.md) · [Français](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.fr.md) · [日本語](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.ja.md)

# SDK de Python de PillDrops

El cliente de Python para [PillDrops](https://github.com/pilldrops-oss/pilldrops),
un motor autoalojado que ejecuta código no confiable en microVMs aisladas. Crea un
sandbox, ejecuta comandos y código en él, mueve archivos, inicia un servidor y
obtén su preview URL, ponlo en pausa y reanúdalo.

```bash
pip install pilldrops
```

## Iniciar sesión

```bash
export PILLDROPS_API_KEY=sf_live_...                     # from pilldrops.com/dashboard
```

¿Lo autoalojas? Apúntalo también a tu propio servidor:

```bash
export PILLDROPS_API_URL=http://localhost:8080          # your PillDrops server
export PILLDROPS_API_KEY=$(cat /var/lib/sandboxd/bootstrap.key)
```

La configuración se toma de los argumentos explícitos, luego de `PILLDROPS_API_URL` /
`PILLDROPS_API_KEY` (`E2B_*`, `SANDFORGE_*` y `SANDBOX_*` se leen como
alternativa, así que el código escrito para el SDK de E2B funciona sin cambios), y luego de
`~/.sandforge/config.json`. Si no hay una URL configurada, usa `https://pilldrops.com`.

## Úsalo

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
| `Sandbox.create(template, *, image, start, ports, env, vcpu, mem_mb, storage_mb, timeout, public)` | un sandbox nuevo; `public=True` abre sus previews sin token |
| `Sandbox.connect(id)` · `Sandbox.list()` | uno existente · todos |
| `sb.run(cmd, cwd, timeout, env)` · `sb.run_code(code, lang)` | `ExecResult` con `stdout`, `stderr`, `exit_code`, `.ok`, `.check()` |
| `sb.run_stream(cmd, cwd, timeout, env, on_stdout=, on_stderr=)` | el mismo resultado, con la salida pasada a los callbacks a medida que se imprime |
| `sb.files.write/read/list` · `sb.upload` · `sb.download` | archivos y directorios |
| `sb.url` · `sb.host(port)` | preview URLs |
| `sb.pause()` · `sb.resume()` · `sb.set_timeout(s)` · `sb.kill()` | ciclo de vida |
| `sb.logs()` · `sb.metrics()` | observabilidad |
| `build_image(context_dir, tag)` | construye una imagen personalizada a partir de un Dockerfile; lánzala con `Sandbox.create(image=…)` |

## Agentes

Los sandboxes creados con una plantilla de agente (`claude`, `codex`, ...) ejecutan un
agente de código con el que hablas en chats. Con esto basta para construir tu propia app
de chat o de generación de código.

```python
from pilldrops import Sandbox

sb = Sandbox.create(template="claude", secret_refs=["ANTHROPIC_API_KEY"], agent_mode="autonomous")

turn = sb.agent.run("write a fizzbuzz in fizz.py and run it", thread="new",
                    on_text=lambda text: print(text, end="", flush=True))   # live output
print(turn["state"], turn["response"], turn.get("cost_usd"))

sb.agent.run("now make it go to 30", thread=turn["chat"])   # same chat, same memory
print(sb.agent.chats())                                     # title, turns, state, cost
```

`secret_refs` indica los secretos del vault que se ponen en el entorno del sandbox.
Primero guarda la clave de tu modelo en el vault.

| | |
|---|---|
| `sb.agent.run(message, thread=, mode=, priority=, wake=, repo=, ref=, on_text=)` | encola una tarea, transmite su salida y devuelve el turno terminado |
| `sb.agent.ask(message, ...)` | encola una tarea y regresa de inmediato con `{"turn_id", "seq"}` |
| `sb.agent.events(since_seq=0)` | iterador de eventos en vivo (`turn.output`, `turn.finished`, `tool.started`, `approval.requested`, ...); usa break o `.close()` para terminarlo |
| `sb.agent.turn(id)` · `sb.agent.turns()` · `sb.agent.interrupt(id, grace_seconds=)` | un turno con su `response` y `cost_usd` · todos, del más reciente al más antiguo · detiene uno en curso |
| `sb.agent.chats()` · `sb.agent.update_chat(id, title=, archived=)` | los chats, leídos sin despertar un sandbox en pausa · renombra o archiva |
| `sb.agent.pull_request(chat_id, title=, body=, draft=)` | para un chat iniciado con `repo`: hace commit, sube su rama y abre un pull request en GitHub; `{"url", "number", "branch", "base"}` |
| `sb.agent.approvals()` · `sb.agent.decide(id, "allow" \| "deny", remember=)` | llamadas a herramientas que esperan revisión en el modo `guided` |
| `sb.agent.status()` | `{"agent", "session"}`: el agente y luego el estado de la sesión, el turno actual y la longitud de la cola |
| `sb.agent.create_token(scopes, label=, ttl_seconds=)` | un token solo para este sandbox (`agent:read`, `agent:write`, `agent:approve`, ...); `token.secret` se devuelve una sola vez |

`thread` es `latest` (el valor predeterminado), `new` o el id de un chat para continuar ese chat.
`Agent(sandbox_id)` accede al agente de un sandbox existente sin `Sandbox.connect`.

Un chat puede trabajar sobre un repo. Recibe su propio clon en su propia rama `claude/...`,
y sus cambios pueden convertirse en un pull request. Define `GIT_TOKEN` en el sandbox, por
ejemplo con `secret_refs=["GIT_TOKEN"]`:

```python
turn = sb.agent.run("fix the failing test", thread="new", repo="https://github.com/you/app")
pr = sb.agent.pull_request(turn["chat"], draft=True)
print(pr["url"])
```

Dale a un script, a un job de CI o a un compañero de equipo un token en lugar de la clave de
tu organización. Un token solo funciona en el origen propio del sandbox:

```python
from pilldrops import Agent

token = sb.agent.create_token(["agent:read", "agent:write"], ttl_seconds=3600)["token"]
agent = Agent(sb.id, api_url=f"https://agent-{sb.id}.pilldrops.app", api_key=token["secret"])
agent.run("run the tests")
```

## Webhooks

Recibe un POST firmado cuando un sandbox de tu organización cambia de estado. Estos
métodos usan la API key de la organización.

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
| `hooks.list()` · `hooks.create(url, events)` · `hooks.delete(id)` | gestiona los endpoints |
| `hooks.test(id)` | envía una prueba firmada: `{"ok", "status", "error"}` |
| `hooks.set_enabled(id, enabled)` | pausa o reanuda las entregas |
| `hooks.deliveries()` | entregas recientes, de la más reciente a la más antigua |
| `verify_webhook_signature(secret, timestamp, signature, body, tolerance=300)` | `True` cuando la firma coincide y el timestamp es reciente |

Eventos: `sandbox.created`, `sandbox.ended`, `sandbox.paused`, `sandbox.resumed`,
`sandbox.checkpointed`, `sandbox.forked`, `sandbox.restarted`, `sandbox.crashed`,
`sandbox.out_of_memory`, `sandbox.unreachable`. El cuerpo es
`{"id", "type", "at", "sandbox": {"id", "template"}, "data"}`. Los reintentos reutilizan
`id` (también en `x-pilldrops-delivery`), así que usa ese valor para descartar duplicados.

## Funciones

Código que arranca bajo demanda y escala a cero cuando está inactivo. Estos métodos usan
la API key de la organización.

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
| `fns.list()` · `fns.get(name)` · `fns.delete(name)` | consulta y elimina |
| `fns.create(name, start, template=, port=, vcpu=, memory_mb=, max_replicas=, replica_concurrency=, idle_timeout=, public=, env=, files=)` | despliega; `idle_timeout=0` mantiene una réplica siempre activa |
| `fns.update(name, **same fields)` | cambia solo lo que se pasa; `public=False` desactiva la invocación sin clave, `env={}` vacía el entorno |
| `fns.invoke(name, path="", method="POST", **requests_kwargs)` | la llama; devuelve la respuesta sin procesar del handler y nunca lanza una excepción por su código de estado |
| `fns.public_url(public_id)` · `fns.invoke_public(public_id, path="", method="POST", ...)` | invocación sin clave de una función pública |
| `fns.rename(name, new_name)` | la URL de invocación anterior redirige hasta `old_name_forwards_until` (7 días) |
| `fns.deployments(name)` · `fns.rollback(name, deployment_id)` | del más reciente al más antiguo; el primero es el que corre; el rollback lanza `APIError` con estado 409 cuando ese código no se conservó |

`import sandforge` e `import yoursandbox` siguen funcionando: vienen en este
paquete como alias de sus nombres anteriores.

## Pruebas

```bash
python3 -m pytest tests            # unit tests; the integration test skips without a server
```

## Licencia

[MIT](LICENSE).
