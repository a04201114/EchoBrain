# EchoBrain

EchoBrain 是 MIT 授權的 Discord 機器人，支援繁體中文、English、日本語。音樂使用 Nextcord 3.2.0 的 DAVE 語音路徑與 FFmpeg Opus。歌單與語系保存在 SQLite。播放進度、候播與播放歷史只留在記憶體。另可啟用 AI 工作區、圖片、郵件、私有筆記及開發狀態查詢。

## 本機啟動

準備 Python 3.12 或 3.13、含 libopus 的 FFmpeg 和 ffprobe，並讓它們可由 PATH 執行。要播放 YouTube，另裝 Deno 2.6 或更新版本。安裝時會一併取得 yt-dlp 的預設相依套件及 EJS。建議先用 Python 3.12。

在專案根目錄建立虛擬環境。Windows PowerShell 使用以下指令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install ".[test]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
ffmpeg -version
ffprobe -version
```

Linux 或 macOS 可用以下指令。

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install ".[test]"
cp -n .env.example .env
```

1. 在 Discord Developer Portal 建立應用程式與 bot。以 `bot`、`applications.commands` 安裝至伺服器，授予檢視頻道、傳送訊息、嵌入連結、連接、說話權限。程式使用 Guilds 與 Voice States intents。請選一般語音頻道。
2. 透過私有部署環境提供 `DISCORD_TOKEN`，或在本機受限的 `.env` 設定。環境變數優先。不要在指令列、紀錄、截圖、版本庫或映像保存憑證。不要將 `.env` 或 `data/` 分享給他人。
3. 可選擇先產生八秒合成測試音。將下方的 `GUILD_ID` 替換為伺服器的數字 ID。此命令不登入、不讀取 .env，也不覆寫既有檔案。
4. 從根目錄啟動。等全域指令同步後加入語音頻道，使用 `/play source:demo`。Discord 會依用戶端語系翻譯指令與參數名稱。

```sh
python -m echobrain --demo media/GUILD_ID/demo.wav
python -m echobrain
```

Windows 未啟用虛擬環境時將 `python` 換成 `.\.venv\Scripts\python`。也可以使用安裝後的 `echobrain` 指令。

## 操作

| 指令 | 用法 |
| --- | --- |
| `/lang` | 選 personal 或 server 和語言。設定 server 需要「管理伺服器」權限。 |
| `/play` | 加入本機名稱、單支 YouTube 或 Bilibili HTTPS 影片網址。 |
| `/search` | 送出 1–120 字關鍵字給 YouTube。從私人選單選擇後才加入，最多顯示十項。 |
| `/panel` | 在目前文字頻道建立共用面板，舊面板停用。重啟後可用此指令重新建立。 |
| `/playlist` | list 列出、save 儲存目前與候播曲目、load 依序加入、delete 刪除。除了 list 都需要名稱。刪除需要管理伺服器權限。 |
| `/leave` | 私下確認後清空、斷線並回收資源。 |

音樂操作限同語音頻道成員。共用面板使用伺服器語系，私人互動依序採用個人偏好、伺服器設定、`DEFAULT_LOCALE`（預設 `zh-TW`，另有 `en-US`、`ja`）。伺服器設定和個人設定彼此獨立。個人設定隨使用者跨伺服器套用。

- 第一列可回上一首、暫停或繼續、跳曲、切換循環（關、單曲、全部）、確認停止清空。停止後可以重新點歌。
- 第二列可私下檢視佇列（每頁五首、移除或跳至指定曲目）、切換隨機、調整音量（0–150%，每次 10%）、透過 ✨ AI 氛圍選歌。音量變更會從當前位置重新啟動 Opus 編碼，可能短暫中斷。
- 面板隨狀態變更與約每 15 秒更新，暫停時凍結進度並隱藏預計結束時間。私人操作逾時約 90 秒，曲目或佇列已變動時請重開選單。播放結束後閒置約兩分鐘或最後一位聽眾離開就斷線。

## 媒體和儲存邊界

- `MEDIA_DIR` 預設為 `media`。每個伺服器有獨立數字子目錄，只讀取該目錄直屬檔案。檔名主體可用 1–64 個 ASCII 英數字、底線、連字號，副檔名為小寫 wav、mp3、flac、ogg、opus 或 m4a。拒絕同名多格式、符號連結、硬連結、空檔與路徑。只由受信任的管理者維護媒體目錄，播放時請勿置換檔案。
- 每首上限 64 MiB、900 秒。以 ffprobe 檢查音軌和長度。FFmpeg 使用限定容器及 file、pipe 協定。線上音訊先下載到單次播放的暫存目錄，結束、跳過、失敗或離開都會清理。
- YouTube 支援 watch、shorts、youtu.be。Bilibili 支援 BV、av 影片網址，拒絕分 P 參數與短網址。只解析白名單平台的標準網址，檢查影片 ID、公開狀態、年齡、DRM 和預覽限制。音訊 CDN 採 HTTPS、公網 DNS 檢核、禁止重新導向及不完整分段。只播放有權使用的內容。遇到登入、驗證、區域限制或來源格式變更時可改用本機合成音。
- `DATA_DIR` 預設為 `data`。首次啟動自動執行套件內的 SQL 遷移。每個伺服器最多 12 份歌單，名稱 1–32 字且不可覆蓋，儲存內容上限 96,000 bytes，只保存來源種類和識別碼。候播和每份歌單各限 20 首。歷史最多 30 首。備份時先停機，再備份 `data/echobrain.sqlite3`，該檔含偏好與伺服器資料，需限制存取。

