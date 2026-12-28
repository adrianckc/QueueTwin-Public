# QueueTwin · 人手與積壓試算

[English overview](README.md) · [English technical guide](docs/TECHNICAL.md) · [八個工具的示範及截圖](https://github.com/adrianckc/SOC-Investigation-Portfolio/blob/main/README.zh-HK.md)

**估算不同人手安排下，會有多少警報仍待處理。**

**四平台離線模擬**　IBM QRadar · Microsoft Sentinel · Splunk · Elastic

這是獨立開發的模擬項目。平台名稱代表匯出檔案的格式。所有示範都使用合成資料，毋須 SIEM 帳戶、真實日誌或本機模型。測試只核實已列出的情境，沒有連接正式環境、執行即時查詢或修改保安設定。

## 交更時還有多少警報未處理？

選擇 [`01 Surge and absence`](examples/01%20Surge%20and%20absence.json)。在 Surge and absence 個案中，Swing 更只有一名 L1 分析員，電郵規則的警報量升至平日的 250%。把時間移至更次結束，分開查看積壓工作及已逾時完成的工作。

**預期結果**

114 宗警報中完成 87 宗，餘下 27 宗，當中 15 宗已逾時。另有 46 宗逾時完成。結果只反映這組模擬工作量及人手假設。

## 用 Docker Compose 啟動

使用 Linux 容器及支援 `--wait` 的 Docker Compose v2。首次建置會下載指明版本的 Python 基礎映像、套件、Chromium 無頭瀏覽器及中日韓字型。完成建置後即可離線操作示範。

```sh
git clone https://github.com/adrianckc/QueueTwin-Public.git
cd QueueTwin-Public
docker compose config --quiet
docker compose up --build --wait --wait-timeout 120
```

開啟 [http://127.0.0.1:8770](http://127.0.0.1:8770)。要操作統一儀表板，可啟動 [ClosureLens](https://github.com/adrianckc/ClosureLens-Public) 並打開 `/workflow`。儀表板已包含這個分析引擎。

預設只在 `127.0.0.1:8770` 提供服務。如連接埠已被佔用，啟動前可把環境變數 `QUEUETWIN_PORT` 改為其他可用連接埠，並同步修改網址及驗證指令。完成後執行 `docker compose down`。已下載的報告及瀏覽器儲存的資料仍可能保留。

容器使用 UID 10001，根檔案系統唯讀，暫存資料寫入 `/tmp`。Compose 移除 Linux capabilities 並禁止提升權限。[建置清單](.dockerignore)限制交給建置工具的檔案。系統供單一本機用戶使用，請避免對外開放。

## 用 Python 重現首個個案

在這個目錄建立並啟用 Python 3.12 虛擬環境。第二行會輸出 JSON 分析結果，第三行會啟動網頁。按 Ctrl+C 停止服務。

```sh
python -m pip install -r requirements.txt
python app.py "examples/01 Surge and absence.json"
python app.py
```

## 程式架構與資料流程

1. React 及 TypeScript 介面向本機 `app.py` 發出請求。[已建置的前端](static/)可直接使用，啟動時毋須安裝 Node.js。
2. `POST /import` 接收個案及匯入設定。部署測試從四種格式重建 `alerts` 資料，核對行數及分析指標。 四種模擬資料分別採用 QRadar 的 `events`、Sentinel 的 `tables`、Splunk 的 `results` 及 Elastic 的 `hits.hits` 結構。
3. `engine.py` 模擬警報到達時間、當值人手、處理時間及限期。如有 MissedSignal 記錄的實際警報數，可用作輸入，再將積壓情況交給下一更覆核。
4. `reporting.py` 產生英文和香港繁體中文報告。作出決定前，請核對原始證據及收集範圍。

| 本機 API | 用途 |
| --- | --- |
| `GET /health/ready` | 檢查服務能否接收個案 |
| `GET /examples`、`GET /schema` | 查看示範個案和欄位要求 |
| `POST /analyze` | 提交個案 JSON，重現分析結果 |
| `POST /reports/html`、`POST /reports/pdf` | 傳入 `case` 和 `options`，將 `language` 設為 `en` 或 `zh-HK`，將 `masked` 設為 `true` |

本機 POST 請求使用 JSON，並須加入 `X-Local-Review: 1` 標頭。以 Python 直接產生 PDF 需要下列瀏覽器套件。

## 如何驗證

安裝 `requirements.txt` 所列的 Python 套件後，保持預設 Compose 服務運行，在原始碼目錄執行 `python verify_deployment.py --port 8770 --pdf`。這項測試會核實服務狀態、模擬資料重播、預設關閉 AI，以及中英文 HTML 和 PDF 輸出。

開發測試使用 Python 3.12 及 Node.js 22。Linux 可能需要另裝 Chromium 的系統套件。Windows 的瀏覽器測試會使用 Microsoft Edge。

```sh
python -m unittest -v
npm ci --ignore-scripts
npm run build
python -m pip install -r requirements-pdf.txt
python -m playwright install --only-shell chromium
python smoke.py
```

[操作手冊](RUNBOOK.md)另有資料匯入、證據處理及本機操作說明。

## 選用本機 AI

分析、報告和測試預設都可以在關閉 AI 的情況下運作。若希望取得補充提示，可在本機啟動已安裝模型的 Ollama，或支援 `/v1/chat/completions` 的本機服務。在新的 PowerShell 視窗把下列模型名稱改成已安裝的名稱。分析結果由規則引擎獨立計算。

```powershell
$env:SOC_LOCAL_MODEL = 'your-installed-local-model'
$env:SOC_LOCAL_PORT = '11434'
python app.py
```

關閉該視窗，在沒有設定 `SOC_LOCAL_MODEL` 的環境重新啟動即可回復預設模式。要在容器內選用 Ollama，可參考 [compose.ollama.yaml](compose.ollama.yaml)，設定 `QUEUETWIN_MODEL`，以 `-f compose.yaml -f compose.ollama.yaml` 同時載入兩份設定。模型需要預先存放在該服務的專用資料卷，預設建置不會下載模型權重。請先核對模型服務設定，並只使用合成資料。

## 私隱、署名及授權

請勿將真實個案、匯出檔案、憑證或公司資料加入 Git、公開討論或截圖。即使報告已遮蔽識別資料，分享前仍須核對內容。

作者為 [Adrian Choy（@adrianckc）](https://github.com/adrianckc)。原創部分採用 [PolyForm Noncommercial 1.0.0](LICENSE)。在[條款](https://polyformproject.org/licenses/noncommercial/1.0.0)許可的範圍內，可作非商業使用、修改及分享。轉發時請附上條款或網址，並保留[指定署名](NOTICE)。商業用途請先與作者另議。[第三方內容](THIRD_PARTY_NOTICES.md)沿用各自的授權。

## v1.1.0 排程引擎選擇

預設仍然使用原有 Python 排程引擎，毋須安裝 Rust。可選用經優化的 Python
引擎，或自行編譯並明確啟用 Rust 加速。輸入格式、SLA 計算、排程順序、
資料上限及報告結構不變。預設 Docker 配置沿用原有 Python；程式不會自動下載、
編譯 native library，啟用 Rust 後若無法載入，亦不會靜默切換引擎。

詳見 [引擎選擇、測試及還原](docs/SCHEDULER.md) 及 [版本紀錄](CHANGELOG.md)。
PDF 及截圖為 v1.0.0 的歷史示例，HTML 範例及實際輸出已更新至 v1.1.0。
