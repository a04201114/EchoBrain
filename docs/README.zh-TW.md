# EchoBrain

🌐 [English](../README.md) | **繁體中文** | [日本語](README.ja.md)

**EchoBrain** 是一款以 MIT 授權、採 Python 與 Nextcord 3.2.0 打造的自架 Discord 機器人。核心提供原生 Embed 互動面板音樂播放（DAVE 端對端加密語音路徑 + FFmpeg Opus），並內建五項預設停用的 Milestone 2 選配模組：多供應商 AI 討論串工作區、Google Nano Banana 圖片生成與編輯、僅限擁有者的 SMTP/IMAP 私訊郵件橋接、私有 `#inbox` 第二大腦與 `/recall` 檢索、以及唯讀 Orca 開發狀態橋接；資料保存於 SQLite，完整支援繁體中文、English、日本語三語系。

## 核心亮點

- **安全優先預設**：五項 Milestone 2 模組（`ai`、`image`、`dotmail`、`knowledge`、`dev_bridge`）預設全數停用（`false`）。強化版 Docker Compose 以非 root（`10001:10001`）、唯讀根檔案系統、`cap_drop: [ALL]`、`no-new-privileges` 執行，無須開放任何入站連接埠。
- **原生 Discord 音樂面板**：支援 YouTube、Bilibili 與伺服器隔離的本機音訊，透過 Nextcord 3.2.0 的 DAVE 語音路徑播放。
- **多 AI 討論串工作區**：透過 LiteLLM 整合 `OpenAI`、`Gemini`、`Claude`、`DeepSeek`、`Ollama`，支援串流預覽、多版本切換、人設提示詞與 Markdown 匯出。
- **Google Nano Banana 圖片生成**：以 `google-genai` 實作 `/image generate` 與 `/image edit`，支援五種比例與 10 分鐘互動重繪控制。
- **擁有者私訊郵件橋接（`dotmail`）**：採明確同意機制的 SMTP/IMAP 雙向橋接，支援單次寄信、可切換的私訊自動轉寄與 IMAP 提醒卡片。
- **私有第二大腦（`knowledge`）**：自動索引私有 `#inbox` 頻道，以 SQLite FTS5 + 本機稀疏向量提供離線 `/recall` 檢索，並可選配本機 ONNX 語意向量。
- **三語系 i18n（`lang`）**：指令名稱、參數與介面完整支援 `zh-TW`、`en-US`、`ja`，個人與伺服器語系獨立設定。

---

## 功能模組總覽

### 核心模組（預設啟用）

#### 1. 音樂播放（`music`）
採用 Nextcord 3.2.0 DAVE 語音路徑與 FFmpeg Opus。歌單與語系偏好保存在 SQLite；播放進度、候播佇列與播放歷史僅留在記憶體。

| 指令 | 用法 |
| --- | --- |
| `/play` | 加入本機音檔名稱，或單支 YouTube / Bilibili HTTPS 影片網址。 |
| `/search` | 以 1–120 字關鍵字搜尋 YouTube，從私人選單挑選後加入（最多顯示 10 筆）。 |
| `/panel` | 在目前文字頻道建立新的共用控制面板並停用舊面板。重啟後可用此指令重建。 |
| `/playlist` | `list` 列出、`save` 儲存目前曲目與佇列、`load` 依序加入、`delete` 刪除（除 `list` 外皆需填 `name`；`delete` 需「管理伺服器」權限）。 |
| `/leave` | 私人確認後清空佇列、離開語音頻道並釋放資源。 |