## 離線測試與封裝

安裝依賴需要可用的套件來源。測試採合成音、模擬 Discord 互動與模擬 CDN 回應，不需要帳號或 Deno。pytest-socket 限制 Python 連線為 loopback 和本機 socket，讓 Windows asyncio 可建立內部通道。外部程序只在測試中處理本機資料。

```sh
python -m pytest -q
ruff check .
ruff format --check .
python -m pip wheel --no-deps . -w dist
```

## NAS 部署及實機驗收

1. 使用支援 Docker Compose v2 的 Linux 主機，先確認 CPU 架構有相容的 Deno 映像及 dave-py wheel。在專用目錄放置公開專案檔，建立受保護的 `.env`，再建立 `data/` 與 `media/GUILD_ID/`。讓容器 UID/GID 10001 可寫入 data，並能讀取 media。SQLite 應放在支援檔案鎖的本機磁碟。
2. Compose 固定掛載 `./data:/data` 和唯讀 `./media:/media`，使用 256 MiB 暫存空間。多伺服器同播時依使用量調大。無需入站連接埠，需允許 Discord HTTPS、Gateway、語音 UDP 和所選平台的對外連線。
3. 先只檢查設定與離線執行檔，避免列出展開後的環境變數。再於準備好登入時啟動。

```sh
docker compose config --quiet
docker compose build
docker compose run --rm --no-deps echobrain python -m echobrain --help
docker compose up -d
docker compose ps
```

4. 在測試伺服器核對 slash 指令、語系與管理權限，確認 DAVE 語音連線、合成音播放、暫停、音量、跳曲、清空確認與離開。用另一個語音頻道確認操作遭拒，另一個伺服器確認歌單與本機目錄隔離。
5. 使用 `docker compose restart` 後確認語系和歌單保留、舊按鈕無法控制新工作階段。檢查暫存空間與斷線清理。用 `docker compose down` 停機。請勿將檢查結果中的私人資訊公開。

## Milestone 2 選配功能

五項開關預設皆為 `false`。升級前先停機備份資料庫，安裝新依賴並確認 Python 的 SQLite 支援 FTS5。首次啟動自動遷移至版本 3。原有語系、歌單與對話保留。從舊版升級後，請在擁有者私訊重新執行 `/workspace` 才會繼續回應私訊。資料庫以明文保存工作區、各版回覆、郵件與提醒、私人筆記、向量及稽核紀錄。請限制資料目錄及備份的存取權。

設定範例在 `.env.example`。啟用 AI 或筆記需在 Discord Developer Portal 開啟 **Message Content Intent**。請為機器人授予功能所需的讀取訊息歷史、在討論串發言、置頂訊息、管理討論串與附加檔案權限。請用伺服器的應用程式權限限制可呼叫付費服務的角色，先確認所選模型、費率及額度。

### AI 工作區和選歌

設定 `ENABLE_AI=true`，並將 `AI_MODEL` 設為以下別名之一。模型識別碼可依帳號實際可用項目更換。雲端模型只會在對應金鑰存在時出現在選單。

| 別名 | 模型設定 | 連線設定 |
| --- | --- | --- |
| OpenAI | OPENAI_MODEL | OPENAI_API_KEY |
| Gemini | GEMINI_MODEL | GEMINI_API_KEY |
| Claude | CLAUDE_MODEL | ANTHROPIC_API_KEY |
| DeepSeek | DEEPSEEK_MODEL | DEEPSEEK_API_KEY |
| Ollama | OLLAMA_MODEL | OLLAMA_URL，須先啟動服務並安裝模型。容器內的 127.0.0.1 指向容器本身。 |

討論串建立者或有管理討論串權限的人可在串內執行 `/workspace`，也可由 `OWNER_DISCORD_ID` 在機器人私訊中開啟獨立工作區。**開啟後，該討論串所有可發言且可讀歷史的成員送出的文字都會連同人設和最近 20 輪上下文傳至所選模型。** 請事先告知成員。管理者和開啟者可透過置頂卡切換模型、設定人設、匯出目前版本、清除上下文或封存。清除不會刪除 Discord 訊息。重新開啟討論串後可再用 `/workspace` 恢復。最新回覆提供重答、版本切換與 Markdown 下載。模型未提供用量時，估計的 token 數標示為 `~`。

點音樂面板的 ✨ AI 氛圍，輸入偏好及 1–5 首。偏好會傳到預設模型，曲名送到 YouTube 搜尋。預覽實際搜尋結果後挑選或全部加入，仍須在相同語音頻道。

