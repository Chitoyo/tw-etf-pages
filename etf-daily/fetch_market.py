"""替最新一期有異動的個股抓市場資料，存成 etf-daily/data/market/。

雲端排程的網路會擋 FinMind 和證交所，所以改在 GitHub Actions 先抓好：
- 交易日曆：用台積電（2330）近 30 天的實際成交日
- 證交所休市日（官方 API；年底時可能已經換成隔年的表）
- 台股：近 10 個交易日收盤價、近 5 個交易日三大法人買賣超、近 3 天新聞標題（只當索引）
- 美股：近 10 個交易日收盤價
- 其他海外股（日、韓等）：FinMind 沒有免費資料，標註改用網路搜尋

用法（在 repo 根目錄）：
    python etf-daily/fetch_market.py
"""

from __future__ import annotations

import json
import logging
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
FINMIND = "https://api.finmindtrade.com/api/v4/data"
TWSE_HOLIDAYS = "https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule"
TZ = ZoneInfo("Asia/Taipei")
CATEGORIES = ("first_buy", "increase", "decrease", "full_exit")

log = logging.getLogger("fetch_market")
session = requests.Session()
session.headers["User-Agent"] = "tw-etf-pages/1.0 (public ETF holdings archive)"


def finmind(dataset: str, data_id: str, start: date, end: date | None = None) -> list[dict]:
    params = {"dataset": dataset, "data_id": data_id, "start_date": start.isoformat()}
    if end:
        params["end_date"] = end.isoformat()
    last_err = None
    for attempt in range(3):
        try:
            r = session.get(FINMIND, params=params, timeout=30)
            body = r.json()
            if r.status_code == 200 and body.get("status") == 200:
                time.sleep(0.3)  # 免金鑰有流量限制，放慢一點
                return body.get("data", [])
            last_err = f"HTTP {r.status_code}: {body.get('msg')}"
        except Exception as exc:  # noqa: BLE001
            last_err = f"{type(exc).__name__}: {exc}"
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"FinMind {dataset} {data_id}: {last_err}")


def latest_changes() -> dict[str, dict]:
    """每檔 ETF 最新一份異動檔。"""
    out = {}
    for d in sorted((DATA / "changes").iterdir()):
        files = sorted(d.glob("*.json"))
        if files:
            out[d.name] = json.loads(files[-1].read_text(encoding="utf-8"))
    return out


def market_of(code: str) -> tuple[str, str]:
    """'SAIL US' → ('US', 'SAIL')；'6324 JP' → ('JP', '6324')；'2330' → ('TW', '2330')。"""
    parts = code.split()
    if len(parts) == 2:
        return parts[1].upper(), parts[0]
    return "TW", code


def roc_to_iso(s: str) -> str | None:
    """證交所民國日期 '1160101' → '2027-01-01'。"""
    try:
        return date(int(s[:-4]) + 1911, int(s[-4:-2]), int(s[-2:])).isoformat()
    except (ValueError, TypeError):
        return None


def institutional_net(rows: list[dict]) -> list[dict]:
    """把 FinMind 五種法人合併成外資、投信、自營商的淨買賣（單位：股）。"""
    groups = {
        "Foreign_Investor": "foreign", "Foreign_Dealer_Self": "foreign",
        "Investment_Trust": "trust",
        "Dealer_self": "dealer", "Dealer_Hedging": "dealer",
    }
    by_date: dict[str, dict] = {}
    for r in rows:
        g = groups.get(r.get("name"))
        if not g:
            continue
        day = by_date.setdefault(r["date"], {"date": r["date"], "foreign": 0, "trust": 0, "dealer": 0})
        day[g] += int(r.get("buy", 0)) - int(r.get("sell", 0))
    out = []
    for d in sorted(by_date):
        row = by_date[d]
        row["total"] = row["foreign"] + row["trust"] + row["dealer"]
        out.append(row)
    return out


def main() -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    now = datetime.now(TZ)
    today = now.date()
    errors: list[str] = []

    result: dict = {
        "generated_at": now.isoformat(timespec="seconds"),
        "note": "股數單位為股（÷1000＝張）。新聞只有標題與連結，僅供索引，內容需另行確認。",
        "trading_days_recent": [],
        "twse_holidays": [],
        "etfs": {},
        "stocks": {},
        "errors": errors,
    }

    # 交易日曆：台積電實際成交日
    try:
        rows = finmind("TaiwanStockPrice", "2330", today - timedelta(days=30))
        result["trading_days_recent"] = sorted({r["date"] for r in rows})
    except Exception as exc:  # noqa: BLE001
        errors.append(str(exc))

    # 證交所休市日
    try:
        r = session.get(TWSE_HOLIDAYS, timeout=30)
        r.raise_for_status()
        result["twse_holidays"] = [
            {"date": roc_to_iso(h.get("Date", "")), "name": h.get("Name"), "description": h.get("Description")}
            for h in r.json()
        ]
    except Exception as exc:  # noqa: BLE001
        errors.append(f"TWSE holidays: {type(exc).__name__}: {exc}")

    # 收集最新一期有異動的個股
    for ticker, rep in latest_changes().items():
        result["etfs"][ticker] = {"as_of_date": rep["as_of_date"], "prev_as_of_date": rep["prev_as_of_date"]}
        for cat in CATEGORIES:
            for row in rep.get(cat, []):
                code = row["stock_code"]
                st = result["stocks"].setdefault(code, {"name": row["stock_name"], "etf_changes": []})
                st["etf_changes"].append({"etf": ticker, "type": cat, "as_of_date": rep["as_of_date"],
                                          "shares_delta": row["shares_delta"]})

    for code, st in result["stocks"].items():
        market, sym = market_of(code)
        st["market"] = market
        try:
            if market == "TW":
                prices = finmind("TaiwanStockPrice", sym, today - timedelta(days=20))
                st["price"] = [
                    {"date": p["date"], "close": p["close"], "spread": p["spread"], "volume": p["Trading_Volume"]}
                    for p in prices[-10:]
                ]
                inst = finmind("TaiwanStockInstitutionalInvestorsBuySell", sym, today - timedelta(days=10))
                st["institutional_net"] = institutional_net(inst)[-5:]
                news = []
                for back in range(3):
                    day = today - timedelta(days=back)
                    for n in finmind("TaiwanStockNews", sym, day):
                        news.append({"date": n["date"], "source": n.get("source"),
                                     "title": n.get("title"), "link": n.get("link")})
                st["news_index"] = sorted(news, key=lambda n: n["date"], reverse=True)[:15]
            elif market == "US":
                prices = finmind("USStockPrice", sym, today - timedelta(days=20))
                st["price"] = [
                    {"date": p["date"], "close": p["Close"], "volume": p["Volume"]} for p in prices[-10:]
                ]
                st["note"] = "美股價格單位為美元；法人與新聞請用網路搜尋。"
            else:
                st["note"] = f"{market} 市場 FinMind 無免費資料，請用網路搜尋。"
        except Exception as exc:  # noqa: BLE001
            msg = f"{code}: {exc}"
            log.warning(msg)
            errors.append(msg)

    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    out_dir = DATA / "market"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "latest.json").write_text(text, encoding="utf-8")
    (out_dir / f"{today.isoformat()}.json").write_text(text, encoding="utf-8")
    log.info("stocks=%d errors=%d", len(result["stocks"]), len(errors))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
