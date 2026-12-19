# EchoBrain

🌐 [English](../README.md) | **繁體中文** | [日本語](README.ja.md)

**EchoBrain** 是一款以 MIT 授權、採 Python 與 Nextcord 3.2.0 打造的自架 Discord 機器人。核心提供原生 Embed 互動面板音樂播放（DAVE 端對端加密語音路徑 + FFmpeg Opus），並內建五項預設停用的 Milestone 2 選配模組：多供應商 AI 綁定頻道與討論串工作區、Google Nano Banana 圖片生成與編輯、僅限擁有者的 SMTP/IMAP 私訊郵件橋接、私有 `#inbox` 第二大腦與 `/recall` 檢索、以及唯讀 Orca 開發狀態橋接；資料保存於 SQLite（Schema v6），支援指令內持久化頻道綁定、私人互動 UI v2 面板，並完整支援繁體中文、English、日本語三語系。

## 核心亮點

- **安全優先預設**：五項 Milestone 2 模組（`ai`、`image`、`dotmail`、`knowledge`、`dev_bridge`）預設全數停用（`false`）。強化版 Docker Compose 以非 root（`10001:10001`）、唯讀根檔案系統、`cap_drop: [ALL]`、`no-new-privileges` 執行，無須開放任何入站連接埠。
- **Discord 指令內持久化綁定（SQLite v6）**：直接透過 `/music`、`/ai`、`/inbox`、`/orca`（`bind | unbind | status`）在 Discord 內管理頻道綁定，跨模組衝突自動防護並提供私人設定面板（`dotmail` 維持僅限擁有者私訊的 `/dotbind`）。
- **私人互動 UI v2**：為 `/lang`、各模組綁定狀態面板與 `/recall` 分頁卡片（支援 `🧠` 私密 AI 討論）提供操作人綁定的私人互動介面，並全面升級音樂、AI 與郵件卡片操作按鈕。
- **原生 Discord 音樂面板**：支援 YouTube、Bilibili 與伺服器隔離的本機音訊，透過 Nextcord 3.2.0 的 DAVE 語音路徑播放。
- **多 AI 工作區與綁定頻道**：透過 LiteLLM 整合 `OpenAI`、`Gemini`、`Claude`、`DeepSeek`、`Ollama`，支援討論串／擁有者私訊 `/workspace` 或共享 `/ai bind` 頻道。
- **Google Nano Banana 圖片生成**：以 `google-genai` 實作 `/image generate` 與 `/image edit`，支援五種比例與 10 分鐘互動重繪控制。
- **擁有者私訊郵件橋接（`dotmail`）** 將一般私訊寄至固定信箱，回信以聊天訊息顯示，可用 `/dotbind` 暫停或恢復。
- **私有第二大腦（`knowledge`）**：自動索引私有 `#inbox` 頻道，以 SQLite FTS5 + 本機稀疏向量（及選配本機 ONNX 語意向量）提供分頁 `/recall` 檢索。
- **三語系 i18n（`lang`）**：指令名稱、參數與介面完整支援 `zh-TW`、`en-US`、`ja`。

---

## 功能模組與指令總覽

### 核心模組（預設啟用）

#### 1. 音樂播放（`music`）
採用 Nextcord 3.2.0 DAVE 語音路徑與 FFmpeg Opus。歌單、頻道綁定與語系偏好保存在 SQLite；播放進度、候播佇列與播放歷史僅留在記憶體。