### 圖片

設定 `ENABLE_IMAGE=true`、`GEMINI_API_KEY`、`IMAGE_MODEL`。使用 `/image generate` 或 `/image edit`，提示詞和附件會傳至 Google。接受靜態 PNG、JPEG、WebP，單張最多 8 MiB、2,000 萬像素。結果在頻道公開顯示。模型若回傳多張，最多顯示四張，總計上限 8 MiB。原操作人可於十分鐘內再次生成、改提示或換比例，每次都會重新請求。原圖連結受 Discord 附件期限限制。

### 私訊郵件

設定 `DOTMAIL_ENABLED=true`、`OWNER_DISCORD_ID`、註冊用的 `GPT_EMAIL` 和 `GPT_APP_PASSWORD`（應用程式密碼）、固定收件者 `DOT_TARGET_EMAIL`。依信箱服務設定 `SMTP_HOST` 與 `IMAP_HOST`，使用隱式 TLS 465 和 993。

**預設不自動寄信。** 下列操作僅限擁有者在機器人一對一私訊中使用。

1. 單次寄信可執行 `/dot`，或傳送以 `dot:` 開頭的文字。此保留前綴即使停用寄信也不會轉送 AI。
2. 執行 `/dotbind` 查看目前狀態和收件地址。在 90 秒內按下「確認綁定並啟用轉寄」後，私訊 AI 會暫停，**此私訊後續的一般文字及回覆會自動寄到指定信箱**。不寄附件，忽略空白、機器人、Webhook、系統事件及以 `/`、`／`、`!`、`.`、`?` 起頭的指令文字。綁定保存在 SQLite，重啟後仍有效。
3. 再次執行 `/dotbind` 並按「解除綁定並停止轉寄」。解除後一般私訊既不寄信也不送 AI。要切換至 AI 請另外執行 `/workspace`。已交給 SMTP 的郵件無法撤回。停用郵件或更改擁有者、信箱地址、伺服器或主旨設定並重啟後，須重新確認綁定。

同一則訊息只交給一個服務。寄送結果不明時請先查寄件備份，程式不會自動重寄或改送 AI。

每分鐘唯讀輪詢 INBOX。首次讀取或 UIDVALIDITY 改變時查最近 20 封符合寄件人且小於 1 MiB 的信，之後每批最多 20 封。只轉送寄件地址相符且主旨以 `DOT_SUBJECT`（預設 `[Dot]`，可帶 Re:）開頭的內容。寄件者欄位不能證明身分，請確認來源再回覆。快速回覆固定寄往設定地址，忽略 Reply-To。提醒可延後 15 分鐘或標記完成，傳送私訊失敗最多嘗試三次。請使用單一執行個體。

### 私人收件匣與開發狀態

- `ENABLE_KNOWLEDGE=true` 時填入 `INBOX_GUILD_ID` 和 `INBOX_CHANNEL_ID`。請使用禁止 everyone 檢視的私人文字頻道。上線後自動索引新文字和編輯並同步刪除。限在該頻道有檢視和讀取歷史權限的成員使用 `/recall`。以 SQLite FTS5 和本機詞彙、字元三元組稀疏向量的餘弦相似度排序，適合關鍵詞及相近拼寫，不需模型或網路檢索服務。回傳前向 Discord 核對原訊息，最多私下顯示五筆。
- 選配語意檢索可安裝 `python -m pip install ".[embedding]"`，將 `KNOWLEDGE_EMBEDDING_DIR` 指向管理員備妥的可信本機絕對目錄，內含單檔 `model.onnx` 和 `tokenizer.json`。使用 CPU、動態長度（最多 256 tokens），支援整數輸入 `input_ids`、`attention_mask`、`token_type_ids`，輸出 `sentence_embedding` 或以遮罩平均池化 `last_hidden_state`。不自動下載模型。第一次搜尋會載入模型、為既有筆記計算向量並快取於 SQLite，可能較慢。編輯、刪除或更換模型後，舊向量不再使用。若依賴、模型或推論失敗，本次及後續查詢會改用離線全文和詞彙檢索並提示，修復後重啟即可重試。留空時一直使用原有離線模式。
- 容器啟用本機模型可用 `docker compose build --build-arg INSTALL_EMBEDDING=true`，將模型目錄另以唯讀方式掛入容器，或放在現有的 `data/model` 下並設定 `KNOWLEDGE_EMBEDDING_DIR=/data/model`。請勿將模型檔加入版本庫。
- `DEV_BRIDGE_ENABLED=true` 需設定 `OWNER_DISCORD_ID` 及固定的 `DEV_WORKSPACE` 絕對目錄。在裝有 Orca CLI 且能存取本機 Orca 的主機執行。預設容器不含 Orca。擁有者在私訊使用無參數的 `/dev`，只會呼叫本機 `worktree show`，逾時五秒。回覆只含狀態、封存與子項數，稽核表只記時間、操作和結果。
