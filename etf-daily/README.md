# etf-daily：00981A / 00988A 每日持股異動

只抓統一投信兩檔主動式 ETF，資料直接來自統一投信官網（ezmoney）的持股 Excel。

## 自動執行
`.github/workflows/etf-daily.yml` 在週一到週五台灣時間 17:00 和 22:00 執行，結果會 commit 回這個資料夾：

| 路徑 | 內容 |
|---|---|
| `data/latest_run.json` | 最近一次執行的摘要：資料日、比較日、淨資產、全部異動、錯誤訊息 |
| `data/snapshots/{代號}/{日期}.json` | 當日完整持股（含淨值） |
| `data/changes/{代號}/{日期}.json` | 與前一份快照的異動（新建倉／加碼／減碼／出清，含連續天數） |
| `data/market/latest.json` | 最新一期異動個股的市場資料：台股收盤價、三大法人、新聞標題索引；美股收盤價；交易日曆與休市日（`data/market/{日期}.json` 為每日存檔） |

統一官網只提供最新一天的資料，錯過就無法補抓。漏掉的日子會讓下一次比對涵蓋多個交易日。

## 本機核對
雲端報告有疑慮時（資料日落後、抓取失敗、數字異常），可以在本機直接向統一官網抓一次來比對。
用 `--root` 指到另一個資料夾，就不會動到 repo 裡的資料：

```bash
git pull
pip install -r requirements.txt tzdata
python etf-daily/fetch_etf.py --root 本機資料夾 --seed-dir etf-daily
```

本機資料夾要先放一份 `config.yaml`（可複製 `etf-daily/config.yaml`）。`--seed-dir etf-daily` 會先把 repo 的歷史快照複製過去，才有前一份可以比對。

## 注意
- 占位部位（≤1 張且權重 <0.01%）比對時會排除，所以「減到剩 1 張」會出現在 `full_exit`，實際上快照裡還留著 1 張。
- 由公開持股快照比對推估，非基金公司正式交易紀錄，不構成投資建議。