- **面板第一列**：`⏮` 上一首、`⏯` 暫停/繼續、`⏭` 跳曲、`🔁`/`🔂` 循環（關 / 單曲 / 全部）、`⏹` 停止並清空（需確認）。
- **面板第二列**：`📜` 檢視佇列（私人介面、每頁 5 首、可跳播或移除）、`🔀` 隨機播放、`🔉`/`🔊` 音量調整（0–150%，每次 10%；會從當前位置重新啟動 Opus 編碼，可能短暫中斷）、`✨` AI 氛圍選歌（啟用 `ENABLE_AI=true` 時，將偏好送至預設模型推薦 1–5 首並以 YouTube 預覽後加入）。
- **操作與生命週期**：音樂操作限同語音頻道成員。面板隨狀態變更與約每 15 秒更新；私人互動逾時約 90 秒。播放結束後閒置約 2 分鐘，或最後一位真人聽眾離開時自動斷線。
- **來源與媒體邊界**：
  - **YouTube**：支援 `watch`、`shorts`、`youtu.be`（需安裝 Deno 2.6+ 供 `yt-dlp` EJS 使用）。
  - **Bilibili**：支援 `BV`、`av` 影片網址（拒絕分 P 參數與短網址）。
  - **本機音訊**：僅讀取 `MEDIA_DIR/<GUILD_ID>/` 直屬檔案；主檔名限 1–64 個 ASCII 英數字、`_`、`-`，副檔名限小寫 `.wav`、`.mp3`、`.flac`、`.ogg`、`.opus`、`.m4a`。拒絕同名多格式、符號連結、硬連結、空檔與路徑字元。
  - **容量與數量限制**：單曲上限 64 MiB、900 秒（經 `ffprobe` 驗證）。線上音訊下載至單次播放暫存目錄，結束、跳曲、失敗或離線時即清理。每伺服器最多 12 份歌單（名稱 1–32 字、上限 96,000 bytes、不可覆蓋），佇列與每份歌單各限 20 首，歷史紀錄最多 30 首。

#### 2. 多語言設定（`lang`）
| 指令 | 用法 |
| --- | --- |
| `/lang` | 設定 `scope`（`personal` 或 `server`）與 `language`（`zh-TW`、`en-US`、`ja`）。設定 `server` 需「管理伺服器」權限。 |

共用面板採用伺服器語系；私人互動依序採用個人偏好 → 伺服器設定 → `DEFAULT_LOCALE`（預設 `zh-TW`）。個人語系會隨使用者跨伺服器套用。

---

### Milestone 2 選配模組（預設全數停用）

五項開關預設皆為 `false`，可依需求於環境變數個別開啟。

#### 3. 多 AI 討論串工作區（`ai`）
設定 `ENABLE_AI=true` 並將 `AI_MODEL` 設為下表別名之一。雲端供應商僅於對應金鑰存在時出現在選單中。

| 別名 | 模型環境變數（預設值） | 連線 / 金鑰環境變數 |
| --- | --- | --- |
| `OpenAI` | `OPENAI_MODEL`（`gpt-4o-mini`） | `OPENAI_API_KEY` |
| `Gemini` | `GEMINI_MODEL`（`gemini-2.5-flash`） | `GEMINI_API_KEY` |
| `Claude` | `CLAUDE_MODEL`（`claude-sonnet-4-5`） | `ANTHROPIC_API_KEY` |
| `DeepSeek` | `DEEPSEEK_MODEL`（`deepseek-chat`） | `DEEPSEEK_API_KEY` |
| `Ollama` | `OLLAMA_MODEL`（`llama3.2`） | `OLLAMA_URL`（`http://127.0.0.1:11434`） |

- **指令**：`/workspace` — 討論串建立者或具備「管理討論串」權限者可在串內啟用；`OWNER_DISCORD_ID` 亦可在機器人一對一私訊開啟獨立工作區。
- **置頂卡控制**：切換模型、編輯系統人設、匯出完整對話（`conversation.md`）、清除上下文（不刪除 Discord 訊息）、封存工作區。
- **回覆控制**：同模型重答、換模型重答、版本切換（`◀`/`▶`）、下載最新一輪 Markdown。供應商未回傳用量時，估計 token 數標示為 `~`。
- **隱私提醒**：討論串啟用工作區後，串內所有可發言且可讀取歷史的成員訊息，皆會連同人設與最近 20 輪上下文傳送至所選模型，請事先告知成員。