| 指令 | 權限需求 | 用法 |
| --- | --- | --- |
| `/music bind [voice_channel]` | **管理伺服器** | 將音樂指令綁定至目前文字頻道（可選填指定單一語音頻道）。 |
| `/music unbind` | **管理伺服器** | 解除本伺服器的音樂頻道綁定。 |
| `/music status` | **管理伺服器** | 開啟私人 UI v2 面板，檢視狀態、綁定／解綁、切換指定語音頻道或改為不限語音頻道。 |
| `/play` | 同語音頻道 | 加入本機音檔名稱，或單支 YouTube / Bilibili HTTPS 影片網址。 |
| `/search` | 同語音頻道 | 以 1–120 字關鍵字搜尋 YouTube，從私人選單挑選後加入（最多 10 筆）。 |
| `/panel` | 同語音頻道 | 在目前文字頻道建立新的共用控制面板並停用舊面板。重啟後可用此指令重建。 |
| `/playlist` | 同語音頻道（`delete` 需**管理伺服器**） | `list` 列出、`save` 儲存目前曲目與佇列、`load` 依序加入、`delete` 刪除（除 `list` 外皆需填 `name`）。 |
| `/leave` | 同語音頻道 | 透過私人警告卡片確認後清空佇列、離開語音頻道並釋放資源。 |

- **面板第一列**：`⏮` 上一首、`⏯` 暫停/繼續、`⏭` 跳曲、`🔁`/`🔂` 循環（關 / 單曲 / 全部）、`⏹` 停止並清空（需確認）。
- **面板第二列**：`📜` 檢視佇列（私人介面、每頁 5 首、可跳播或移除）、`🔀` 隨機播放、`🔉`/`🔊` 音量調整（0–150%，每次 10%；會從當前位置重新啟動 Opus 編碼，可能短暫中斷）、`✨` AI 氛圍選歌（啟用 `ENABLE_AI=true` 時，將偏好送至預設模型推薦 1–5 首並以 YouTube 預覽後加入）。
- **操作與生命週期**：音樂操作限同語音頻道成員（若已設定 `/music bind` 則同時限定於綁定的文字／語音頻道）。面板隨狀態變更與約每 15 秒更新；私人互動逾時約 90 秒。播放結束後閒置約 2 分鐘，或最後一位真人聽眾離開時自動斷線。
- **來源與媒體邊界**：
  - **YouTube**：支援 `watch`、`shorts`、`youtu.be`（需安裝 Deno 2.6+ 供 `yt-dlp` EJS 使用）。
  - **Bilibili**：支援 `BV`、`av` 影片網址（拒絕分 P 參數與短網址）。
  - **本機音訊**：僅讀取 `MEDIA_DIR/<GUILD_ID>/` 直屬檔案；主檔名限 1–64 個 ASCII 英數字、`_`、`-`，副檔名限小寫 `.wav`、`.mp3`、`.flac`、`.ogg`、`.opus`、`.m4a`。拒絕同名多格式、符號連結、硬連結、空檔與路徑字元。
  - **容量與數量限制**：單曲上限 64 MiB、900 秒（經 `ffprobe` 驗證）。線上音訊下載至單次播放暫存目錄，結束、跳曲、失敗或離線時即清理。每伺服器最多 12 份歌單（名稱 1–32 字、上限 96,000 bytes、不可覆蓋），佇列與每份歌單各限 20 首，歷史紀錄最多 30 首。

#### 2. 多語言設定（`lang`）

| 指令 | 權限需求 | 用法 |
| --- | --- | --- |
| `/lang [scope] [language]` | `personal`：所有人；`server`：**管理伺服器** | 不帶參數直接開啟私人 UI v2 語言設定面板；或同時傳入 `scope`（`personal` / `server`）與 `language`（`zh-TW`、`en-US`、`ja`）立即套用。 |

共用面板採用伺服器語系；私人互動依序採用個人偏好 → 伺服器設定 → `DEFAULT_LOCALE`（預設 `zh-TW`）。個人語系會隨使用者跨伺服器套用。

---

### Milestone 2 選配模組（預設全數停用）

五項開關預設皆為 `false`，可依需求於環境變數個別開啟。

#### 3. 多 AI 綁定頻道與討論串工作區（`ai`）
設定 `ENABLE_AI=true` 並將 `AI_MODEL` 設為下表別名之一。雲端供應商僅於對應金鑰存在時出現在選單中。

