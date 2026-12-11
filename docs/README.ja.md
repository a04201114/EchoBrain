# EchoBrain

🌐 [English](../README.md) | [繁體中文](README.zh-TW.md) | **日本語**

**EchoBrain** は、Python と Nextcord 3.2.0 で構築された MIT ライセンスのセルフホスト型 Discord ボットです。ネイティブ Embed パネルを備えた音楽再生機能（DAVE エンドツーエンド暗号化音声 + FFmpeg Opus）を核とし、5 つのオプトイン型 Milestone 2 モジュール（マルチ AI スレッドワークスペース、Google Nano Banana 画像生成・編集、オーナー専用 SMTP/IMAP DM メールブリッジ、プライベート `#inbox` セカンドブレイン＋`/recall`、読み取り専用 Orca 開発ブリッジ）を搭載しています。データは SQLite に保存され、英語・繁體中文・日本語の 3 言語に対応しています。

## 主な特徴

- **セキュア・バイ・デフォルト**：5 つの Milestone 2 モジュール（`ai`、`image`、`dotmail`、`knowledge`、`dev_bridge`）はすべて初期状態で無効（`false`）。Docker Compose は非 root（`10001:10001`）、読み取り専用ルート FS、`cap_drop: [ALL]`、`no-new-privileges`、インバウンドポート不要で動作します。
- **ネイティブ Discord 音楽パネル**：YouTube、Bilibili、サーバーごとに隔離されたローカル音声を Nextcord 3.2.0 の DAVE 音声経路で再生。
- **マルチ AI ワークスペース**：LiteLLM 経由で `OpenAI`、`Gemini`、`Claude`、`DeepSeek`、`Ollama` に対応。ストリーミングプレビュー、バージョン履歴切替、ペルソナ設定、Markdown エクスポートを備えます。
- **Google Nano Banana 画像生成**：`google-genai` を用いた `/image generate`・`/image edit` を提供。アスペクト比指定と 10 分間の対話的な再生成・編集に対応。
- **オーナー DM メールブリッジ（`dotmail`）**：明示的同意に基づく SMTP/IMAP 双方向ブリッジ。単発送信、DM 自動転送の切替、IMAP アラートカードを搭載。
- **プライベート・セカンドブレイン（`knowledge`）**：プライベート `#inbox` を自動インデックス化し、SQLite FTS5 + ローカル疎ベクトル（さらに任意でローカル ONNX 埋め込み）による `/recall` 検索を実現。
- **3 言語 i18n（`lang`）**：コマンド名・オプション・UI を `zh-TW`、`en-US`、`ja` に完全対応。個人設定とサーバー設定を独立管理できます。

---

## 機能モジュール一覧

### コアモジュール（常時有効）

#### 1. 音楽再生（`music`）
Nextcord 3.2.0 の DAVE 音声経路と FFmpeg Opus を使用します。プレイリストと言語設定は SQLite に保存され、再生位置・キュー・履歴はメモリ上にのみ保持されます。

| コマンド | 概要 |
| --- | --- |
| `/play` | サーバー用ローカル曲名、または単一の YouTube / Bilibili HTTPS 動画 URL を追加。 |
| `/search` | 1〜120 文字で YouTube を検索し、プライベートメニューから選択して追加（最大 10 件）。 |
| `/panel` | 現在のテキストチャンネルに共有操作パネルを作成（旧パネルは無効化）。再起動後の再作成にも使用。 |
| `/playlist` | `list`（一覧）、`save`（現在曲＋キュー保存）、`load`（順次追加）、`delete`（削除）。`list` 以外は `name` 必須、`delete` には「サーバー管理」権限が必要。 |
| `/leave` | プライベート確認後にキューを消去し、ボイスチャンネルから切断してリソースを解放。 |

