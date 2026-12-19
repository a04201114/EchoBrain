# EchoBrain

🌐 [English](../README.md) | [繁體中文](README.zh-TW.md) | **日本語**

**EchoBrain** は、Python と Nextcord 3.2.0 で構築された MIT ライセンスのセルフホスト型 Discord ボットです。ネイティブ Embed パネルを備えた音楽再生機能（DAVE エンドツーエンド暗号化音声 + FFmpeg Opus）を核とし、5 つのオプトイン型 Milestone 2 モジュール（マルチ AI チャンネル／スレッドワークスペース、Google Nano Banana 画像生成・編集、オーナー専用 SMTP/IMAP DM メールブリッジ、プライベート `#inbox` セカンドブレイン＋`/recall`、読み取り専用 Orca 開発ブリッジ）を搭載しています。SQLite（スキーマ v6）、Discord コマンド内の永続チャンネルバインド、プライベート対話型 UI v2 パネル、および英語・繁體中文・日本語の 3 言語に対応しています。

## 主な特徴

- **セキュア・バイ・デフォルト**：5 つの Milestone 2 モジュール（`ai`、`image`、`dotmail`、`knowledge`、`dev_bridge`）はすべて初期状態で無効（`false`）。Docker Compose は非 root（`10001:10001`）、読み取り専用ルート FS、`cap_drop: [ALL]`、`no-new-privileges`、インバウンドポート不要で動作します。
- **Discord 内での永続チャンネルバインド（SQLite v6）**：`/music`、`/ai`、`/inbox`、`/orca`（`bind | unbind | status`）でチャンネルバインドを直接管理。モジュール間の競合を自動防止し、プライベート設定パネルを提供します（`dotmail` はオーナー DM 専用の `/dotbind` のままです）。
- **プライベート対話型 UI v2**：`/lang`、各種バインド状態パネル、ページネーション対応 `/recall` カード（任意で `🧠` プライベート AI 質問に対応）をユーザー固有のプライベートパネルとして提供し、音楽・AI・メールカードの操作も刷新しています。
- **ネイティブ Discord 音楽パネル**：YouTube、Bilibili、サーバーごとに隔離されたローカル音声を Nextcord 3.2.0 の DAVE 音声経路で再生。
- **マルチ AI ワークスペース＆バインドチャンネル**：LiteLLM 経由で `OpenAI`、`Gemini`、`Claude`、`DeepSeek`、`Ollama` に対応。スレッド／オーナー DM の `/workspace` と共有 `/ai bind` チャンネルの両方をサポート。
- **Google Nano Banana 画像生成**：`google-genai` を用いた `/image generate`・`/image edit` を提供。アスペクト比指定と 10 分間の対話的な再生成・編集に対応。
- **オーナー DM メールブリッジ（`dotmail`）** は通常の DM を固定アドレスへ送り、返信をチャットで届けます。`/dotbind` で停止・再開できます。
- **プライベート・セカンドブレイン（`knowledge`）**：プライベート `#inbox` を自動インデックス化し、SQLite FTS5 + ローカル疎ベクトル（任意でローカル ONNX 埋め込み）によるページネーション付き `/recall` 検索を実現。
- **3 言語 i18n（`lang`）**：コマンド名・オプション・UI を `zh-TW`、`en-US`、`ja` に完全対応。

---

## 機能モジュール・コマンド一覧

### コアモジュール（常時有効）

#### 1. 音楽再生（`music`）
Nextcord 3.2.0 の DAVE 音声経路と FFmpeg Opus を使用します。プレイリスト・チャンネルバインド・言語設定は SQLite に保存され、再生位置・キュー・履歴はメモリ上にのみ保持されます。

