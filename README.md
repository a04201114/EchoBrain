# EchoBrain

🌐 **English** | [繁體中文](docs/README.zh-TW.md) | [日本語](docs/README.ja.md)

**EchoBrain** is an MIT-licensed, self-hosted Discord bot built with Python and Nextcord 3.2.0. It combines a native-embed Discord music player (with DAVE end-to-end encrypted voice and FFmpeg Opus) with five opt-in Milestone 2 productivity modules: multi-provider AI thread workspaces, Google Nano Banana image generation/editing, an owner-only SMTP/IMAP DM mail bridge, a private `#inbox` second brain with offline/ONNX `/recall`, and a read-only Orca dev bridge—all backed by SQLite and trilingual i18n (`zh-TW`, `en-US`, `ja`).

## Highlights

- **Secure by Default**: All five Milestone 2 modules (`ai`, `image`, `dotmail`, `knowledge`, `dev_bridge`) are disabled (`false`) out of the box. Hardened Docker Compose setup runs as non-root (`10001:10001`) with a read-only root filesystem, `cap_drop: [ALL]`, `no-new-privileges`, and zero inbound ports.
- **Native Discord Music Panel**: Interactive persistent embed controls for YouTube, Bilibili, and guild-isolated local audio over Nextcord 3.2.0's DAVE voice path.
- **Multi-AI Workspaces**: Opt-in Discord thread and owner DM workspaces powered by LiteLLM (`OpenAI`, `Gemini`, `Claude`, `DeepSeek`, `Ollama`) with streaming previews, version history, persona prompts, and Markdown export.
- **Google Nano Banana Imaging**: `/image generate` and `/image edit` via `google-genai` with aspect-ratio selection and 10-minute interactive iteration controls.
- **Owner DM Mail Bridge (`dotmail`)**: Explicit-consent SMTP/IMAP bridge for the bot owner's DM with one-off sends, toggleable auto-forwarding, and IMAP alert cards.
- **Private Second Brain (`knowledge`)**: Private `#inbox` auto-indexing with `/recall` powered by SQLite FTS5 + local sparse vectors, plus optional offline ONNX semantic embeddings.
- **Trilingual i18n (`lang`)**: Full UI and slash-command localization in Traditional Chinese (`zh-TW`), English (`en-US`), and Japanese (`ja`) with independent personal and server preferences.

---

## Feature Modules Overview

### Core Modules (Always Enabled)

#### 1. Music (`music`)
Plays audio over Nextcord 3.2.0 DAVE voice + FFmpeg Opus. Playlists and language preferences persist in SQLite; playback progress, queue, and history stay in memory.

| Command | Usage |
| --- | --- |
| `/play` | Enqueue a guild-local track name or a single HTTPS YouTube / Bilibili video URL. |
| `/search` | Search YouTube with a 1–120 character query and pick from an ephemeral menu (up to 10 results). |
| `/panel` | Post a new shared control panel in the current text channel (disables the previous panel). Use after restarts to recreate the panel. |
| `/playlist` | `list` playlists, `save` current track + queue, `load` sequentially, or `delete` a playlist (`name` required except for `list`; `delete` requires **Manage Server**). |
| `/leave` | Confirm privately to clear the queue, disconnect from voice, and release resources. |

- **Panel Controls (Row 1)**: `⏮` Previous, `⏯` Pause/Resume, `⏭` Skip, `🔁`/`🔂` Repeat (Off / One / All), `⏹` Stop & Clear (with confirmation).
- **Panel Controls (Row 2)**: `📜` Queue (ephemeral, 5 tracks/page, jump or remove), `🔀` Shuffle, `🔉`/`🔊` Volume (0–150% in 10% steps; restarts Opus encoding from the current position), `✨` AI Mood (when `ENABLE_AI=true`, suggests 1–5 tracks via the default AI model and previews YouTube results before adding).
- **Voice & Lifecycle Rules**: All music controls require being in the same voice channel as the bot. Panels refresh on state changes and every ~15 seconds; ephemeral menus expire after ~90 seconds. The bot disconnects automatically after ~2 minutes of idle time or when the last human listener leaves.
- **Supported Sources & Media Limits**:
  - **YouTube**: `watch`, `shorts`, and `youtu.be` URLs (requires Deno 2.6+ for `yt-dlp` EJS).
  - **Bilibili**: `BV` and `av` video URLs (multi-part `?p=` parameters and short links are rejected).
  - **Local Audio**: Direct files inside `MEDIA_DIR/<GUILD_ID>/` only. Filenames must use 1–64 ASCII alphanumeric, `_`, or `-` characters with lowercase `.wav`, `.mp3`, `.flac`, `.ogg`, `.opus`, or `.m4a`. Duplicate stems across formats, symlinks, hardlinks, empty files, and paths are rejected.
  - **Safety Limits**: Max 64 MiB and 900 seconds per track (verified via `ffprobe`). Online audio downloads to a per-playback temporary directory and is cleaned up on completion, skip, failure, or disconnect. Up to 12 playlists per guild (name 1–32 chars, max 96,000 bytes, no overwrite), 20 tracks per queue/playlist, and 30 tracks in history.