| 別名 | 模型環境變數（預設值） | 連線 / 金鑰環境變數 |
| --- | --- | --- |
| `OpenAI` | `OPENAI_MODEL`（`gpt-4o-mini`） | `OPENAI_API_KEY` |
| `Gemini` | `GEMINI_MODEL`（`gemini-2.5-flash`） | `GEMINI_API_KEY` |
| `Claude` | `CLAUDE_MODEL`（`claude-sonnet-4-5`） | `ANTHROPIC_API_KEY` |
| `DeepSeek` | `DEEPSEEK_MODEL`（`deepseek-chat`） | `DEEPSEEK_API_KEY` |
| `Ollama` | `OLLAMA_MODEL`（`llama3.2`） | `OLLAMA_URL`（`http://127.0.0.1:11434`） |

| 指令 | 權限需求 | 用法 |
| --- | --- | --- |
| `/ai bind [model] [persona] [auto_chat]` | **管理伺服器**或 `OWNER_DISCORD_ID`（須具頻道讀寫權限） | 將目前文字頻道或討論串綁定為共享 AI 頻道。`persona` 上限 1000 字；`auto_chat` 預設 `false`。 |
| `/ai unbind` | **管理伺服器**或 `OWNER_DISCORD_ID` | 解除目前頻道／討論串的共享 AI 綁定。 |
| `/ai status` | **管理伺服器**或 `OWNER_DISCORD_ID` | 開啟私人 UI v2 面板，管理綁定、切換模型、編輯人設（`🎭`）或切換 `🤖` 自動回覆。 |
| `/workspace` | 討論串建立者／**管理討論串**，或 `OWNER_DISCORD_ID` 私訊 | 在討論串或擁有者私訊開啟 AI 工作區並置頂控制卡（`🎭` 人設、`📤` 匯出 `conversation.md`、`🧹` 清除上下文、`📦` 封存）。 |

- **討論串可見範圍提醒（`/workspace`）**：`/workspace` 支援一般（公開或私有）討論串與擁有者私訊。在伺服器討論串內，所有具備該串讀取與發言權限的成員送出的訊息皆可能送往模型，且回覆留在原串；若僅希望本人可見，請在私有討論串或私訊中使用。
- **⚠️ `auto_chat` 公開回覆提醒**：當綁定頻道或討論串開啟 `auto_chat=true` 時，**該頻道內任何具備讀取與發言權限的成員送出一般訊息或回覆，都會觸發 AI 公開回覆**，並連同人設與最近 20 輪共享上下文傳送至所選模型。請務必事先告知成員。共享頻道回覆上的操作按鈕（`🔄` 重答、`◀`/`▶` 版本切換、`📋` 下載 Markdown、換模型）僅限**管理伺服器**或 `OWNER_DISCORD_ID` 使用。
- **工作區與共享頻道隔離**：同一討論串不可同時啟用個人 `/workspace` 與 `/ai bind`，且兩者對話紀錄彼此獨立保存（`turn.shared`）。供應商未回傳用量時，估計 token 數標示為 `~`。

#### 4. Google Nano Banana 圖片生成與編輯（`image`）
設定 `ENABLE_IMAGE=true`、`GEMINI_API_KEY` 與 `IMAGE_MODEL`（預設 `gemini-2.5-flash-image`）。

| 指令 | 權限需求 | 用法 |
| --- | --- | --- |
| `/image generate` | 伺服器文字頻道 | 依 `prompt`（1–1500 字）與選填 `ratio`（`1:1`、`16:9`、`9:16`、`4:3`、`3:4`）生成圖片。 |
| `/image edit` | 伺服器文字頻道 | 上傳靜態 `attachment`（PNG、JPEG、WebP；上限 8 MiB、2,000 萬像素）搭配 `prompt` 與選填 `ratio` 編輯圖片。 |

結果公開顯示於伺服器頻道（最多 4 張，合計上限 8 MiB）。原操作人可於 10 分鐘內再次生成、修改提示詞、更換比例或開啟原圖連結。

#### 5. 擁有者私訊郵件橋接（`dotmail`）
設定 `DOTMAIL_ENABLED=true`、`OWNER_DISCORD_ID`、`GPT_EMAIL`、`GPT_APP_PASSWORD`（應用程式密碼）、`DOT_TARGET_EMAIL`、`DOT_SUBJECT`（預設 `[Dot]`）、`SMTP_HOST`（隱式 TLS 465）與 `IMAP_HOST`（隱式 TLS 993）。