| コマンド | 必要権限 | 概要 |
| --- | --- | --- |
| `/music bind [voice_channel]` | **サーバー管理** | 音楽コマンドを現在のテキストチャンネルにバインド（任意で特定のボイスチャンネルも指定可能）。 |
| `/music unbind` | **サーバー管理** | サーバーの音楽チャンネルバインドを解除。 |
| `/music status` | **サーバー管理** | プライベート UI v2 パネルを開き、状態確認・バインド／解除・ボイスチャンネル切替・任意ボイス許可を操作。 |
| `/play` | 同一ボイスチャンネル | サーバー用ローカル曲名、または単一の YouTube / Bilibili HTTPS 動画 URL を追加。 |
| `/search` | 同一ボイスチャンネル | 1〜120 文字で YouTube を検索し、プライベートメニューから選択して追加（最大 10 件）。 |
| `/panel` | 同一ボイスチャンネル | 現在のテキストチャンネルに共有操作パネルを作成（旧パネルは無効化）。再起動後の再作成にも使用。 |
| `/playlist` | 同一ボイスチャンネル（`delete` は**サーバー管理**） | `list`（一覧）、`save`（現在曲＋キュー保存）、`load`（順次追加）、`delete`（削除）。`list` 以外は `name` 必須。 |
| `/leave` | 同一ボイスチャンネル | プライベート警告カードで確認後、キューを消去して切断しリソースを解放。 |

- **パネル 1 列目**：`⏮` 前の曲、`⏯` 一時停止/再開、`⏭` スキップ、`🔁`/`🔂` リピート（オフ / 1 曲 / 全曲）、`⏹` 停止＆キュー消去（確認あり）。
- **パネル 2 列目**：`📜` キュー表示（プライベート、1 ページ 5 曲、ジャンプ／削除可能）、`🔀` シャッフル、`🔉`/`🔊` 音量調整（0〜150%、10% 刻み。現在位置から Opus エンコードを再起動するため一時的に途切れる場合があります）、`✨` AI ムード選曲（`ENABLE_AI=true` 時、既定 AI モデルで 1〜5 曲を推薦し YouTube 検索結果をプレビュー後に追加）。
- **操作・ライフサイクル制限**：音楽操作はボットと同じボイスチャンネル内のメンバーに限定（`/music bind` 有効時はバインド先テキスト／ボイスチャンネルにも限定）。パネルは状態変化時および約 15 秒ごとに更新され、プライベートメニューは 90 秒でタイムアウトします。再生終了後約 2 分間の無操作、または最後の人間リスナー退出時に自動切断します。
- **対応ソースとメディア制限**：
  - **YouTube**：`watch`、`shorts`、`youtu.be`（`yt-dlp` EJS 用に Deno 2.6 以上が必要）。
  - **Bilibili**：`BV`、`av` 動画 URL（分 P パラメータおよび短縮 URL は拒否）。
  - **ローカル音声**：`MEDIA_DIR/<GUILD_ID>/` 直下のファイルのみ。ファイル名本体は 1〜64 文字の ASCII 英数字・`_`・`-`、拡張子は小文字の `.wav`、`.mp3`、`.flac`、`.ogg`、`.opus`、`.m4a`。同名異形式、シンボリックリンク、ハードリンク、空ファイル、パス文字は拒否されます。
  - **上限**：1 曲あたり最大 64 MiB・900 秒（`ffprobe` で検証）。オンライン音声は再生ごとの一時ディレクトリへダウンロードされ、終了・スキップ・失敗・切断時に削除されます。サーバーあたりプレイリスト最大 12 件（名前 1〜32 文字、最大 96,000 bytes、上書き不可）、キュー・プレイリスト各最大 20 曲、履歴最大 30 曲。

#### 2. 言語設定（`lang`）

| コマンド | 必要権限 | 概要 |
| --- | --- | --- |
| `/lang [scope] [language]` | `personal`：全員；`server`：**サーバー管理** | 引数なしでプライベート UI v2 言語設定パネルを開きます。`scope`（`personal` / `server`）と `language`（`zh-TW`、`en-US`、`ja`）を両方指定して即時更新することも可能です。 |

共有パネルはサーバー言語を使用します。プライベート応答は「個人設定 → サーバー設定 → `DEFAULT_LOCALE`（既定 `zh-TW`）」の順で決定され、個人設定はサーバーをまたいで適用されます。

---

### Milestone 2 オプションモジュール（初期状態ではすべて無効）

5 つのフラグはすべて既定 `false` です。必要な機能のみ環境変数で有効化してください。

#### 3. マルチ AI バインドチャンネル＆スレッドワークスペース（`ai`）
`ENABLE_AI=true` を設定し、`AI_MODEL` に以下のエイリアスのいずれかを指定します。クラウドモデルは対応する API キーが設定されている場合のみ選択メニューに表示されます。

