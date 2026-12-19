# EchoBrain

🌐 **English** | [繁體中文](docs/README.zh-TW.md) | [日本語](docs/README.ja.md)

**EchoBrain** is an MIT-licensed, self-hosted Discord bot built with Python and Nextcord 3.2.0. It combines a native-embed Discord music player (with DAVE end-to-end encrypted voice and FFmpeg Opus) with five opt-in Milestone 2 productivity modules: multi-provider AI channels & thread workspaces, Google Nano Banana image generation/editing, an owner-only SMTP/IMAP DM mail bridge, a private `#inbox` second brain with offline/ONNX `/recall`, and a read-only Orca dev bridge—backed by SQLite (schema v6), in-Discord persistent channel bindings, private interactive UI v2 panels, and trilingual i18n (`zh-TW`, `en-US`, `ja`).

## Highlights

- **Secure by Default**: All five Milestone 2 modules (`ai`, `image`, `dotmail`, `knowledge`, `dev_bridge`) are disabled (`false`) out of the box. Hardened Docker Compose runs as non-root (`10001:10001`) with a read-only root filesystem, `cap_drop: [ALL]`, `no-new-privileges`, and zero inbound ports.
- **In-Discord Persistent Bindings (SQLite v6)**: Configure channel bindings directly via `/music`, `/ai`, `/inbox`, and `/orca` (`bind | unbind | status`) with conflict prevention across modules and interactive private settings panels (`dotmail` remains strictly owner DM-only via `/dotbind`).
- **Private Interactive UI v2**: Ephemeral, user-bound panels for `/lang`, binding status controls, and paginated `/recall` cards with optional private AI discussion (`🧠`), plus updated emoji controls across music, AI, and mail cards.
- **Native Discord Music Panel**: Interactive persistent embed controls for YouTube, Bilibili, and guild-isolated local audio over Nextcord 3.2.0's DAVE voice path.
- **Multi-AI Workspaces & Bound Channels**: LiteLLM support for `OpenAI`, `Gemini`, `Claude`, `DeepSeek`, and `Ollama` in thread or owner DM `/workspace` sessions and shared `/ai bind` channels.
- **Google Nano Banana Imaging**: `/image generate` and `/image edit` via `google-genai` with aspect-ratio selection and 10-minute interactive iteration controls.
- **Owner DM Mail Bridge (`dotmail`)** sends ordinary owner DMs to a fixed address and brings replies back as chat messages. Use `/dotbind` to pause or resume.
- **Private Second Brain (`knowledge`)**: Private `#inbox` auto-indexing with paginated `/recall` powered by SQLite FTS5 + local sparse vectors, plus optional offline ONNX semantic embeddings.
- **Trilingual i18n (`lang`)**: Full UI and slash-command localization in Traditional Chinese (`zh-TW`), English (`en-US`), and Japanese (`ja`).

---

## Feature Modules & Commands

### Core Modules (Always Enabled)

#### 1. Music (`music`)
Plays audio over Nextcord 3.2.0 DAVE voice + FFmpeg Opus. Playlists, bindings, and language preferences persist in SQLite; playback progress, queue, and history stay in memory.

| Command | Permissions | Usage |
| --- | --- | --- |
| `/music bind [voice_channel]` | **Manage Server** | Bind music commands to the current text channel (and optionally restrict to a specific voice channel). |
| `/music unbind` | **Manage Server** | Remove the guild's music channel binding. |
| `/music status` | **Manage Server** | Open the private UI v2 panel to view status, bind/unbind, switch voice channel, or allow any voice channel. |
| `/play` | Same voice channel | Enqueue a guild-local track name or a single HTTPS YouTube / Bilibili video URL. |
| `/search` | Same voice channel | Search YouTube (1–120 chars) and pick from an ephemeral menu (up to 10 results). |
| `/panel` | Same voice channel | Post a new shared control panel in the current text channel (disables the previous panel). Use after restarts to recreate it. |
| `/playlist` | Same voice channel (`delete`: **Manage Server**) | `list` playlists, `save` current track + queue, `load` sequentially, or `delete` a playlist (`name` required except for `list`). |
| `/leave` | Same voice channel | Confirm via private warning embed to clear the queue, disconnect from voice, and release resources. |