**啟用模組後，第一則一般私訊就可能寄出。** `DOTMAIL_AUTO_BIND=true`（預設）時，若尚未選擇模式，`OWNER_DISCORD_ID` 與機器人一對一私訊的第一則文字或 Reply 會綁定郵件模式，並立即寄到 `DOT_TARGET_EMAIL`。排除群組私訊、伺服器、其他人、機器人、Webhook、轉傳、系統事件、空白訊息，以及以 `/`、`／`、`!`、`！`、`.`、`?`、`？` 開頭的指令。只寄文字，不含附件。

| 擁有者私訊操作 | 效果 |
| --- | --- |
| `/dotbind` | 查看收件地址，可在第一則訊息前先暫停（🔓），或啟用及恢復（📌）。請在 90 秒內確認。若要手動綁定，設為 `DOTMAIL_AUTO_BIND=false`。 |
| `/dot` 或 `dot:<內容>` | 即使已暫停或使用 AI，仍可單次寄信（1–4000 字）。保留前綴 `dot:` 永不轉送 AI。 |
| `/workspace` | 已啟用 AI 時可切換至 AI。切換期間後續私訊會等待。若建立失敗或封存工作區，自動寄件會維持暫停，用 `/dotbind` 可恢復。 |

SQLite 會保留暫停和模式選擇，重啟後仍有效。暫停只影響自動寄件。停用模組或改變擁有者、寄件信箱、目標信箱、SMTP／IMAP 主機或主旨前綴，會解除有效的郵件綁定，需用 `/dotbind` 恢復。單獨更換應用程式密碼不影響綁定。

- **寄送狀態**會在權限允許時由 📨 轉為 ✅ 或 ⚠️，僅失敗時另發文字。SMTP 不會自動重寄，結果不明時請先檢查寄件備份。反應延遲不會改變訊息與回覆的寄送順序。
- **Discord Reply** 指定橋接訊息時，會沿用該封信的主旨和有效 Message-ID，即使已有較新信件或已過期也適用。找不到對應信件則另開新串。未指定 Reply 時，距最近成功往來不超過 24 小時才會自動接續。寄件固定送至目標信箱，忽略 `Reply-To`。
- **收信**精確核對 `From` 是否為 `DOT_TARGET_EMAIL`，並要求主旨去掉 `Re:` 後以 `DOT_SUBJECT` 開頭。`DOT_SUBJECT_OPTIONAL=true` 僅取消主旨前綴限制。信件以聊天文字和時間小字送至擁有者私訊，不觸發提及通知。超過 1950 字附上可用 Reply 回覆的 `.txt`。舊提醒卡片按鈕仍可使用。
- **IMAP** 先唯讀掃描 `INBOX` 積信，每批 20 封，每封須小於 1 MiB。Python 3.12–3.13 可用 IDLE，收到變動通知或滿 4 分鐘時重新連線。不支援或故障時改為每 `DOTMAIL_POLL_SECONDS` 秒輪詢（預設 20 秒），重連後再試 IDLE。以持久化的 UID 與 Message-ID 過濾重複郵件。
- **私訊投遞**含首次最多嘗試 3 次。Discord 回傳訊息 ID 後，機器人先把回執存入 SQLite。若更新出箱狀態失敗，重啟後也只補寫回執，不會重發該則私訊。若連第一筆回執都無法寫入，機器人會暫停後續投遞，從記憶體重試寫入。若 Discord 已送達但回應遺失，或機器人在回執存入磁碟前停止，仍可能重複投遞。

#### 6. 第二大腦私有收件匣（`knowledge`）
設定 `ENABLE_KNOWLEDGE=true`。可選擇於 `.env` 預填 `INBOX_GUILD_ID` 與 `INBOX_CHANNEL_ID`（須成對填寫或皆留空），或直接於 Discord 私有頻道執行 `/inbox bind`。