#### 2. Localization (`lang`)
| Command | Usage |
| --- | --- |
| `/lang` | Set `scope` (`personal` or `server`) and `language` (`zh-TW`, `en-US`, `ja`). `server` requires **Manage Server**. |

Shared panels use the server locale. Ephemeral interactions resolve in order: personal preference → server locale → `DEFAULT_LOCALE` (default `zh-TW`). Personal preferences follow the user across servers.

---

### Optional Milestone 2 Modules (Disabled by Default)

Enable only what you need via environment variables. All five flags default to `false`.

#### 3. Multi-AI Thread Workspaces (`ai`)
Set `ENABLE_AI=true` and `AI_MODEL` to one of the aliases below. Cloud models appear in menus only when their corresponding API key is set.

| Alias | Model Env Var (Default) | Connection / Key Env Var |
| --- | --- | --- |
| `OpenAI` | `OPENAI_MODEL` (`gpt-4o-mini`) | `OPENAI_API_KEY` |
| `Gemini` | `GEMINI_MODEL` (`gemini-2.5-flash`) | `GEMINI_API_KEY` |
| `Claude` | `CLAUDE_MODEL` (`claude-sonnet-4-5`) | `ANTHROPIC_API_KEY` |
| `DeepSeek` | `DEEPSEEK_MODEL` (`deepseek-chat`) | `DEEPSEEK_API_KEY` |
| `Ollama` | `OLLAMA_MODEL` (`llama3.2`) | `OLLAMA_URL` (`http://127.0.0.1:11434`) |

- **Command**: `/workspace` — runnable inside a thread by the thread creator or a member with **Manage Threads**, or in the bot's 1-on-1 DM by `OWNER_DISCORD_ID`.
- **Pinned Card Controls**: Switch model, edit system persona, export conversation as `conversation.md`, clear context (keeps Discord messages intact), or archive the workspace.
- **Reply Controls**: Retry with the same model, retry with another model, browse versions (`◀`/`▶`), and download the latest turn as Markdown. Estimated token counts are marked with `~` when a provider omits usage.
- **Privacy Notice**: Once enabled in a thread, messages from all members who can read and post in that thread are sent along with the persona and up to 20 recent turns to the selected model. Inform thread participants beforehand.

#### 4. Google Nano Banana Image Generation (`image`)
Set `ENABLE_IMAGE=true`, `GEMINI_API_KEY`, and `IMAGE_MODEL` (default `gemini-2.5-flash-image`).

| Command | Usage |
| --- | --- |
| `/image generate` | Generate image(s) from a `prompt` (1–1500 chars) and optional `ratio` (`1:1`, `16:9`, `9:16`, `4:3`, `3:4`). |
| `/image edit` | Edit an uploaded static `attachment` (PNG, JPEG, or WebP; max 8 MiB and 20 MP) with a `prompt` and optional `ratio`. |

Results are posted publicly in the guild channel (up to 4 images, max 8 MiB combined). For 10 minutes, the original requester can generate variants, rewrite the prompt, change aspect ratio, or open the original attachment URL.

#### 5. Owner DM Mail Bridge (`dotmail`)
Set `DOTMAIL_ENABLED=true`, `OWNER_DISCORD_ID`, `GPT_EMAIL`, `GPT_APP_PASSWORD` (app password), `DOT_TARGET_EMAIL`, `DOT_SUBJECT` (default `[Dot]`), `SMTP_HOST` (implicit TLS port 465), and `IMAP_HOST` (implicit TLS port 993).

**Auto-forwarding is OFF by default.** All operations are restricted to `OWNER_DISCORD_ID` in a 1-on-1 DM with the bot:

| Command / Trigger | Usage |
| --- | --- |
| `/dot` or `dot:<text>` | Send a one-off email (1–4000 chars). The `dot:` prefix is reserved and never forwarded to AI even when mail is disabled. |
| `/dotbind` | Check binding status and confirm within 90 seconds to bind/unbind DM auto-forwarding. |

- When bound, DM AI is paused and plain text/reply messages are forwarded automatically (ignoring attachments, blanks, bots, webhooks, system events, and command prefixes `/`, `／`, `!`, `.`, `?`). Binding persists in SQLite and resets if mail settings or owner change.
- Outbound SMTP is never auto-retried on ambiguous errors—check your Sent folder before resending.
- Inbound IMAP polls `INBOX` read-only every 60 seconds (up to 20 matching messages < 1 MiB per batch) for emails from `DOT_TARGET_EMAIL` whose subject starts with `DOT_SUBJECT` (with optional `Re:`). Alerts include **Quick Reply** (always sends to `DOT_TARGET_EMAIL`, ignoring `Reply-To`), **Mark Done**, and **Snooze 15m** buttons, with up to 3 DM delivery retries.

#### 6. Private Second Brain (`knowledge`)
Set `ENABLE_KNOWLEDGE=true`, `INBOX_GUILD_ID`, and `INBOX_CHANNEL_ID`.