- **Panel Controls (Row 1)**: `⏮` Previous, `⏯` Pause/Resume, `⏭` Skip, `🔁`/`🔂` Repeat (Off / One / All), `⏹` Stop & Clear (with confirmation).
- **Panel Controls (Row 2)**: `📜` Queue (ephemeral, 5 tracks/page, jump or remove), `🔀` Shuffle, `🔉`/`🔊` Volume (0–150% in 10% steps; restarts Opus encoding from the current position), `✨` AI Mood (when `ENABLE_AI=true`, suggests 1–5 tracks via the default AI model and previews YouTube results before adding).
- **Voice & Lifecycle Rules**: All music controls require being in the same voice channel (and bound text/voice channel when `/music bind` is active). Panels refresh on state changes and every ~15 seconds; ephemeral menus expire after ~90 seconds. The bot disconnects after ~2 minutes of idle time or when the last human listener leaves.
- **Supported Sources & Media Limits**:
  - **YouTube**: `watch`, `shorts`, and `youtu.be` URLs (requires Deno 2.6+ for `yt-dlp` EJS).
  - **Bilibili**: `BV` and `av` video URLs (multi-part `?p=` parameters and short links are rejected).
  - **Local Audio**: Direct files inside `MEDIA_DIR/<GUILD_ID>/` only. Filenames must use 1–64 ASCII alphanumeric, `_`, or `-` characters with lowercase `.wav`, `.mp3`, `.flac`, `.ogg`, `.opus`, or `.m4a`. Duplicate stems across formats, symlinks, hardlinks, empty files, and paths are rejected.
  - **Safety Limits**: Max 64 MiB and 900 seconds per track (`ffprobe` verified). Online audio downloads to a per-playback temporary directory and is cleaned up on finish, skip, failure, or disconnect. Up to 12 playlists per guild (name 1–32 chars, max 96,000 bytes, no overwrite), 20 tracks per queue/playlist, and 30 tracks in history.

#### 2. Localization (`lang`)

| Command | Permissions | Usage |
| --- | --- | --- |
| `/lang [scope] [language]` | `personal`: everyone; `server`: **Manage Server** | Run with no arguments to open the private UI v2 language panel, or pass both `scope` (`personal` / `server`) and `language` (`zh-TW`, `en-US`, `ja`) to update immediately. |

Shared panels use the server locale. Ephemeral interactions resolve in order: personal preference → server locale → `DEFAULT_LOCALE` (default `zh-TW`). Personal preferences follow the user across servers.

---

### Optional Milestone 2 Modules (Disabled by Default)

Enable only what you need via environment variables. All five flags default to `false`.

#### 3. Multi-AI Channels & Thread Workspaces (`ai`)
Set `ENABLE_AI=true` and `AI_MODEL` to one of the aliases below. Cloud models appear in menus only when their corresponding API key is set.

| Alias | Model Env Var (Default) | Connection / Key Env Var |
| --- | --- | --- |
| `OpenAI` | `OPENAI_MODEL` (`gpt-4o-mini`) | `OPENAI_API_KEY` |
| `Gemini` | `GEMINI_MODEL` (`gemini-2.5-flash`) | `GEMINI_API_KEY` |
| `Claude` | `CLAUDE_MODEL` (`claude-sonnet-4-5`) | `ANTHROPIC_API_KEY` |
| `DeepSeek` | `DEEPSEEK_MODEL` (`deepseek-chat`) | `DEEPSEEK_API_KEY` |
| `Ollama` | `OLLAMA_MODEL` (`llama3.2`) | `OLLAMA_URL` (`http://127.0.0.1:11434`) |