| 指令 | 權限需求 | 用法 |
| --- | --- | --- |
| `/inbox bind` | **管理伺服器**或 `OWNER_DISCORD_ID` | 將目前私有文字頻道綁定為本伺服器 `#inbox`（須禁止 `@everyone` 檢視，且操作人具備檢視與讀取歷史權限）。 |
| `/inbox unbind` | **管理伺服器**或 `OWNER_DISCORD_ID` | 解除本伺服器的 `#inbox` 綁定。 |
| `/inbox status` | **管理伺服器**或 `OWNER_DISCORD_ID` | 開啟私人 UI v2 面板檢視狀態並綁定／解綁。 |
| `/recall` | 私有 `#inbox` 成員（檢視＋讀取歷史） | 檢索筆記（`query` 1–120 字），開啟私人分頁 UI v2 卡片（最多 5 筆經 Discord 即時核對的結果）。 |

- **UI v2 檢索卡片**：顯示筆記內容、來源頻道、相對時間、檢索模式（`lexical`／`semantic`）、`◀`/`▶` 翻頁、`🔗` **跳轉原文**連結，以及 `🧠` **討論**按鈕（啟用 `ENABLE_AI=true` 時開啟私人表單，讓預設 AI 模型私密回答關於該則筆記的問題，絕不將筆記內容外洩至公開頻道）。
- **離線混合檢索**：結合 SQLite FTS5 與本機詞彙、字元三元組稀疏向量餘弦相似度，無須外部模型或 API。
- **選配本機 ONNX 語意檢索**：安裝 `.[embedding]`（或 Docker 建置參數 `--build-arg INSTALL_EMBEDDING=true`），將 `KNOWLEDGE_EMBEDDING_DIR` 指向管理員備妥的可信本機絕對目錄（內含 `model.onnx` 與 `tokenizer.json`，CPU 推論、最多 256 tokens、不自動下載）。向量快取於 SQLite，若推論失敗會自動降級回離線詞彙檢索並在卡片註腳提示。

#### 7. 選配 Orca 開發狀態橋接（`dev_bridge`）
設定 `DEV_BRIDGE_ENABLED=true`（須為字面 `true`）、`OWNER_DISCORD_ID` 與 `DEV_WORKSPACE`（絕對目錄路徑，不可為符號連結或 junction）；若 Orca CLI 不在 `PATH` 中可另設 `ORCA_CLI_COMMAND`（Windows 為 `orca.exe`，Linux/macOS 為 `orca-ide`）。

| 指令 | 權限需求 | 用法 |
| --- | --- | --- |
| `/orca bind` | 僅限 `OWNER_DISCORD_ID` | 綁定嚴格私有文字頻道（須明確設定 `@everyone` 拒絕檢視，且無其他身分組或非擁有者／非機器人成員具檢視權限）。 |
| `/orca unbind` | 僅限 `OWNER_DISCORD_ID` | 解除本伺服器的 Orca 頻道綁定。 |
| `/orca status` | 僅限 `OWNER_DISCORD_ID` | 開啟私人 UI v2 面板檢視狀態並綁定／解綁。 |
| `/dev` | `OWNER_DISCORD_ID`（私訊或已綁定私有頻道） | 無參數。執行唯讀本機 `worktree show`（逾時 5 秒），僅回傳工作區狀態、封存狀態與子項數。 |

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

完整範本請參閱 [`.env.example`](../.env.example)。系統環境變數優先於 `.env`；切勿將 `.env`、`data/`、真實憑證或私人伺服器／使用者 ID 提交至版本庫。