| エイリアス | モデル設定（既定値） | 接続・API キー設定 |
| --- | --- | --- |
| `OpenAI` | `OPENAI_MODEL`（`gpt-4o-mini`） | `OPENAI_API_KEY` |
| `Gemini` | `GEMINI_MODEL`（`gemini-2.5-flash`） | `GEMINI_API_KEY` |
| `Claude` | `CLAUDE_MODEL`（`claude-sonnet-4-5`） | `ANTHROPIC_API_KEY` |
| `DeepSeek` | `DEEPSEEK_MODEL`（`deepseek-chat`） | `DEEPSEEK_API_KEY` |
| `Ollama` | `OLLAMA_MODEL`（`llama3.2`） | `OLLAMA_URL`（`http://127.0.0.1:11434`） |

| コマンド | 必要権限 | 概要 |
| --- | --- | --- |
| `/ai bind [model] [persona] [auto_chat]` | **サーバー管理** または `OWNER_DISCORD_ID`（閲覧・送信権限要） | 現在のテキストチャンネルまたはスレッドを共有 AI チャンネルにバインド。`persona` 最大 1000 文字、`auto_chat` は既定 `false`。 |
| `/ai unbind` | **サーバー管理** または `OWNER_DISCORD_ID` | 現在のチャンネル／スレッドの共有 AI バインドを解除。 |
| `/ai status` | **サーバー管理** または `OWNER_DISCORD_ID` | プライベート UI v2 パネルを開き、バインド管理・モデル切替・ペルソナ編集（`🎭`）・`🤖` 自動応答の切替を操作。 |
| `/workspace` | スレッド作成者／**スレッドの管理**、または DM の `OWNER_DISCORD_ID` | スレッドまたはオーナー DM で AI ワークスペースを開始・再開し、ピン留めカード（`🎭` ペルソナ、`📤` `conversation.md` 出力、`🧹` コンテキスト消去、`📦` アーカイブ）を表示。 |

- **スレッド公開範囲に関する注意（`/workspace`）**：`/workspace` は通常の（公開／プライベート）スレッドおよびオーナー DM で利用できます。サーバースレッド内では閲覧・投稿権限を持つメンバーのメッセージもモデルへ送信され、返信はそのスレッドに残ります。本人のみ閲覧したい場合はプライベートスレッドまたは DM で使用してください。
- **⚠️ `auto_chat` 公開返信に関する注意**：`/ai bind` でバインドしたチャンネルまたはスレッドで `auto_chat=true` を有効にすると、**閲覧・投稿権限を持つすべてのメンバーの通常メッセージ・返信に対して AI が公開返信を行います**（ペルソナと直近 20 ターンの共有履歴を送信）。参加者へ必ず事前周知してください。共有チャンネル応答の操作ボタン（`🔄` 再試行、`◀`/`▶` バージョン切替、`📋` Markdown コピー、モデル切替）は**サーバー管理**または `OWNER_DISCORD_ID` に限定されます。
- **ワークスペースと共有チャンネルの分離**：同一スレッドで個人 `/workspace` と `/ai bind` を併用することはできず、履歴も分離保存されます（`turn.shared`）。トークン数がプロバイダから返らない場合、推定値に `~` が付きます。

#### 4. Google Nano Banana 画像生成・編集（`image`）
`ENABLE_IMAGE=true`、`GEMINI_API_KEY`、`IMAGE_MODEL`（既定 `gemini-2.5-flash-image`）を設定します。

| コマンド | 必要権限 | 概要 |
| --- | --- | --- |
| `/image generate` | サーバーテキストチャンネル | `prompt`（1〜1500 文字）と任意の `ratio`（`1:1`、`16:9`、`9:16`、`4:3`、`3:4`）から画像を生成。 |
| `/image edit` | サーバーテキストチャンネル | 添付画像 `attachment`（静止画 PNG / JPEG / WebP、最大 8 MiB・2,000 万画素）を `prompt` と任意の `ratio` で編集。 |

結果はチャンネルに公開投稿されます（最大 4 枚、合計 8 MiB 上限）。実行者本人は 10 分間、バリエーション再生成、プロンプト修正、アスペクト比変更、元画像リンクの利用が可能です。