| Command | Permissions | Usage |
| --- | --- | --- |
| `/ai bind [model] [persona] [auto_chat]` | **Manage Server** or `OWNER_DISCORD_ID` (with channel read/send) | Bind a text channel or thread as a shared AI channel. `persona` up to 1000 chars; `auto_chat` defaults to `false`. |
| `/ai unbind` | **Manage Server** or `OWNER_DISCORD_ID` | Unbind the current channel/thread from shared AI mode. |
| `/ai status` | **Manage Server** or `OWNER_DISCORD_ID` | Open the private UI v2 panel to bind/unbind, switch model, edit persona (`🎭`), or toggle `🤖` Auto-Reply. |
| `/workspace` | Thread creator / **Manage Threads**, or `OWNER_DISCORD_ID` in DM | Start or resume a thread or owner-DM AI workspace with a pinned control card (`🎭` Persona, `📤` Export `conversation.md`, `🧹` Clear context, `📦` Archive). |

- **Thread Visibility Notice (`/workspace`)**: `/workspace` works in normal (public or private) Discord threads as well as the owner's DM. Inside a guild thread, messages from any member with read/send permissions in that thread are sent to the model and replies stay in that thread—use a private thread or DM if you need responses visible only to yourself.
- **⚠️ `auto_chat` Public Reply Notice**: When `auto_chat=true` on a channel or thread bound via `/ai bind`, **any member who can read and send messages there will trigger public AI replies** using the bound model, persona, and up to 20 recent shared turns. Inform channel participants beforehand. Reply controls (`🔄` Retry, `◀`/`▶` versions, `📋` Copy Markdown, switch model) on shared channel replies are restricted to **Manage Server** or `OWNER_DISCORD_ID`.
- **Workspace vs. Shared Channel Isolation**: A thread cannot run both an active personal `/workspace` and `/ai bind` at the same time, and shared vs. personal turn histories are stored separately (`turn.shared`). Estimated token counts are marked with `~` when a provider omits usage.

#### 4. Google Nano Banana Image Generation (`image`)
Set `ENABLE_IMAGE=true`, `GEMINI_API_KEY`, and `IMAGE_MODEL` (default `gemini-2.5-flash-image`).

| Command | Permissions | Usage |
| --- | --- | --- |
| `/image generate` | Guild text channel | Generate image(s) from `prompt` (1–1500 chars) and optional `ratio` (`1:1`, `16:9`, `9:16`, `4:3`, `3:4`). |
| `/image edit` | Guild text channel | Edit an uploaded static `attachment` (PNG, JPEG, or WebP; max 8 MiB and 20 MP) with a `prompt` and optional `ratio`. |

Results are posted publicly in the guild channel (up to 4 images, max 8 MiB combined). For 10 minutes, the original requester can generate variants, rewrite the prompt, change aspect ratio, or open the original attachment URL.

#### 5. Owner DM Mail Bridge (`dotmail`)
Set `DOTMAIL_ENABLED=true`, `OWNER_DISCORD_ID`, `GPT_EMAIL`, `GPT_APP_PASSWORD` (app password), `DOT_TARGET_EMAIL`, `DOT_SUBJECT` (default `[Dot]`), `SMTP_HOST` (implicit TLS port 465), and `IMAP_HOST` (implicit TLS port 993).

**When enabled, the first ordinary DM can send email immediately.** With `DOTMAIL_AUTO_BIND=true` (default), the first text or Reply from `OWNER_DISCORD_ID` in a one-to-one DM with the bot selects mail mode and sends that same message to `DOT_TARGET_EMAIL` if no mode has been chosen. Group DMs, servers, other users, bots, webhooks, forwards, system events, blank text and commands beginning with `/`, `／`, `!`, `！`, `.`, `?` or `？` are excluded. Only text is sent, without attachments.

| Owner DM control | Effect |
| --- | --- |
| `/dotbind` | Check the target and pause (🔓) even before the first message. Start or resume with 📌. Confirm within 90 seconds. Set `DOTMAIL_AUTO_BIND=false` to require manual binding. |
| `/dot` or `dot:<text>` | Send once (1–4000 characters) even when paused or using AI. The reserved `dot:` prefix never goes to AI. |
| `/workspace` | Switch to AI if enabled. Subsequent messages wait during setup. If setup fails or you archive the workspace, automatic email forwarding stays paused. Use `/dotbind` to resume. |