| 變數名稱 | 預設值 | 說明 |
| --- | --- | --- |
| `DISCORD_TOKEN` | *（必填）* | Discord 機器人權杖。 |
| `DEFAULT_LOCALE` | `zh-TW` | 預設語系（`zh-TW`、`en-US`、`ja`）。 |
| `DATA_DIR` | `data` | SQLite 資料庫目錄（`echobrain.sqlite3`，啟動自動遷移至 Schema v6）。 |
| `MEDIA_DIR` | `media` | 各伺服器本機音檔根目錄（`MEDIA_DIR/<GUILD_ID>/`）。 |
| `OWNER_DISCORD_ID` | *（空）* | 機器人擁有者的 Discord 數字 ID（`dotmail`、`dev_bridge`、`/orca`、私訊 `/workspace` 必填）。 |
| `ENABLE_AI` | `false` | 啟用 `/ai` 頻道綁定、`/workspace`、✨ AI 氛圍選歌與 `/recall` 🧠 討論。 |
| `AI_MODEL` | *（空；`.env.example` 範本值為 `Ollama`）* | `ENABLE_AI=true` 時必填（應用程式與 Compose 預設皆為空，未指定有效模型會拒絕啟動）。可選 `OpenAI`、`Gemini`、`Claude`、`DeepSeek`、`Ollama`。 |
| `ENABLE_IMAGE` | `false` | 啟用 `/image generate` 與 `/image edit`（需 `GEMINI_API_KEY`、`IMAGE_MODEL`）。 |
| `DOTMAIL_ENABLED` | `false` | 啟用擁有者私訊 SMTP/IMAP 郵件橋接（`GPT_EMAIL`、`GPT_APP_PASSWORD`、`DOT_TARGET_EMAIL`、`DOT_SUBJECT`、`SMTP_HOST`、`IMAP_HOST`）。 |
| `DOTMAIL_AUTO_BIND` | `true` | 啟用郵件模組且未選模式時，自動綁定擁有者私訊。 |
| `DOT_SUBJECT_OPTIONAL` | `false` | 允許固定寄件者使用任何主旨。 |
| `DOTMAIL_POLL_SECONDS` | `20` | IMAP 回退輪詢秒數（1–3600）。 |
| `ENABLE_KNOWLEDGE` | `false` | 啟用 `/inbox` 綁定與 `/recall`（`INBOX_GUILD_ID` 與 `INBOX_CHANNEL_ID` 改為選填成對；選填 `KNOWLEDGE_EMBEDDING_DIR`）。 |
| `DEV_BRIDGE_ENABLED` | `false` | 須設為 `true` 以啟用 `/orca` 與 `/dev`（需 `OWNER_DISCORD_ID`、`DEV_WORKSPACE`；選填 `ORCA_CLI_COMMAND`）。 |

---

## 離線測試與封裝

測試套件共含 **203 項離線測試**，涵蓋核心音樂、SQLite v1–v6 遷移、Milestone 2 整合、持久化頻道綁定與 UI v2 互動面板。測試使用合成音檔與模擬 Discord / CDN 回應，並由 `pytest-socket` 限制連線於 loopback 與本機 socket：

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
- **明文資料保護**：SQLite 以明文保存頻道綁定、工作區對話、各版回覆、郵件提醒、私有筆記、向量與稽核紀錄，請嚴格限制 `data/` 目錄與備份檔的存取權限。
- **單一執行個體**：同一資料庫與信箱請僅執行一個執行個體（特別是啟用 `dotmail` 時）。
- **Docker 內的 Ollama**：容器內的 `127.0.0.1` 指向容器自身，請將 `OLLAMA_URL` 改為宿主機或 Docker 網路位址。
- **暫存空間與對外連線**：`compose.yaml` 預設掛載 256 MiB 的 `/tmp` tmpfs，多伺服器同時播放時請依需求調大。無需開放入站埠，但須允許 Discord HTTPS、Gateway、語音 UDP 與所選平台 / AI / 郵件服務的對外連線。
- **升級至 Schema v6**：升級前請先停機備份資料庫，並確認 Python 的 SQLite 支援 FTS5；首次啟動會自動遷移至 `user_version = 6`（原有語系、歌單、對話與選填環境收件匣設定均保留）。若自 v0.1 升級，請在擁有者私訊重新執行 `/workspace` 以恢復私訊 AI 回覆。
- **平台播放限制**：YouTube / Bilibili 若遇登入要求、年齡／區域限制、DRM 或來源格式異動可能無法播放，可改用本機音檔或 `--demo` 驗證。

---

## 授權條款

本專案採用 [MIT License](../LICENSE) 授權。