| Command | Usage |
| --- | --- |
| `/recall` | Search indexed notes in the private inbox channel (`query` 1–120 chars) and return up to 5 ephemeral jump links. |

- The target channel must be a private text channel where `@everyone` cannot view it. New messages, edits, and deletions are indexed automatically while the bot is online.
- Only members with **View Channel** and **Read Message History** in that channel can run `/recall`. Each hit is verified against live Discord messages before display.
- **Offline Hybrid Search**: Ranks results using SQLite FTS5 + local word and character 3-gram sparse cosine similarity (no external API required).
- **Optional Local ONNX Semantic Search**: Install the `embedding` extra (`pip install ".[embedding]"` or Docker `--build-arg INSTALL_EMBEDDING=true`) and point `KNOWLEDGE_EMBEDDING_DIR` to a trusted local absolute directory containing `model.onnx` and `tokenizer.json` (CPU, max 256 tokens, never auto-downloads). Vectors are cached in SQLite; if inference fails, queries fall back to offline FTS5 + sparse search automatically.

#### 7. Optional Orca Dev Bridge (`dev_bridge`)
Set `DEV_BRIDGE_ENABLED=true`, `OWNER_DISCORD_ID`, and `DEV_WORKSPACE` (an absolute, non-symlink directory path). Optionally set `ORCA_CLI_COMMAND` to the absolute path of the Orca CLI if it is not on `PATH` (`orca.exe` on Windows, `orca-ide` on Linux/macOS).

| Command | Usage |
| --- | --- |
| `/dev` | Owner DM only, no arguments. Runs read-only `worktree show` (5s timeout) and returns workspace state, archived status, and child count. |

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

See [`.env.example`](.env.example) for the complete template. Environment variables always take precedence over `.env`. Never commit `.env`, `data/`, or credentials to version control.

| Variable | Default | Description |
| --- | --- | --- |
| `DISCORD_TOKEN` | *(required)* | Discord bot token. |
| `DEFAULT_LOCALE` | `zh-TW` | Fallback locale (`zh-TW`, `en-US`, `ja`). |
| `DATA_DIR` | `data` | Directory for `echobrain.sqlite3` (auto-migrates to schema v3). |
| `MEDIA_DIR` | `media` | Root directory for per-guild local audio (`MEDIA_DIR/<GUILD_ID>/`). |
| `OWNER_DISCORD_ID` | *(empty)* | Numeric Discord user ID of the bot owner (required for `dotmail`, `dev_bridge`, and DM `/workspace`). |
| `ENABLE_AI` | `false` | Enables AI thread/DM workspaces and ✨ AI Mood music picks. |
| `AI_MODEL` | `Ollama` | Default AI provider alias (`OpenAI`, `Gemini`, `Claude`, `DeepSeek`, `Ollama`). |
| `ENABLE_IMAGE` | `false` | Enables `/image generate` and `/image edit` (requires `GEMINI_API_KEY` and `IMAGE_MODEL`). |
| `DOTMAIL_ENABLED` | `false` | Enables owner DM SMTP/IMAP mail bridge (`GPT_EMAIL`, `GPT_APP_PASSWORD`, `DOT_TARGET_EMAIL`, `DOT_SUBJECT`, `SMTP_HOST`, `IMAP_HOST`). |
| `ENABLE_KNOWLEDGE` | `false` | Enables private `#inbox` indexing and `/recall` (requires `INBOX_GUILD_ID`, `INBOX_CHANNEL_ID`; optional `KNOWLEDGE_EMBEDDING_DIR`). |
| `DEV_BRIDGE_ENABLED` | `false` | Enables owner DM `/dev` read-only Orca check (requires `DEV_WORKSPACE`; optional `ORCA_CLI_COMMAND`). |

---

## Offline Tests & Packaging

Tests use synthetic audio and mocked Discord/CDN responses with `pytest-socket` restricting network calls to loopback/local sockets:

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
- **Plaintext Database**: Workspaces, reply versions, mail/alerts, private notes, vectors, and audit logs are stored in plaintext in SQLite. Restrict filesystem access to `data/` and backups.
- **Single Instance**: Run only one instance per database and mailbox (especially with `dotmail` enabled).
- **Ollama in Docker**: Inside a container, `127.0.0.1` refers to the container itself—point `OLLAMA_URL` to your host or Docker network address.
- **Tmpfs Sizing & Network**: `compose.yaml` mounts a 256 MiB `/tmp` tmpfs; enlarge it if serving many guilds simultaneously. No inbound ports are required, but outbound Discord HTTPS, Gateway, Voice UDP, and configured platform/AI/mail endpoints must be allowed.
- **Upgrading from Earlier Versions**: Stop and back up SQLite first, ensure Python's SQLite supports FTS5, and re-run `/workspace` in the owner DM after upgrading to resume DM AI replies.
- **Platform Restrictions**: YouTube/Bilibili login gates, age/region locks, DRM, or upstream format changes can block streaming; fall back to local audio or `--demo` for verification.

---

## License

Released under the [MIT License](LICENSE).