SQLite remembers pauses and mode choices across restarts. Pausing affects outbound forwarding only. Disabling the module or changing the owner, address, target, SMTP/IMAP host or subject prefix revokes an active mail binding. Resume via `/dotbind`. Rotating just the app password preserves it.

- **Sending** shows 📨, then ✅ or ⚠️ where reactions are permitted. Only failures add a status message. Check Sent before retrying an uncertain delivery. SMTP is never automatically retried. Slow reactions do not change the sending order of messages and their replies.
- **Reply** to a specific bridged message to reuse its subject and valid Message-ID, even after newer mail or a long pause. An unknown Reply starts a new thread. Plain messages continue the last successful exchange for up to 24 hours of inactivity. Every email goes to the fixed target, ignoring `Reply-To`.
- **Receiving** checks the exact `From` address against `DOT_TARGET_EMAIL` and requires the `DOT_SUBJECT` prefix (after any `Re:`). `DOT_SUBJECT_OPTIONAL=true` removes only the prefix check. Mail goes only to the owner's DM as text with a timestamp and no mention notifications. Bodies over 1950 characters arrive as a replyable `.txt` attachment. Older alert buttons still work.
- **IMAP** reads the backlog in batches of 20 messages under 1 MiB from read-only `INBOX`, then waits for IDLE notifications on Python 3.12–3.13. It reconnects on changes or after four minutes. Unsupported or failed IDLE falls back to polling every `DOTMAIL_POLL_SECONDS` (default 20) and retries IDLE on reconnect. Persistent UIDs and Message-IDs filter repeated mail.
- **DM delivery** gets up to three attempts. Once Discord returns a message ID, EchoBrain saves it in SQLite. If the outbox update fails, EchoBrain retries that update after restart without sending the DM again. If the first receipt write fails, further deliveries pause while the bot retries from memory. A duplicate is still possible if Discord accepts the DM but the response is lost or the bot stops before the receipt is saved.

#### 6. Private Second Brain (`knowledge`)
Set `ENABLE_KNOWLEDGE=true`. You may optionally pre-seed `INBOX_GUILD_ID` and `INBOX_CHANNEL_ID` (provide both or neither), or bind a private channel directly in Discord via `/inbox bind`.

| Command | Permissions | Usage |
| --- | --- | --- |
| `/inbox bind` | **Manage Server** or `OWNER_DISCORD_ID` | Bind the current private text channel as the guild's `#inbox` (requires `@everyone` cannot view it, and caller can view + read history). |
| `/inbox unbind` | **Manage Server** or `OWNER_DISCORD_ID` | Unbind the guild's `#inbox` channel. |
| `/inbox status` | **Manage Server** or `OWNER_DISCORD_ID` | Open the private UI v2 panel to view status and bind/unbind. |
| `/recall` | Private `#inbox` members (View + Read History) | Search indexed notes (`query` 1–120 chars) and open a private paginated UI v2 card (up to 5 live-verified hits). |

- **UI v2 Recall Card**: Displays note content, source channel, relative timestamp, retrieval mode (`lexical` / `semantic`), `◀`/`▶` pagination, `🔗` **Jump to Note** link, and `🧠` **Discuss** (when `ENABLE_AI=true`, opens a private modal to ask the default AI model about the selected note without exposing note text to any shared channel).
- **Offline Hybrid Search**: Ranks results using SQLite FTS5 + local word and character 3-gram sparse cosine similarity (no external API required).
- **Optional Local ONNX Semantic Search**: Install `pip install ".[embedding]"` (or Docker `--build-arg INSTALL_EMBEDDING=true`) and point `KNOWLEDGE_EMBEDDING_DIR` to a trusted local absolute directory containing `model.onnx` and `tokenizer.json` (CPU, max 256 tokens, never auto-downloads). Vectors are cached in SQLite; if inference fails, queries fall back automatically to offline lexical search with a footer notice.

#### 7. Optional Orca Dev Bridge (`dev_bridge`)
Set `DEV_BRIDGE_ENABLED=true` (must be literally `true`), `OWNER_DISCORD_ID`, and `DEV_WORKSPACE` (an absolute, non-symlink/junction directory path). Optionally set `ORCA_CLI_COMMAND` to the absolute path of the Orca CLI if it is not on `PATH` (`orca.exe` on Windows, `orca-ide` on Linux/macOS).