#### 4. Google Nano Banana 圖片生成與編輯（`image`）
設定 `ENABLE_IMAGE=true`、`GEMINI_API_KEY` 與 `IMAGE_MODEL`（預設 `gemini-2.5-flash-image`）。

| 指令 | 用法 |
| --- | --- |
| `/image generate` | 依 `prompt`（1–1500 字）與選填 `ratio`（`1:1`、`16:9`、`9:16`、`4:3`、`3:4`）生成圖片。 |
| `/image edit` | 上傳靜態 `attachment`（PNG、JPEG、WebP；上限 8 MiB、2,000 萬像素）搭配 `prompt` 與選填 `ratio` 進行編輯。 |

結果會公開顯示於伺服器頻道（最多 4 張，合計上限 8 MiB）。原操作人可於 10 分鐘內再次生成、修改提示詞、更換比例或開啟原圖連結。

#### 5. 擁有者私訊郵件橋接（`dotmail`）
設定 `DOTMAIL_ENABLED=true`、`OWNER_DISCORD_ID`、`GPT_EMAIL`、`GPT_APP_PASSWORD`（應用程式密碼）、`DOT_TARGET_EMAIL`、`DOT_SUBJECT`（預設 `[Dot]`）、`SMTP_HOST`（隱式 TLS 465）與 `IMAP_HOST`（隱式 TLS 993）。

**預設不自動寄信。** 所有功能僅限 `OWNER_DISCORD_ID` 在機器人一對一私訊中使用：

| 指令 / 觸發方式 | 用法 |
| --- | --- |
| `/dot` 或 `dot:<內容>` | 單次寄信（1–4000 字）。`dot:` 為保留前綴，即使停用郵件也不會轉送 AI。 |
| `/dotbind` | 檢視目前綁定狀態，並於 90 秒內確認啟用或解除私訊自動轉寄。 |

- 綁定啟用後，私訊 AI 會暫停，一般文字與回覆將自動寄至指定信箱（忽略附件、空白、機器人、Webhook、系統事件與 `/`、`／`、`!`、`.`、`?` 開頭的指令）。綁定保存在 SQLite，若更改擁有者或信箱設定並重啟則須重新確認。
- SMTP 寄送結果不明時不會自動重寄，請先檢查寄件備份。
- 每 60 秒唯讀輪詢 `INBOX`（每批最多 20 封、< 1 MiB），僅轉送寄件者符合 `DOT_TARGET_EMAIL` 且主旨以 `DOT_SUBJECT`（可含 `Re:`）開頭的郵件。提醒卡片提供**快速回覆**（固定寄往設定地址，忽略 `Reply-To`）、**標記完成**與**延後 15 分鐘**，私訊投遞失敗最多重試 3 次。

#### 6. 第二大腦私有收件匣（`knowledge`）
設定 `ENABLE_KNOWLEDGE=true`、`INBOX_GUILD_ID` 與 `INBOX_CHANNEL_ID`。

| 指令 | 用法 |
| --- | --- |
| `/recall` | 檢索私有收件匣筆記（`query` 1–120 字），私下回傳最多 5 筆原文跳轉連結。 |

- 目標頻道須為禁止 `@everyone` 檢視的私有文字頻道；上線期間自動索引新訊息、編輯與刪除。
- 僅限在該頻道具備「檢視頻道」與「讀取訊息歷史」權限的成員使用 `/recall`，回傳前會向 Discord 即時核對原訊息是否仍存在且內容一致。
- **離線混合檢索**：結合 SQLite FTS5 與本機詞彙、字元三元組稀疏向量餘弦相似度，無須外部模型或 API。
- **選配本機 ONNX 語意檢索**：安裝 `.[embedding]`（或 Docker 建置參數 `--build-arg INSTALL_EMBEDDING=true`），將 `KNOWLEDGE_EMBEDDING_DIR` 指向管理員備妥的可信本機絕對目錄（內含 `model.onnx` 與 `tokenizer.json`，CPU 推論、最多 256 tokens、不自動下載）。向量快取於 SQLite，若推論失敗會自動降級回離線檢索並提示。