#### 5. オーナー DM メールブリッジ（`dotmail`）
`DOTMAIL_ENABLED=true`、`OWNER_DISCORD_ID`、`GPT_EMAIL`、`GPT_APP_PASSWORD`（アプリパスワード）、`DOT_TARGET_EMAIL`、`DOT_SUBJECT`（既定 `[Dot]`）、`SMTP_HOST`（暗黙的 TLS 465）、`IMAP_HOST`（暗黙的 TLS 993）を設定します。

**モジュールを有効にすると、最初の通常メッセージからメールが送信されます。** `DOTMAIL_AUTO_BIND=true`（既定）でモードが未設定の場合、`OWNER_DISCORD_ID` とボットの 1 対 1 の DM で最初のテキストまたは返信を送ると、メールモードに切り替わり、そのメッセージが `DOT_TARGET_EMAIL` に届きます。グループ DM、サーバー、他のユーザー、ボット、Webhook、転送メッセージ、システム通知、空白および `/`・`／`・`!`・`！`・`.`・`?`・`？` で始まるコマンドは対象外です。添付を除きテキストのみ送ります。

| オーナー DM での操作 | 動作 |
| --- | --- |
| `/dotbind` | 宛先の確認と一時停止（🔓）、開始・再開（📌）ができます。最初の送信前でも停止できます。90 秒以内に確定してください。手動で開始するには `DOTMAIL_AUTO_BIND=false` にします。 |
| `/dot` または `dot:<本文>` | 停止中や AI 利用中も 1 件だけ送信できます（1〜4000 文字）。予約済みの `dot:` は AI に送られません。 |
| `/workspace` | AI が有効なら切り替えます。切り替え中に届いた DM は待機します。開始に失敗した場合やアーカイブ後も自動転送は停止したままです。`/dotbind` で再開できます。 |

停止状態とモードは SQLite に保存され、再起動後も維持されます。一時停止の対象は自動送信のみです。モジュールの無効化やオーナー、送信元、宛先、SMTP／IMAP ホスト、件名プレフィックスの変更で転送の設定は解除されます。`/dotbind` で再開してください。アプリパスワードのみの変更は転送に影響しません。

- **送信状態**は権限があれば 📨 から ✅ または ⚠️ に変わり、失敗時のみテキストで通知します。SMTP は自動再送しません。結果が不明な場合は送信済みフォルダーを確認してください。リアクションが遅れても、元のメッセージと返信の送信順は変わりません。
- **Discord の返信**で対象のメッセージを指定すると、新着や経過時間に関係なく、そのメールの件名と有効な Message-ID を使います。対応が不明な返信は新規スレッドになります。指定がない場合は最後に成功したやり取りから 24 時間以内なら同じスレッドを続けます。`Reply-To` は無視し、常に固定の宛先に送信します。
- **受信**には `From` と `DOT_TARGET_EMAIL` の完全一致、および `Re:` を除いた件名の先頭に `DOT_SUBJECT` が必要です。`DOT_SUBJECT_OPTIONAL=true` で件名の条件だけを解除できます。本文と小さな時刻表示をオーナーの DM のみに届け、メンション通知は無効にします。1950 文字を超える場合は返信可能な `.txt` 添付になります。以前の通知カードのボタンも引き続き使えます。
- **IMAP** は起動時に `INBOX` を読み取り専用で確認し、1 MiB 未満のメールを 20 件ずつ取得します。Python 3.12〜3.13 で IDLE を利用し、変更通知または 4 分の経過で再接続します。非対応または障害時は `DOTMAIL_POLL_SECONDS` 秒間隔（既定 20 秒）のポーリングに切り替え、再接続時に IDLE を再試行します。保存した UID と Message-ID で重複メールを除外します。
- **DM 配信**は初回を含め最大 3 回試みます。Discord からメッセージ ID が返ると、まず SQLite に配信記録を保存します。送信待ち一覧の更新に失敗した場合、再起動後も更新だけを再試行し、DM は再送しません。最初の記録を保存できない間は後続の配信を止め、メモリ上の記録から保存を再試行します。Discord が配信後に応答を返せなかった場合や、保存前にボットが停止した場合は重複する可能性があります。