- **パネル 1 列目**：`⏮` 前の曲、`⏯` 一時停止/再開、`⏭` スキップ、`🔁`/`🔂` リピート（オフ / 1 曲 / 全曲）、`⏹` 停止＆キュー消去（確認あり）。
- **パネル 2 列目**：`📜` キュー表示（プライベート、1 ページ 5 曲、ジャンプ／削除可能）、`🔀` シャッフル、`🔉`/`🔊` 音量調整（0〜150%、10% 刻み。現在位置から Opus エンコードを再起動するため一時的に途切れる場合があります）、`✨` AI ムード選曲（`ENABLE_AI=true` 時、既定 AI モデルで 1〜5 曲を推薦し YouTube 検索結果をプレビュー後に追加）。
- **操作・ライフサイクル制限**：音楽操作はボットと同じボイスチャンネル内のメンバーに限定。パネルは状態変化時および約 15 秒ごとに更新され、プライベートメニューは 90 秒でタイムアウトします。再生終了後約 2 分間の無操作、または最後の人間リスナー退出時に自動切断します。
- **対応ソースとメディア制限**：
  - **YouTube**：`watch`、`shorts`、`youtu.be`（`yt-dlp` EJS 用に Deno 2.6 以上が必要）。
  - **Bilibili**：`BV`、`av` 動画 URL（分 P パラメータおよび短縮 URL は拒否）。
  - **ローカル音声**：`MEDIA_DIR/<GUILD_ID>/` 直下のファイルのみ。ファイル名本体は 1〜64 文字の ASCII 英数字・`_`・`-`、拡張子は小文字の `.wav`、`.mp3`、`.flac`、`.ogg`、`.opus`、`.m4a`。同名異形式、シンボリックリンク、ハードリンク、空ファイル、パス文字は拒否されます。
  - **上限**：1 曲あたり最大 64 MiB・900 秒（`ffprobe` で検証）。オンライン音声は再生ごとの一時ディレクトリへダウンロードされ、終了・スキップ・失敗・切断時に削除されます。サーバーあたりプレイリスト最大 12 件（名前 1〜32 文字、最大 96,000 bytes、上書き不可）、キュー・プレイリスト各最大 20 曲、履歴最大 30 曲。

#### 2. 言語設定（`lang`）
| コマンド | 概要 |
| --- | --- |
| `/lang` | `scope`（`personal` または `server`）と `language`（`zh-TW`、`en-US`、`ja`）を設定。`server` には「サーバー管理」権限が必要。 |

共有パネルはサーバー言語を使用します。プライベート応答は「個人設定 → サーバー設定 → `DEFAULT_LOCALE`（既定 `zh-TW`）」の順で決定され、個人設定はサーバーをまたいで適用されます。

---

### Milestone 2 オプションモジュール（初期状態ではすべて無効）

5 つのフラグはすべて既定 `false` です。必要な機能のみ環境変数で有効化してください。

#### 3. マルチ AI スレッドワークスペース（`ai`）
`ENABLE_AI=true` を設定し、`AI_MODEL` に以下のエイリアスのいずれかを指定します。クラウドモデルは対応する API キーが設定されている場合のみ選択メニューに表示されます。

| エイリアス | モデル設定（既定値） | 接続・API キー設定 |
| --- | --- | --- |
| `OpenAI` | `OPENAI_MODEL`（`gpt-4o-mini`） | `OPENAI_API_KEY` |
| `Gemini` | `GEMINI_MODEL`（`gemini-2.5-flash`） | `GEMINI_API_KEY` |
| `Claude` | `CLAUDE_MODEL`（`claude-sonnet-4-5`） | `ANTHROPIC_API_KEY` |
| `DeepSeek` | `DEEPSEEK_MODEL`（`deepseek-chat`） | `DEEPSEEK_API_KEY` |
| `Ollama` | `OLLAMA_MODEL`（`llama3.2`） | `OLLAMA_URL`（`http://127.0.0.1:11434`） |

- **コマンド**：`/workspace` — スレッド作成者または「スレッドの管理」権限を持つメンバーがスレッド内で実行可能。`OWNER_DISCORD_ID` はボットとの 1 対 1 DM でも独立ワークスペースを開けます。
- **ピン留めカード操作**：モデル切替、ペルソナ（システムプロンプト）編集、会話の Markdown エクスポート（`conversation.md`）、コンテキスト消去（Discord メッセージ自体は削除しません）、アーカイブ。
- **応答操作**：同一モデルで再試行、別モデルで再試行、バージョン切替（`◀`/`▶`）、最新ターンの Markdown ダウンロード。プロバイダがトークン数を返さない場合、推定値に `~` が付きます。
- **プライバシー注意**：スレッドで有効化すると、そのスレッドで閲覧・投稿可能なすべてのメンバーのメッセージが、ペルソナおよび直近 20 ターンの履歴とともに選択モデルへ送信されます。参加者に事前周知してください。

#### 4. Google Nano Banana 画像生成・編集（`image`）
`ENABLE_IMAGE=true`、`GEMINI_API_KEY`、`IMAGE_MODEL`（既定 `gemini-2.5-flash-image`）を設定します。

