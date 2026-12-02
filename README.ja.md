[English](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.md) · [Español](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.es.md) · [Português](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.pt-BR.md) · [Deutsch](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.de.md) · [Français](https://github.com/pilldrops-oss/pilldrops-python/blob/main/README.fr.md) · **日本語**

# PillDrops Python SDK

[PillDrops](https://github.com/pilldrops-oss/pilldrops) の Python クライアントです。PillDrops は、
信頼できないコードを隔離された microVM で実行する、セルフホスト型のエンジンです。サンドボックスを作成し、
その中でコマンドやコードを実行し、ファイルを移動し、サーバーを起動してプレビューURLを取得し、
一時停止と再開ができます。

```bash
pip install pilldrops
```

## ログイン

```bash
export PILLDROPS_API_KEY=sf_live_...                     # from pilldrops.com/dashboard
```

セルフホストしていますか？ その場合は自分のサーバーも指定してください。

```bash
export PILLDROPS_API_URL=http://localhost:8080          # your PillDrops server
export PILLDROPS_API_KEY=$(cat /var/lib/sandboxd/bootstrap.key)
```

設定は、明示的な引数、`PILLDROPS_API_URL` / `PILLDROPS_API_KEY`
（`E2B_*`、`SANDFORGE_*`、`SANDBOX_*` もフォールバックとして読み込まれるため、E2B SDK 向けに
書いたコードはそのまま動きます）、`~/.sandforge/config.json` の順に解決されます。
URL が設定されていない場合は `https://pilldrops.com` を使います。

## 使い方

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
| `Sandbox.create(template, *, image, start, ports, env, vcpu, mem_mb, storage_mb, timeout, public)` | 新しいサンドボックス。`public=True` にするとトークンなしでプレビューを開けます |
| `Sandbox.connect(id)` · `Sandbox.list()` | 既存のサンドボックス · すべてのサンドボックス |
| `sb.run(cmd, cwd, timeout, env)` · `sb.run_code(code, lang)` | `stdout`、`stderr`、`exit_code`、`.ok`、`.check()` を持つ `ExecResult` |
| `sb.run_stream(cmd, cwd, timeout, env, on_stdout=, on_stderr=)` | 同じ結果。出力は表示されると同時にコールバックに渡されます |
| `sb.files.write/read/list` · `sb.upload` · `sb.download` | ファイルとディレクトリ |
| `sb.url` · `sb.host(port)` | プレビューURL |
| `sb.pause()` · `sb.resume()` · `sb.set_timeout(s)` · `sb.kill()` | ライフサイクル |
| `sb.logs()` · `sb.metrics()` | オブザーバビリティ |
| `build_image(context_dir, tag)` | Dockerfile からカスタムイメージをビルドします。`Sandbox.create(image=…)` で起動します |

## エージェント

エージェントテンプレート（`claude`、`codex`、...）から作ったサンドボックスでは、チャットで
対話するコーディングエージェントが動きます。これだけで、独自のチャットアプリやコード生成アプリを作れます。

```python
from pilldrops import Sandbox

sb = Sandbox.create(template="claude", secret_refs=["ANTHROPIC_API_KEY"], agent_mode="autonomous")

turn = sb.agent.run("write a fizzbuzz in fizz.py and run it", thread="new",
                    on_text=lambda text: print(text, end="", flush=True))   # live output
print(turn["state"], turn["response"], turn.get("cost_usd"))

sb.agent.run("now make it go to 30", thread=turn["chat"])   # same chat, same memory
print(sb.agent.chats())                                     # title, turns, state, cost
```

`secret_refs` には、サンドボックスの環境に渡す vault のシークレット名を指定します。
先にモデルのキーを vault に保存してください。

| | |
|---|---|
| `sb.agent.run(message, thread=, mode=, priority=, wake=, repo=, ref=, on_text=)` | タスクをキューに入れ、出力をストリーミングし、完了したターンを返します |
| `sb.agent.ask(message, ...)` | タスクをキューに入れ、すぐに `{"turn_id", "seq"}` を返します |
| `sb.agent.events(since_seq=0)` | ライブイベント（`turn.output`、`turn.finished`、`tool.started`、`approval.requested`、...）のイテレーター。break するか `.close()` で終了します |
| `sb.agent.turn(id)` · `sb.agent.turns()` · `sb.agent.interrupt(id, grace_seconds=)` | `response` と `cost_usd` を含む 1 ターン · 新しい順の全ターン · 実行中のターンを停止 |
| `sb.agent.chats()` · `sb.agent.update_chat(id, title=, archived=)` | 一時停止中のサンドボックスを起こさずに読めるチャット一覧 · 名前の変更やアーカイブ |
| `sb.agent.pull_request(chat_id, title=, body=, draft=)` | `repo` を指定して始めたチャットで、コミットしてブランチを push し、GitHub のプルリクエストを作成します。`{"url", "number", "branch", "base"}` |
| `sb.agent.approvals()` · `sb.agent.decide(id, "allow" \| "deny", remember=)` | `guided` モードで承認待ちのツール呼び出し |
| `sb.agent.status()` | `{"agent", "session"}`：エージェント、続いてセッションの状態、現在のターン、キューの長さ |
| `sb.agent.create_token(scopes, label=, ttl_seconds=)` | このサンドボックス専用のトークン（`agent:read`、`agent:write`、`agent:approve`、...）。`token.secret` は一度だけ返されます |

`thread` は `latest`（デフォルト）、`new`、または続けたいチャットの ID です。
`Agent(sandbox_id)` を使うと、`Sandbox.connect` なしで既存サンドボックスのエージェントに接続できます。

チャットはリポジトリを対象に作業できます。チャットごとに専用のクローンと専用の `claude/...` ブランチが用意され、
変更はプルリクエストにできます。サンドボックスに `GIT_TOKEN` を設定してください。
たとえば `secret_refs=["GIT_TOKEN"]` を使います。

```python
turn = sb.agent.run("fix the failing test", thread="new", repo="https://github.com/you/app")
pr = sb.agent.pull_request(turn["chat"], draft=True)
print(pr["url"])
```

スクリプトや CI ジョブ、チームメンバーには、組織のキーではなくトークンを渡しましょう。
トークンはそのサンドボックス自身のオリジンでのみ使えます。

```python
from pilldrops import Agent

token = sb.agent.create_token(["agent:read", "agent:write"], ttl_seconds=3600)["token"]
agent = Agent(sb.id, api_url=f"https://agent-{sb.id}.pilldrops.app", api_key=token["secret"])
agent.run("run the tests")
```

## Webhook

組織内のサンドボックスの状態が変わると、署名付きの POST を受け取れます。これらのメソッドには
組織の API キーを使います。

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
| `hooks.list()` · `hooks.create(url, events)` · `hooks.delete(id)` | エンドポイントの管理 |
| `hooks.test(id)` | 署名付きのテストを 1 回送信：`{"ok", "status", "error"}` |
| `hooks.set_enabled(id, enabled)` | 配信の一時停止と再開 |
| `hooks.deliveries()` | 最近の配信（新しい順） |
| `verify_webhook_signature(secret, timestamp, signature, body, tolerance=300)` | 署名が一致し、タイムスタンプが新しければ `True` |

イベント：`sandbox.created`、`sandbox.ended`、`sandbox.paused`、`sandbox.resumed`、
`sandbox.checkpointed`、`sandbox.forked`、`sandbox.restarted`、`sandbox.crashed`、
`sandbox.out_of_memory`、`sandbox.unreachable`。本文は
`{"id", "type", "at", "sandbox": {"id", "template"}, "data"}` です。リトライでは同じ
`id`（`x-pilldrops-delivery` にも含まれます）が使われるので、これで重複を除外してください。

## 関数

リクエストに応じて起動し、アイドル時にはゼロまでスケールするコードです。これらのメソッドには
組織の API キーを使います。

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
| `fns.list()` · `fns.get(name)` · `fns.delete(name)` | 取得と削除 |
| `fns.create(name, start, template=, port=, vcpu=, memory_mb=, max_replicas=, replica_concurrency=, idle_timeout=, public=, env=, files=)` | デプロイ。`idle_timeout=0` でレプリカを 1 つ常に起動しておけます |
| `fns.update(name, **same fields)` | 渡した項目だけを変更します。`public=False` でキーなしの呼び出しを無効にし、`env={}` で環境変数を空にします |
| `fns.invoke(name, path="", method="POST", **requests_kwargs)` | 呼び出します。ハンドラーのレスポンスをそのまま返し、ステータスによって例外を投げることはありません |
| `fns.public_url(public_id)` · `fns.invoke_public(public_id, path="", method="POST", ...)` | 公開関数のキーなし呼び出し |
| `fns.rename(name, new_name)` | 古い呼び出し URL は `old_name_forwards_until`（7 日間）まで転送されます |
| `fns.deployments(name)` · `fns.rollback(name, deployment_id)` | 新しい順で、先頭が実行中のものです。そのコードが保持されていない場合、rollback はステータス 409 の `APIError` を投げます |

`import sandforge` と `import yoursandbox` も引き続き使えます。以前の名前のエイリアスとして
このパッケージに含まれています。

## テスト

```bash
python3 -m pytest tests            # unit tests; the integration test skips without a server
```

## ライセンス

[MIT](LICENSE).
