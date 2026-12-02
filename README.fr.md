[English](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.md) · [Español](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.es.md) · [Português](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.pt-BR.md) · [Deutsch](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.de.md) · **Français** · [日本語](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.ja.md)

# SDK Python PillDrops

Le client Python pour [PillDrops](https://github.com/pilldrops-oss/pilldrops), un
moteur auto-hébergé qui exécute du code non fiable dans des microVM isolées. Créez une
sandbox, exécutez-y des commandes et du code, déplacez des fichiers, lancez un serveur et
obtenez son URL d’aperçu, mettez-la en pause puis reprenez-la.

```bash
pip install pilldrops
```

## Connexion

```bash
export PILLDROPS_API_KEY=sf_live_...                     # from pilldrops.com/dashboard
```

Vous auto-hébergez ? Pointez aussi le SDK vers votre propre serveur :

```bash
export PILLDROPS_API_URL=http://localhost:8080          # your PillDrops server
export PILLDROPS_API_KEY=$(cat /var/lib/sandboxd/bootstrap.key)
```

Les paramètres sont lus d’abord dans les arguments explicites, puis dans `PILLDROPS_API_URL` /
`PILLDROPS_API_KEY` (`E2B_*`, `SANDFORGE_*` et `SANDBOX_*` servent de
repli, si bien que le code écrit pour le SDK E2B fonctionne sans modification), puis dans
`~/.sandforge/config.json`. Sans URL définie, il utilise `https://pilldrops.com`.

## Utilisation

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
| `Sandbox.create(template, *, image, start, ports, env, vcpu, mem_mb, storage_mb, timeout, public)` | une nouvelle sandbox ; `public=True` ouvre ses aperçus sans token |
| `Sandbox.connect(id)` · `Sandbox.list()` | une sandbox existante · toutes |
| `sb.run(cmd, cwd, timeout, env)` · `sb.run_code(code, lang)` | `ExecResult` avec `stdout`, `stderr`, `exit_code`, `.ok`, `.check()` |
| `sb.run_stream(cmd, cwd, timeout, env, on_stdout=, on_stderr=)` | le même résultat, la sortie étant transmise aux callbacks au fur et à mesure de son affichage |
| `sb.files.write/read/list` · `sb.upload` · `sb.download` | fichiers et répertoires |
| `sb.url` · `sb.host(port)` | URL d’aperçu |
| `sb.pause()` · `sb.resume()` · `sb.set_timeout(s)` · `sb.kill()` | cycle de vie |
| `sb.logs()` · `sb.metrics()` | observabilité |
| `build_image(context_dir, tag)` | construit une image personnalisée à partir d’un Dockerfile ; lancez-la avec `Sandbox.create(image=…)` |

## Agents

Les sandboxes créées à partir d’un template d’agent (`claude`, `codex`, ...) exécutent un
agent de code avec lequel vous dialoguez dans des chats. Cela suffit pour créer votre propre
app de chat ou de génération de code.

```python
from pilldrops import Sandbox

sb = Sandbox.create(template="claude", secret_refs=["ANTHROPIC_API_KEY"], agent_mode="autonomous")

turn = sb.agent.run("write a fizzbuzz in fizz.py and run it", thread="new",
                    on_text=lambda text: print(text, end="", flush=True))   # live output
print(turn["state"], turn["response"], turn.get("cost_usd"))

sb.agent.run("now make it go to 30", thread=turn["chat"])   # same chat, same memory
print(sb.agent.chats())                                     # title, turns, state, cost
```

`secret_refs` désigne des secrets du vault placés dans l’environnement de la sandbox.
Enregistrez d’abord la clé de votre modèle dans le vault.

| | |
|---|---|
| `sb.agent.run(message, thread=, mode=, priority=, wake=, repo=, ref=, on_text=)` | met une tâche en file d’attente, diffuse sa sortie et renvoie le tour terminé |
| `sb.agent.ask(message, ...)` | met une tâche en file d’attente et rend la main aussitôt avec `{"turn_id", "seq"}` |
| `sb.agent.events(since_seq=0)` | itérateur d’événements en direct (`turn.output`, `turn.finished`, `tool.started`, `approval.requested`, ...) ; break ou `.close()` pour l’arrêter |
| `sb.agent.turn(id)` · `sb.agent.turns()` · `sb.agent.interrupt(id, grace_seconds=)` | un tour avec sa `response` et son `cost_usd` · tous, du plus récent au plus ancien · arrête un tour en cours |
| `sb.agent.chats()` · `sb.agent.update_chat(id, title=, archived=)` | les chats, lus sans réveiller une sandbox en pause · renommer ou archiver |
| `sb.agent.pull_request(chat_id, title=, body=, draft=)` | pour un chat lancé avec `repo` : commit, push de sa branche, ouverture d’une pull request GitHub ; `{"url", "number", "branch", "base"}` |
| `sb.agent.approvals()` · `sb.agent.decide(id, "allow" \| "deny", remember=)` | appels d’outils en attente de validation en mode `guided` |
| `sb.agent.status()` | `{"agent", "session"}` : l’agent, puis l’état de la session, le tour en cours et la longueur de la file |
| `sb.agent.create_token(scopes, label=, ttl_seconds=)` | un token pour cette sandbox uniquement (`agent:read`, `agent:write`, `agent:approve`, ...) ; `token.secret` n’est renvoyé qu’une fois |

`thread` vaut `latest` (par défaut), `new` ou l’id d’un chat pour poursuivre ce chat.
`Agent(sandbox_id)` atteint l’agent d’une sandbox existante sans `Sandbox.connect`.

Un chat peut travailler sur un repo. Il obtient son propre clone sur sa propre branche
`claude/...`, et ses modifications peuvent devenir une pull request. Définissez `GIT_TOKEN`
dans la sandbox, par exemple avec `secret_refs=["GIT_TOKEN"]` :

```python
turn = sb.agent.run("fix the failing test", thread="new", repo="https://github.com/you/app")
pr = sb.agent.pull_request(turn["chat"], draft=True)
print(pr["url"])
```

Donnez à un script, à un job de CI ou à un collègue un token plutôt que la clé de votre
organisation. Un token ne fonctionne que sur l’origine propre de la sandbox :

```python
from pilldrops import Agent

token = sb.agent.create_token(["agent:read", "agent:write"], ttl_seconds=3600)["token"]
agent = Agent(sb.id, api_url=f"https://agent-{sb.id}.pilldrops.app", api_key=token["secret"])
agent.run("run the tests")
```

## Webhooks

Recevez un POST signé quand une sandbox de votre organisation change d’état. Ces méthodes
utilisent la clé d’API de l’organisation.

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
| `hooks.list()` · `hooks.create(url, events)` · `hooks.delete(id)` | gérer les endpoints |
| `hooks.test(id)` | envoyer une sonde signée : `{"ok", "status", "error"}` |
| `hooks.set_enabled(id, enabled)` | suspendre ou reprendre les livraisons |
| `hooks.deliveries()` | livraisons récentes, de la plus récente à la plus ancienne |
| `verify_webhook_signature(secret, timestamp, signature, body, tolerance=300)` | `True` si la signature correspond et que l’horodatage est récent |

Événements : `sandbox.created`, `sandbox.ended`, `sandbox.paused`, `sandbox.resumed`,
`sandbox.checkpointed`, `sandbox.forked`, `sandbox.restarted`, `sandbox.crashed`,
`sandbox.out_of_memory`, `sandbox.unreachable`. Le corps est
`{"id", "type", "at", "sandbox": {"id", "template"}, "data"}`. Les nouvelles tentatives réutilisent
l’`id` (aussi présent dans `x-pilldrops-delivery`) : dédoublonnez sur cette valeur.

## Fonctions

Du code qui démarre à la demande et descend à zéro quand il est inactif. Ces méthodes
utilisent la clé d’API de l’organisation.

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
| `fns.list()` · `fns.get(name)` · `fns.delete(name)` | lire et supprimer |
| `fns.create(name, start, template=, port=, vcpu=, memory_mb=, max_replicas=, replica_concurrency=, idle_timeout=, public=, env=, files=)` | déployer ; `idle_timeout=0` garde une réplique chaude |
| `fns.update(name, **same fields)` | ne modifie que ce qui est passé ; `public=False` désactive l’appel sans clé, `env={}` vide l’environnement |
| `fns.invoke(name, path="", method="POST", **requests_kwargs)` | l’appeler ; renvoie la réponse brute du handler et ne lève jamais d’exception à cause de son statut |
| `fns.public_url(public_id)` · `fns.invoke_public(public_id, path="", method="POST", ...)` | appel sans clé d’une fonction publique |
| `fns.rename(name, new_name)` | l’ancienne URL d’appel redirige jusqu’à `old_name_forwards_until` (7 jours) |
| `fns.deployments(name)` · `fns.rollback(name, deployment_id)` | du plus récent au plus ancien, le premier est celui qui tourne ; rollback lève `APIError` avec le statut 409 quand ce code n’a pas été conservé |

`import sandforge` et `import yoursandbox` fonctionnent toujours : ils sont fournis dans ce
paquet comme alias de ses anciens noms.

## Tests

```bash
python3 -m pytest tests            # unit tests; the integration test skips without a server
```

## Licence

[MIT](LICENSE).