| コマンド | 概要 |
| --- | --- |
| `/image generate` | `prompt`（1〜1500 文字）と任意の `ratio`（`1:1`、`16:9`、`9:16`、`4:3`、`3:4`）から画像を生成。 |
| `/image edit` | 添付画像 `attachment`（静止画 PNG / JPEG / WebP、最大 8 MiB・2,000 万画素）を `prompt` と任意の `ratio` で編集。 |

結果はチャンネルに公開投稿されます（最大 4 枚、合計 8 MiB 上限）。実行者本人は 10 分間、バリエーション再生成、プロンプト修正、アスペクト比変更、元画像リンクの利用が可能です。

#### 5. オーナー DM メールブリッジ（`dotmail`）
`DOTMAIL_ENABLED=true`、`OWNER_DISCORD_ID`、`GPT_EMAIL`、`GPT_APP_PASSWORD`（アプリパスワード）、`DOT_TARGET_EMAIL`、`DOT_SUBJECT`（既定 `[Dot]`）、`SMTP_HOST`（暗黙的 TLS 465）、`IMAP_HOST`（暗黙的 TLS 993）を設定します。

**既定では自動転送されません。** 以下の操作はすべて `OWNER_DISCORD_ID` とボットの 1 対 1 DM に限定されます。

| コマンド / 入力 | 概要 |
| --- | --- |
| `/dot` または `dot:<本文>` | 単発メール送信（1〜4000 文字）。`dot:` プレフィックスは予約されており、メール無効時でも AI へ転送されません。 |
| `/dotbind` | バインド状態を確認し、90 秒以内のボタン操作で DM 自動転送を有効化／解除。 |

- バインド中は DM AI が一時停止し、通常のテキストと返信が指定アドレスへ自動送信されます（添付ファイル、空メッセージ、ボット、Webhook、システムイベント、`/`・`／`・`!`・`.`・`?` 始まりのコマンド文は除外）。バインド状態は SQLite に保存され、オーナーやメール設定変更後の再起動時は再確認が必要です。
- SMTP 送信結果が不明な場合、自動再送は行いません。再送前に送信済みトレイを確認してください。
- 60 秒ごとに `INBOX` を読み取り専用ポーリングし（1 バッチ最大 20 通、1 MiB 未満）、`DOT_TARGET_EMAIL` かつ件名が `DOT_SUBJECT`（`Re:` 可）で始まるメールを DM カードとして通知します。カードには**クイック返信**（`Reply-To` を無視し設定アドレス固定送信）、**完了**、**15 分後にスヌーズ**があり、DM 配送失敗時は最大 3 回再試行します。

#### 6. プライベート・セカンドブレイン（`knowledge`）
`ENABLE_KNOWLEDGE=true`、`INBOX_GUILD_ID`、`INBOX_CHANNEL_ID` を設定します。

| コマンド | 概要 |
| --- | --- |
| `/recall` | プライベート受信箱チャンネルのノートを検索（`query` 1〜120 文字）し、最大 5 件のジャンプ URL をプライベート表示。 |

- `@everyone` の閲覧が禁止されたプライベートテキストチャンネルを指定してください。オンライン中の新規投稿・編集・削除を自動同期します。
- そのチャンネルで「チャンネルを見る」「メッセージ履歴を読む」権限を持つメンバーのみ `/recall` を実行でき、結果表示前に Discord 側の実メッセージと内容を照合します。
- **オフラインハイブリッド検索**：SQLite FTS5 とローカル単語・文字 3-gram 疎ベクトルのコサイン類似度で順位付け（外部 API 不要）。
- **任意のローカル ONNX セマンティック検索**：`pip install ".[embedding]"`（Docker の場合は `--build-arg INSTALL_EMBEDDING=true`）を導入し、`KNOWLEDGE_EMBEDDING_DIR` に `model.onnx` と `tokenizer.json` を配置した信頼できる絶対パスを指定します（CPU 推論、最大 256 トークン、自動ダウンロードなし）。推論失敗時は自動的にオフライン検索へフォールバックします。

#### 7. オプション Orca 開発ブリッジ（`dev_bridge`）
`DEV_BRIDGE_ENABLED=true`、`OWNER_DISCORD_ID`、`DEV_WORKSPACE`（シンボリックリンク・ジャンクション不可の絶対パス）を設定します。Orca CLI が `PATH` にない場合は `ORCA_CLI_COMMAND` に絶対パスを指定します（Windows は `orca.exe`、Linux/macOS は `orca-ide`）。