#### 7. 選配 Orca 開發狀態橋接（`dev_bridge`）
設定 `DEV_BRIDGE_ENABLED=true`、`OWNER_DISCORD_ID` 與 `DEV_WORKSPACE`（絕對目錄路徑，不可為符號連結或 junction）；若 Orca CLI 不在 `PATH` 中可另設 `ORCA_CLI_COMMAND`（Windows 為 `orca.exe`，Linux/macOS 為 `orca-ide`）。

| 指令 | 用法 |
| --- | --- |
| `/dev` | 僅限擁有者私訊、無參數。執行唯讀本機 `worktree show`（逾時 5 秒），僅回傳工作區狀態、封存狀態與子項數。 |

SQLite `audit` 表僅記錄時間、操作名稱與結果代碼。預設 Docker 映像不包含 Orca CLI。

---

## 快速開始（Quick Start）

### Discord 機器人建立與權限
1. 至 [Discord Developer Portal](https://discord.com/developers/applications) 建立應用程式與 Bot。
2. 以 `bot`、`applications.commands` 範圍邀請至伺服器，授予**檢視頻道、傳送訊息、嵌入連結、連接、說話**權限。
3. 核心音樂僅使用 **Guilds** 與 **Voice States** intents。若啟用 `ENABLE_AI` 或 `ENABLE_KNOWLEDGE`，請在 Developer Portal 開啟 **Message Content Intent**，並依功能需求授予**讀取訊息歷史、在討論串發言、管理訊息（置頂）、管理討論串、附加檔案**權限。
4. 建議透過伺服器的「整合（Integrations）」指令權限限制可呼叫付費 AI / 圖片指令的角色。

### 方式一：Docker Compose（NAS / 正式部署建議）

```sh
cp .env.example .env
# 編輯 .env 填入 DISCORD_TOKEN 與需要的選配開關
mkdir -p data media

# 驗證設定並建置映像
docker compose config --quiet
docker compose build
docker compose run --rm --no-deps echobrain python -m echobrain --help

# 背景啟動
docker compose up -d
docker compose ps
```

若需在容器內啟用選配的本機 ONNX 語意檢索：

```sh
docker compose build --build-arg INSTALL_EMBEDDING=true
```

### 方式二：本機啟動（`uv` 或 `venv`）

**環境需求**：Python 3.12 或 3.13（建議 3.12）、含 `libopus` 的 FFmpeg 與 `ffprobe`（已加入 `PATH`），播放 YouTube 另需 Deno 2.6 以上版本。

#### 使用 `uv`

```sh
uv venv --python 3.12
uv pip install ".[test]"          # 僅執行可改用 "."；需 ONNX 語意檢索用 ".[embedding]"
cp .env.example .env              # Windows PowerShell: Copy-Item .env.example .env
```

#### 使用標準 `venv` + `pip`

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

#### 產生離線測試音檔並啟動

將下方 `GUILD_ID` 換為伺服器的數字 ID。`--demo` 會於離線狀態產生 8 秒合成 WAV，不登入也不讀取 `.env`：

```sh
python -m echobrain --demo media/GUILD_ID/demo.wav
python -m echobrain
```

*（亦可使用安裝後的 `echobrain` 指令或 `uv run echobrain`。）* 待全域指令同步後加入語音頻道，輸入 `/play source:demo` 即可驗證。

---

## 關鍵環境變數與安全預設

完整範本請參閱 [`.env.example`](../.env.example)。系統環境變數優先於 `.env`；切勿將 `.env`、`data/` 或任何金鑰提交至版本庫。

| 變數名稱 | 預設值 | 說明 |
| --- | --- | --- |
| `DISCORD_TOKEN` | *（必填）* | Discord 機器人權杖。 |
| `DEFAULT_LOCALE` | `zh-TW` | 預設語系（`zh-TW`、`en-US`、`ja`）。 |
| `DATA_DIR` | `data` | SQLite 資料庫目錄（`echobrain.sqlite3`，啟動自動遷移至 v3）。 |
| `MEDIA_DIR` | `media` | 各伺服器本機音檔根目錄（`MEDIA_DIR/<GUILD_ID>/`）。 |
| `OWNER_DISCORD_ID` | *（空）* | 機器人擁有者的 Discord 數字 ID（`dotmail`、`dev_bridge`、私訊 `/workspace` 必填）。 |
| `ENABLE_AI` | `false` | 啟用 AI 工作區與 ✨ AI 氛圍選歌。 |
| `AI_MODEL` | `Ollama` | 預設 AI 別名（`OpenAI`、`Gemini`、`Claude`、`DeepSeek`、`Ollama`）。 |
| `ENABLE_IMAGE` | `false` | 啟用 `/image generate` 與 `/image edit`（需 `GEMINI_API_KEY`、`IMAGE_MODEL`）。 |
| `DOTMAIL_ENABLED` | `false` | 啟用擁有者私訊 SMTP/IMAP 郵件橋接（`GPT_EMAIL`、`GPT_APP_PASSWORD`、`DOT_TARGET_EMAIL`、`DOT_SUBJECT`、`SMTP_HOST`、`IMAP_HOST`）。 |
| `ENABLE_KNOWLEDGE` | `false` | 啟用私有 `#inbox` 索引與 `/recall`（需 `INBOX_GUILD_ID`、`INBOX_CHANNEL_ID`；選填 `KNOWLEDGE_EMBEDDING_DIR`）。 |
| `DEV_BRIDGE_ENABLED` | `false` | 啟用擁有者私訊 `/dev` 唯讀查詢（需 `DEV_WORKSPACE`；選填 `ORCA_CLI_COMMAND`）。 |

---

## 離線測試與封裝

測試使用合成音檔與模擬 Discord / CDN 回應，並由 `pytest-socket` 限制連線於 loopback 與本機 socket：

```sh
python -m pytest -q
ruff check .
ruff format --check .
python -m pip wheel --no-deps . -w dist
```

---

## 已知限制與 NAS 實測注意事項

- **CPU 架構相容性**：請確認 Linux / NAS 主機架構具備相容的 `denoland/deno:bin-2.6.0` 映像與 `dave-py` wheel（`nextcord[voice]==3.2.0` 強制驗證 DAVE 支援）。
- **容器 UID/GID 權限**：容器以 UID/GID `10001:10001` 執行，請確保該身份對 `./data` 具備寫入權限、對 `./media` 具備讀取權限。
- **SQLite 檔案鎖與備份**：`./data` 應放在支援 POSIX 檔案鎖的本機磁碟（避免直接掛載 NFS/SMB）。備份 `data/echobrain.sqlite3` 前請先停機。
- **明文資料保護**：SQLite 以明文保存工作區對話、各版回覆、郵件提醒、私有筆記、向量與稽核紀錄，請嚴格限制 `data/` 目錄與備份檔的存取權限。
- **單一執行個體**：同一資料庫與信箱請僅執行一個執行個體（特別是啟用 `dotmail` 時）。
- **Docker 內的 Ollama**：容器內的 `127.0.0.1` 指向容器自身，請將 `OLLAMA_URL` 改為宿主機或 Docker 網路位址。
- **暫存空間與對外連線**：`compose.yaml` 預設掛載 256 MiB 的 `/tmp` tmpfs，多伺服器同時播放時請依需求調大。無需開放入站埠，但須允許 Discord HTTPS、Gateway、語音 UDP 與所選平台 / AI / 郵件服務的對外連線。
- **從舊版升級**：升級前請先停機備份資料庫，並確認 Python 的 SQLite 支援 FTS5；升級後須在擁有者私訊重新執行 `/workspace` 才會恢復私訊 AI 回覆。
- **平台播放限制**：YouTube / Bilibili 若遇登入要求、年齡／區域限制、DRM 或來源格式異動可能無法播放，可改用本機音檔或 `--demo` 驗證。

---

## 授權條款

本專案採用 [MIT License](../LICENSE) 授權。