| Command | Permissions | Usage |
| --- | --- | --- |
| `/orca bind` | `OWNER_DISCORD_ID` only | Bind a strictly private text channel (explicit `@everyone` View Channel deny, and no other role or non-owner/non-bot member granted View Channel). |
| `/orca unbind` | `OWNER_DISCORD_ID` only | Remove the guild's Orca channel binding. |
| `/orca status` | `OWNER_DISCORD_ID` only | Open the private UI v2 panel to view status and bind/unbind. |
| `/dev` | `OWNER_DISCORD_ID` (DM or bound private channel) | No arguments. Runs read-only `worktree show` (5s timeout) and returns workspace state, archived status, and child count. |

Only timestamps, operation names, and status codes are logged to the SQLite `audit` table. The default Docker image does not include the Orca CLI.

---

## Quick Start

### Discord Bot Setup
1. Create an application and bot in the [Discord Developer Portal](https://discord.com/developers/applications).
2. Invite the bot with scopes `bot` and `applications.commands`, granting **View Channels**, **Send Messages**, **Embed Links**, **Connect**, and **Speak**.
3. Core music uses only **Guilds** and **Voice States** intents. If you enable `ENABLE_AI` or `ENABLE_KNOWLEDGE`, turn on **Message Content Intent** in the Developer Portal and grant **Read Message History**, **Send Messages in Threads**, **Manage Messages** (for pinning), **Manage Threads**, and **Attach Files** as needed.
4. Use Discord's server **Integrations** permissions to restrict who can run paid AI/image slash commands.

### Option A: Docker Compose (Recommended for NAS / Production)

```sh
cp .env.example .env
# Edit .env and set DISCORD_TOKEN (plus any optional M2 flags)
mkdir -p data media

# Validate config and build
docker compose config --quiet
docker compose build
docker compose run --rm --no-deps echobrain python -m echobrain --help

# Start in background
docker compose up -d
docker compose ps
```

To include optional local ONNX embeddings in the container:

```sh
docker compose build --build-arg INSTALL_EMBEDDING=true
```

### Option B: Local Setup with `uv` or `venv`

**Prerequisites**: Python 3.12 or 3.13 (3.12 recommended), FFmpeg (with `libopus`) and `ffprobe` on `PATH`, and Deno 2.6+ for YouTube playback.

#### Using `uv`

```sh
uv venv --python 3.12
uv pip install ".[test]"          # or "." for runtime only, ".[embedding]" for ONNX
cp .env.example .env              # Windows PowerShell: Copy-Item .env.example .env
```

#### Using standard `venv` + `pip`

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

#### Generate an Offline Demo Track & Run

Replace `GUILD_ID` with your Discord server's numeric ID. `--demo` runs offline without logging in or reading `.env`:

```sh
python -m echobrain --demo media/GUILD_ID/demo.wav
python -m echobrain
```

*(You can also run the installed `echobrain` entry point or `uv run echobrain`.)* Once global slash commands sync, join a voice channel and test with `/play source:demo`.

---

## Key Environment Variables & Safe Defaults

See [`.env.example`](.env.example) for the complete template. Environment variables always take precedence over `.env`. Never commit `.env`, `data/`, real credentials, or private server/user IDs to version control.

| Variable | Default | Description |
| --- | --- | --- |
| `DISCORD_TOKEN` | *(required)* | Discord bot token. |
| `DEFAULT_LOCALE` | `zh-TW` | Fallback locale (`zh-TW`, `en-US`, `ja`). |
| `DATA_DIR` | `data` | Directory for `echobrain.sqlite3` (auto-migrates to schema v6). |
| `MEDIA_DIR` | `media` | Root directory for per-guild local audio (`MEDIA_DIR/<GUILD_ID>/`). |
| `OWNER_DISCORD_ID` | *(empty)* | Numeric Discord user ID of the bot owner (required for `dotmail`, `dev_bridge`, `/orca`, and DM `/workspace`). |
| `ENABLE_AI` | `false` | Enables `/ai` channel bindings, `/workspace`, ✨ AI Mood, and `/recall` 🧠 Discuss. |
| `AI_MODEL` | *(empty; `.env.example` sets `Ollama`)* | Required when `ENABLE_AI=true` (app & Compose default to empty and refuse startup if unset). Choose `OpenAI`, `Gemini`, `Claude`, `DeepSeek`, or `Ollama`. |
| `ENABLE_IMAGE` | `false` | Enables `/image generate` and `/image edit` (requires `GEMINI_API_KEY` and `IMAGE_MODEL`). |
| `DOTMAIL_ENABLED` | `false` | Enables owner DM SMTP/IMAP mail bridge (`GPT_EMAIL`, `GPT_APP_PASSWORD`, `DOT_TARGET_EMAIL`, `DOT_SUBJECT`, `SMTP_HOST`, `IMAP_HOST`). |
| `DOTMAIL_AUTO_BIND` | `true` | Automatically start forwarding an unconfigured owner DM when mail is enabled. |
| `DOT_SUBJECT_OPTIONAL` | `false` | Allow any subject from the exact target address. |
| `DOTMAIL_POLL_SECONDS` | `20` | IMAP fallback interval in seconds (1–3600). |
| `ENABLE_KNOWLEDGE` | `false` | Enables `/inbox` bindings and `/recall` (`INBOX_GUILD_ID` + `INBOX_CHANNEL_ID` optional pair; optional `KNOWLEDGE_EMBEDDING_DIR`). |
| `DEV_BRIDGE_ENABLED` | `false` | Must be `true` to enable `/orca` and `/dev` (requires `OWNER_DISCORD_ID`, `DEV_WORKSPACE`; optional `ORCA_CLI_COMMAND`). |

---

## Offline Tests & Packaging

The test suite contains **203 offline tests** covering core music, SQLite v1–v6 migrations, Milestone 2 integrations, persistent channel bindings, and UI v2 panels. Tests use synthetic audio and mocked Discord/CDN responses with `pytest-socket` restricting network calls to loopback/local sockets:

```sh
python -m pytest -q
ruff check .
ruff format --check .
python -m pip wheel --no-deps . -w dist
```

---

## Known Limitations & NAS Deployment Notes

- **Architecture Compatibility**: Verify your Linux/NAS CPU architecture has both a compatible `denoland/deno:bin-2.6.0` image and a `dave-py` wheel for `nextcord[voice]==3.2.0`.
- **Container UID/GID & Permissions**: The container runs as UID/GID `10001:10001`. Ensure `./data` is writable and `./media` is readable by `10001:10001`.
- **SQLite File Locking & Backups**: Place `./data` on a local filesystem supporting file locks (avoid NFS/SMB for SQLite). Always stop the bot before backing up `data/echobrain.sqlite3`.
- **Plaintext Database**: Bindings, workspaces, reply versions, mail/alerts, private notes, vectors, and audit logs are stored in plaintext in SQLite. Restrict filesystem access to `data/` and backups.
- **Single Instance**: Run only one instance per database and mailbox (especially with `dotmail` enabled).
- **Ollama in Docker**: Inside a container, `127.0.0.1` refers to the container itself—point `OLLAMA_URL` to your host or Docker network address.
- **Tmpfs Sizing & Network**: `compose.yaml` mounts a 256 MiB `/tmp` tmpfs; enlarge it if serving many guilds simultaneously. No inbound ports are required, but outbound Discord HTTPS, Gateway, Voice UDP, and configured platform/AI/mail endpoints must be allowed.
- **Upgrading to Schema v6**: Stop and back up SQLite first, ensure Python's SQLite supports FTS5, and let startup automatically migrate `echobrain.sqlite3` to `user_version = 6` (existing languages, playlists, workspaces, and optional env inbox IDs are preserved). Re-run `/workspace` in the owner DM if upgrading from v0.1.
- **Platform Restrictions**: YouTube/Bilibili login gates, age/region locks, DRM, or upstream format changes can block streaming; fall back to local audio or `--demo` for verification.

---

## License

Released under the [MIT License](LICENSE).