#### 6. プライベート・セカンドブレイン（`knowledge`）
`ENABLE_KNOWLEDGE=true` を設定します。`.env` で `INBOX_GUILD_ID` と `INBOX_CHANNEL_ID` を事前指定（両方指定または両方省略）するか、Discord のプライベートチャンネルで直接 `/inbox bind` を実行します。

| コマンド | 必要権限 | 概要 |
| --- | --- | --- |
| `/inbox bind` | **サーバー管理** または `OWNER_DISCORD_ID` | 現在のプライベートテキストチャンネルをサーバーの `#inbox` にバインド（`@everyone` 閲覧禁止かつ実行者に閲覧・履歴閲覧権限が必要）。 |
| `/inbox unbind` | **サーバー管理** または `OWNER_DISCORD_ID` | サーバーの `#inbox` バインドを解除。 |
| `/inbox status` | **サーバー管理** または `OWNER_DISCORD_ID` | プライベート UI v2 パネルを開き、状態確認とバインド／解除を操作。 |
| `/recall` | プライベート `#inbox` メンバー（閲覧＋履歴） | ノートを検索（`query` 1〜120 文字）し、最大 5 件のライブ検証済み結果をプライベートページネーション UI v2 カードで表示。 |

- **UI v2 検索カード**：ノート本文・元チャンネル・相対時刻・検索モード（`lexical`／`semantic`）・`◀`/`▶` ページ切替・`🔗` **元メッセージへ移動**・`🧠` **質問する**（`ENABLE_AI=true` 時、ノート本文を共有チャンネルへ一切出さずに既定 AI モデルへプライベート質問可能）を備えます。
- **オフラインハイブリッド検索**：SQLite FTS5 とローカル単語・文字 3-gram 疎ベクトルのコサイン類似度で順位付け（外部 API 不要）。
- **任意のローカル ONNX セマンティック検索**：`pip install ".[embedding]"`（Docker の場合は `--build-arg INSTALL_EMBEDDING=true`）を導入し、`KNOWLEDGE_EMBEDDING_DIR` に `model.onnx` と `tokenizer.json` を配置した信頼できる絶対パスを指定します（CPU 推論、最大 256 トークン、自動ダウンロードなし）。推論失敗時は自動的にオフライン語彙検索へフォールバックしフッターに通知します。

#### 7. オプション Orca 開発ブリッジ（`dev_bridge`）
`DEV_BRIDGE_ENABLED=true`（文字通り `true` のみ有効）、`OWNER_DISCORD_ID`、`DEV_WORKSPACE`（シンボリックリンク・ジャンクション不可の絶対パス）を設定します。Orca CLI が `PATH` にない場合は `ORCA_CLI_COMMAND` に絶対パスを指定します（Windows は `orca.exe`、Linux/macOS は `orca-ide`）。

| コマンド | 必要権限 | 概要 |
| --- | --- | --- |
| `/orca bind` | `OWNER_DISCORD_ID` のみ | 厳格なプライベートテキストチャンネルをバインド（`@everyone` の明示的な閲覧拒否があり、他のロールやオーナー／ボット以外のメンバーに閲覧許可がないこと）。 |
| `/orca unbind` | `OWNER_DISCORD_ID` のみ | サーバーの Orca チャンネルバインドを解除。 |
| `/orca status` | `OWNER_DISCORD_ID` のみ | プライベート UI v2 パネルを開き、状態確認とバインド／解除を操作。 |
| `/dev` | `OWNER_DISCORD_ID`（DM またはバインド済みプライベートチャンネル） | 引数なし。ローカルで読み取り専用 `worktree show`（タイムアウト 5 秒）を実行し、状態・アーカイブ有無・子ワークツリー数のみ返却。 |

SQLite の `audit` テーブルには時刻・操作名・結果コードのみ記録されます。標準 Docker イメージには Orca CLI は含まれません。

---

## クイックスタート（Quick Start）

