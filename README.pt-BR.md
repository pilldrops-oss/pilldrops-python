[English](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.md) · [Español](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.es.md) · **Português** · [Deutsch](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.de.md) · [Français](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.fr.md) · [日本語](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.ja.md)

# SDK Python do PillDrops

O cliente Python para o [PillDrops](https://github.com/pilldrops-oss/pilldrops), um
engine self-hosted que roda código não confiável em microVMs isoladas. Crie um
sandbox, rode comandos e código nele, mova arquivos, inicie um servidor e obtenha a
URL de preview dele, pause e retome.

```bash
pip install pilldrops
```

## Entrar

```bash
export PILLDROPS_API_KEY=sf_live_...                     # from pilldrops.com/dashboard
```

Vai hospedar por conta própria? Aponte também para o seu próprio servidor:

```bash
export PILLDROPS_API_URL=http://localhost:8080          # your PillDrops server
export PILLDROPS_API_KEY=$(cat /var/lib/sandboxd/bootstrap.key)
```

As configurações vêm dos argumentos explícitos, depois de `PILLDROPS_API_URL` /
`PILLDROPS_API_KEY` (`E2B_*`, `SANDFORGE_*` e `SANDBOX_*` são lidas como
alternativa, então o código escrito para o SDK do E2B roda sem mudanças) e depois de
`~/.sandforge/config.json`. Sem URL definida, ele usa `https://pilldrops.com`.

## Como usar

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
| `Sandbox.create(template, *, image, start, ports, env, vcpu, mem_mb, storage_mb, timeout, public)` | um sandbox novo; `public=True` abre os previews dele sem token |
| `Sandbox.connect(id)` · `Sandbox.list()` | um existente · todos |
| `sb.run(cmd, cwd, timeout, env)` · `sb.run_code(code, lang)` | `ExecResult` com `stdout`, `stderr`, `exit_code`, `.ok`, `.check()` |
| `sb.run_stream(cmd, cwd, timeout, env, on_stdout=, on_stderr=)` | o mesmo resultado, com a saída passada aos callbacks à medida que é impressa |
| `sb.files.write/read/list` · `sb.upload` · `sb.download` | arquivos e diretórios |
| `sb.url` · `sb.host(port)` | URLs de preview |
| `sb.pause()` · `sb.resume()` · `sb.set_timeout(s)` · `sb.kill()` | ciclo de vida |
| `sb.logs()` · `sb.metrics()` | observabilidade |
| `build_image(context_dir, tag)` | cria uma imagem personalizada a partir de um Dockerfile; inicie-a com `Sandbox.create(image=…)` |

## Agentes

Sandboxes criados a partir de um template de agente (`claude`, `codex`, ...) rodam um
agente de código com quem você conversa em chats. Isso basta para criar o seu próprio app
de chat ou de geração de código.

```python
from pilldrops import Sandbox

sb = Sandbox.create(template="claude", secret_refs=["ANTHROPIC_API_KEY"], agent_mode="autonomous")

turn = sb.agent.run("write a fizzbuzz in fizz.py and run it", thread="new",
                    on_text=lambda text: print(text, end="", flush=True))   # live output
print(turn["state"], turn["response"], turn.get("cost_usd"))

sb.agent.run("now make it go to 30", thread=turn["chat"])   # same chat, same memory
print(sb.agent.chats())                                     # title, turns, state, cost
```

`secret_refs` indica os segredos do vault colocados no ambiente do sandbox. Salve
antes a chave do seu modelo no vault.

| | |
|---|---|
| `sb.agent.run(message, thread=, mode=, priority=, wake=, repo=, ref=, on_text=)` | coloca uma tarefa na fila, transmite a saída e retorna o turno concluído |
| `sb.agent.ask(message, ...)` | coloca uma tarefa na fila e retorna na hora com `{"turn_id", "seq"}` |
| `sb.agent.events(since_seq=0)` | iterador de eventos ao vivo (`turn.output`, `turn.finished`, `tool.started`, `approval.requested`, ...); use break ou `.close()` para encerrar |
| `sb.agent.turn(id)` · `sb.agent.turns()` · `sb.agent.interrupt(id, grace_seconds=)` | um turno com `response` e `cost_usd` · todos, do mais recente ao mais antigo · interrompe um em andamento |
| `sb.agent.chats()` · `sb.agent.update_chat(id, title=, archived=)` | os chats, lidos sem acordar um sandbox pausado · renomeia ou arquiva |
| `sb.agent.pull_request(chat_id, title=, body=, draft=)` | para um chat iniciado com `repo`: faz commit, envia a branch e abre um pull request no GitHub; `{"url", "number", "branch", "base"}` |
| `sb.agent.approvals()` · `sb.agent.decide(id, "allow" \| "deny", remember=)` | chamadas de ferramentas aguardando revisão no modo `guided` |
| `sb.agent.status()` | `{"agent", "session"}`: o agente e depois o estado da sessão, o turno atual e o tamanho da fila |
| `sb.agent.create_token(scopes, label=, ttl_seconds=)` | um token só para este sandbox (`agent:read`, `agent:write`, `agent:approve`, ...); `token.secret` é retornado uma única vez |

`thread` é `latest` (o padrão), `new` ou o id de um chat para continuar esse chat.
`Agent(sandbox_id)` acessa o agente de um sandbox existente sem `Sandbox.connect`.

Um chat pode trabalhar em um repo. Ele recebe o próprio clone em uma branch `claude/...`
só dele, e as mudanças podem virar um pull request. Defina `GIT_TOKEN` no sandbox, por
exemplo com `secret_refs=["GIT_TOKEN"]`:

```python
turn = sb.agent.run("fix the failing test", thread="new", repo="https://github.com/you/app")
pr = sb.agent.pull_request(turn["chat"], draft=True)
print(pr["url"])
```

Dê a um script, a um job de CI ou a alguém do time um token em vez da chave da sua
organização. Um token só funciona na origem do próprio sandbox:

```python
from pilldrops import Agent

token = sb.agent.create_token(["agent:read", "agent:write"], ttl_seconds=3600)["token"]
agent = Agent(sb.id, api_url=f"https://agent-{sb.id}.pilldrops.app", api_key=token["secret"])
agent.run("run the tests")
```

## Webhooks

Receba um POST assinado quando um sandbox da sua organização muda de estado. Estes
métodos usam a API key da organização.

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
| `hooks.list()` · `hooks.create(url, events)` · `hooks.delete(id)` | gerencia os endpoints |
| `hooks.test(id)` | envia um teste assinado: `{"ok", "status", "error"}` |
| `hooks.set_enabled(id, enabled)` | pausa ou retoma as entregas |
| `hooks.deliveries()` | entregas recentes, da mais recente à mais antiga |
| `verify_webhook_signature(secret, timestamp, signature, body, tolerance=300)` | `True` quando a assinatura confere e o timestamp é recente |

Eventos: `sandbox.created`, `sandbox.ended`, `sandbox.paused`, `sandbox.resumed`,
`sandbox.checkpointed`, `sandbox.forked`, `sandbox.restarted`, `sandbox.crashed`,
`sandbox.out_of_memory`, `sandbox.unreachable`. O corpo é
`{"id", "type", "at", "sandbox": {"id", "template"}, "data"}`. As novas tentativas reutilizam
o `id` (também em `x-pilldrops-delivery`), então use-o para descartar duplicatas.

## Functions

Código que inicia sob demanda e escala para zero quando ocioso. Estes métodos usam a
API key da organização.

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
| `fns.list()` · `fns.get(name)` · `fns.delete(name)` | consulta e remove |
| `fns.create(name, start, template=, port=, vcpu=, memory_mb=, max_replicas=, replica_concurrency=, idle_timeout=, public=, env=, files=)` | faz o deploy; `idle_timeout=0` mantém uma réplica sempre ativa |
| `fns.update(name, **same fields)` | muda só o que for passado; `public=False` desativa a invocação sem chave, `env={}` limpa o ambiente |
| `fns.invoke(name, path="", method="POST", **requests_kwargs)` | chama a function; retorna a resposta bruta do handler e nunca lança exceção pelo status |
| `fns.public_url(public_id)` · `fns.invoke_public(public_id, path="", method="POST", ...)` | invocação sem chave de uma function pública |
| `fns.rename(name, new_name)` | a URL de invocação antiga redireciona até `old_name_forwards_until` (7 dias) |
| `fns.deployments(name)` · `fns.rollback(name, deployment_id)` | do mais recente ao mais antigo, o primeiro é o que roda; o rollback lança `APIError` com status 409 quando aquele código não foi mantido |

`import sandforge` e `import yoursandbox` continuam funcionando: vêm neste
pacote como aliases dos nomes anteriores.

## Testes

```bash
python3 -m pytest tests            # unit tests; the integration test skips without a server
```

## Licença

[MIT](LICENSE).