| コマンド | 概要 |
| --- | --- |
| `/dev` | オーナー DM 限定・引数なし。ローカルで読み取り専用 `worktree show`（タイムアウト 5 秒）を実行し、状態・アーカイブ有無・子ワークツリー数のみ返却。 |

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

全項目のテンプレートは [`.env.example`](../.env.example) を参照してください。環境変数は `.env` より優先されます。`.env`、`data/`、認証情報は決してリポジトリへコミットしないでください。

| 変数名 | 既定値 | 説明 |
| --- | --- | --- |
| `DISCORD_TOKEN` | *（必須）* | Discord ボットトークン。 |
| `DEFAULT_LOCALE` | `zh-TW` | 既定ロケール（`zh-TW`、`en-US`、`ja`）。 |
| `DATA_DIR` | `data` | `echobrain.sqlite3` の保存先（初回起動時に v3 へ自動マイグレーション）。 |
| `MEDIA_DIR` | `media` | サーバー別ローカル音声のルートディレクトリ（`MEDIA_DIR/<GUILD_ID>/`）。 |
| `OWNER_DISCORD_ID` | *（空）* | ボットオーナーの Discord 数値 ID（`dotmail`、`dev_bridge`、DM `/workspace` で必須）。 |
| `ENABLE_AI` | `false` | AI ワークスペースおよび ✨ AI ムード選曲を有効化。 |
| `AI_MODEL` | `Ollama` | 既定の AI エイリアス（`OpenAI`、`Gemini`、`Claude`、`DeepSeek`、`Ollama`）。 |
| `ENABLE_IMAGE` | `false` | `/image generate`・`/image edit` を有効化（`GEMINI_API_KEY`、`IMAGE_MODEL` 必須）。 |
| `DOTMAIL_ENABLED` | `false` | オーナー DM SMTP/IMAP メールブリッジを有効化（`GPT_EMAIL`、`GPT_APP_PASSWORD`、`DOT_TARGET_EMAIL`、`DOT_SUBJECT`、`SMTP_HOST`、`IMAP_HOST`）。 |
| `ENABLE_KNOWLEDGE` | `false` | プライベート `#inbox` インデックスと `/recall` を有効化（`INBOX_GUILD_ID`、`INBOX_CHANNEL_ID` 必須、`KNOWLEDGE_EMBEDDING_DIR` 任意）。 |
| `DEV_BRIDGE_ENABLED` | `false` | オーナー DM の読み取り専用 `/dev` を有効化（`DEV_WORKSPACE` 必須、`ORCA_CLI_COMMAND` 任意）。 |

---

## オフラインテストとパッケージング

テストは合成音声とモック化された Discord / CDN 応答を使用し、`pytest-socket` でループバックおよびローカルソケット以外の通信を遮断して実行されます。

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
- **平文データの保護**：SQLite にはワークスペース会話、履歴、メール通知、プライベートノート、ベクトル、監査ログが平文で保存されます。`data/` とバックアップへのアクセス権限を厳格に制限してください。
- **単一インスタンス運用**：同一データベース・メールボックスに対して複数インスタンスを同時起動しないでください（特に `dotmail` 有効時）。
- **Docker 内の Ollama**：コンテナ内の `127.0.0.1` はコンテナ自身を指します。ホストや Docker ネットワーク側のアドレスを `OLLAMA_URL` に指定してください。
- **tmpfs 容量とアウトバウンド通信**：`compose.yaml` は 256 MiB の `/tmp` tmpfs を使用します。複数サーバー同時再生時は容量を拡張してください。インバウンドポートは不要ですが、Discord HTTPS・Gateway・音声 UDP および利用するプラットフォーム／AI／メールサーバーへのアウトバウンド通信を許可する必要があります。
- **旧バージョンからのアップグレード**：事前に停止・バックアップを行い、Python の SQLite が FTS5 に対応しているか確認してください。アップグレード後にオーナー DM で `/workspace` を再実行すると DM AI が再開されます。
- **外部プラットフォーム制限**：YouTube / Bilibili のログイン要求、年齢・地域制限、DRM、仕様変更により再生できない場合があります。動作確認にはローカル音声または `--demo` を利用してください。

---

## ライセンス

[MIT License](../LICENSE) の下で公開されています。