### Discord ボットの準備
1. [Discord Developer Portal](https://discord.com/developers/applications) でアプリとボットを作成します。
2. `bot` と `applications.commands` スコープでサーバーへ招待し、**チャンネルを見る・メッセージを送信・埋め込みリンク・接続・発言**の権限を付与します。
3. 音楽機能のみなら **Guilds** と **Voice States** インテントで動作します。`ENABLE_AI` または `ENABLE_KNOWLEDGE` を有効にする場合は、Developer Portal で **Message Content Intent** をオンにし、必要に応じて**メッセージ履歴を読む・スレッドでメッセージを送信・メッセージの管理（ピン留め）・スレッドの管理・ファイルを添付**権限を付与してください。
4. 有料 AI／画像コマンドを利用できるロールは、サーバーの「連携サービス（Integrations）」権限で制限することを推奨します。

### 方法 A：Docker Compose（NAS・本番運用推奨）

```sh
cp .env.example .env
# .env を編集し DISCORD_TOKEN（および必要な M2 フラグ）を設定
mkdir -p data media

# 設定検証とビルド
docker compose config --quiet
docker compose build
docker compose run --rm --no-deps echobrain python -m echobrain --help

# バックグラウンド起動
docker compose up -d
docker compose ps
```

コンテナ内でローカル ONNX 埋め込みを有効にする場合：

```sh
docker compose build --build-arg INSTALL_EMBEDDING=true
```

### 方法 B：`uv` または `venv` によるローカル起動

**前提環境**：Python 3.12 または 3.13（3.12 推奨）、`libopus` 対応の FFmpeg および `ffprobe`（`PATH` 設定済み）、YouTube 再生には Deno 2.6 以上。

#### `uv` を使う場合

```sh
uv venv --python 3.12
uv pip install ".[test]"          # 実行のみは "."、ONNX 対応は ".[embedding]"
cp .env.example .env              # Windows PowerShell: Copy-Item .env.example .env
```

#### 標準 `venv` + `pip` を使う場合

```powershell
# Windows PowerShell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install ".[test]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

```sh
# Linux / macOS
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install ".[test]"
cp -n .env.example .env
```

#### オフラインテスト音源の生成と起動

`GUILD_ID` を対象サーバーの数値 ID に置き換えて実行します。`--demo` はログインや `.env` 読込を行わずに 8 秒の合成 WAV を生成します。

```sh
python -m echobrain --demo media/GUILD_ID/demo.wav
python -m echobrain
```

*（インストール済みの `echobrain` コマンドや `uv run echobrain` でも起動できます。）* グローバルスラッシュコマンドの同期後、ボイスチャンネルに参加して `/play source:demo` で動作確認できます。

---

## 主な環境変数と安全な既定値

全項目のテンプレートは [`.env.example`](../.env.example) を参照してください。環境変数は `.env` より優先されます。`.env`、`data/`、実認証情報、プライベートなサーバー／ユーザー ID は決してリポジトリへコミットしないでください。

| 変数名 | 既定値 | 説明 |
| --- | --- | --- |
| `DISCORD_TOKEN` | *（必須）* | Discord ボットトークン。 |
| `DEFAULT_LOCALE` | `zh-TW` | 既定ロケール（`zh-TW`、`en-US`、`ja`）。 |
| `DATA_DIR` | `data` | `echobrain.sqlite3` の保存先（初回起動時にスキーマ v6 へ自動マイグレーション）。 |
| `MEDIA_DIR` | `media` | サーバー別ローカル音声のルートディレクトリ（`MEDIA_DIR/<GUILD_ID>/`）。 |
| `OWNER_DISCORD_ID` | *（空）* | ボットオーナーの Discord 数値 ID（`dotmail`、`dev_bridge`、`/orca`、DM `/workspace` で必須）。 |
| `ENABLE_AI` | `false` | `/ai` バインド、`/workspace`、✨ AI ムード選曲、`/recall` 🧠 質問を有効化。 |
| `AI_MODEL` | *（空；`.env.example` のサンプル値は `Ollama`）* | `ENABLE_AI=true` 時は必須（アプリ本体と Compose の既定は空で、未指定のまま起動すると拒否されます）。`OpenAI`、`Gemini`、`Claude`、`DeepSeek`、`Ollama` から選択。 |
| `ENABLE_IMAGE` | `false` | `/image generate`・`/image edit` を有効化（`GEMINI_API_KEY`、`IMAGE_MODEL` 必須）。 |
| `DOTMAIL_ENABLED` | `false` | オーナー DM SMTP/IMAP メールブリッジを有効化（`GPT_EMAIL`、`GPT_APP_PASSWORD`、`DOT_TARGET_EMAIL`、`DOT_SUBJECT`、`SMTP_HOST`、`IMAP_HOST`）。 |
| `DOTMAIL_AUTO_BIND` | `true` | 有効時に未設定のオーナー DM で自動転送を開始。 |
| `DOT_SUBJECT_OPTIONAL` | `false` | 固定の送信元から任意の件名を許可。 |
| `DOTMAIL_POLL_SECONDS` | `20` | IMAP の代替ポーリング間隔（1〜3600 秒）。 |
| `ENABLE_KNOWLEDGE` | `false` | `/inbox` バインドと `/recall` を有効化（`INBOX_GUILD_ID`＋`INBOX_CHANNEL_ID` は任意の組、`KNOWLEDGE_EMBEDDING_DIR` 任意）。 |
| `DEV_BRIDGE_ENABLED` | `false` | `/orca` と `/dev` を有効化するには `true` を指定（`OWNER_DISCORD_ID`、`DEV_WORKSPACE` 必須、`ORCA_CLI_COMMAND` 任意）。 |

---

## オフラインテストとパッケージング

テストスイートは **203 件のオフラインテスト**で構成され、コア音楽・SQLite v1〜v6 マイグレーション・Milestone 2 連携・永続チャンネルバインド・UI v2 パネルを検証します。合成音声とモック化された Discord / CDN 応答を使用し、`pytest-socket` でループバックおよびローカルソケット以外の通信を遮断して実行されます。

```sh
python -m pytest -q
ruff check .
ruff format --check .
python -m pip wheel --no-deps . -w dist
```

---

## 既知の制限事項と NAS 実機運用上の注意

- **CPU アーキテクチャ互換性**：Linux / NAS ホストのアーキテクチャで `denoland/deno:bin-2.6.0` イメージと `dave-py` wheel（`nextcord[voice]==3.2.0` は DAVE 必須）が利用可能か事前確認してください。
- **コンテナ UID/GID 権限**：コンテナは UID/GID `10001:10001` で動作します。`./data` への書き込み権限と `./media` への読み取り権限を付与してください。
- **SQLite のファイルロックとバックアップ**：`./data` はファイルロック対応のローカルディスクに配置してください（NFS/SMB 上の SQLite は非推奨）。`data/echobrain.sqlite3` のバックアップ前は必ずコンテナを停止してください。
- **平文データの保護**：SQLite にはバインド設定、ワークスペース会話、履歴、メール通知、プライベートノート、ベクトル、監査ログが平文で保存されます。`data/` とバックアップへのアクセス権限を厳格に制限してください。
- **単一インスタンス運用**：同一データベース・メールボックスに対して複数インスタンスを同時起動しないでください（特に `dotmail` 有効時）。
- **Docker 内の Ollama**：コンテナ内の `127.0.0.1` はコンテナ自身を指します。ホストや Docker ネットワーク側のアドレスを `OLLAMA_URL` に指定してください。
- **tmpfs 容量とアウトバウンド通信**：`compose.yaml` は 256 MiB の `/tmp` tmpfs を使用します。複数サーバー同時再生時は容量を拡張してください。インバウンドポートは不要ですが、Discord HTTPS・Gateway・音声 UDP および利用するプラットフォーム／AI／メールサーバーへのアウトバウンド通信を許可する必要があります。
- **スキーマ v6 へのアップグレード**：事前に停止・バックアップを行い、Python の SQLite が FTS5 に対応しているか確認してください。初回起動時に自動で `user_version = 6` へマイグレーションされます（既存の言語・プレイリスト・ワークスペース・環境変数の受信箱設定は保持されます）。v0.1 からの移行時はオーナー DM で `/workspace` を再実行してください。
- **外部プラットフォーム制限**：YouTube / Bilibili のログイン要求、年齢・地域制限、DRM、仕様変更により再生できない場合があります。動作確認にはローカル音声または `--demo` を利用してください。

---

## ライセンス

[MIT License](../LICENSE) の下で公開されています。
