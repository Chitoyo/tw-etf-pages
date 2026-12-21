"""每日抓取 00981A / 00988A 最新持股，並與前一份快照比對。

流程：
1. （可選，--seed-dir）把另一份歸檔裡有、本資料夾還沒有的快照複製進來。
   本機核對時用它把 repo 的歷史快照帶進本機資料夾，才有前一份可以比對。
2. 從統一投信官網（ezmoney）下載最新持股 Excel，存成快照並和前一份比對。
3. 輸出 JSON 摘要到畫面，同時寫入 {root}/data/latest_run.json。

用法（在 repo 根目錄）：
    pip install -r requirements.txt tzdata
    python etf-daily/fetch_etf.py                       # GitHub Actions 用，結果寫進 etf-daily/data
    python etf-daily/fetch_etf.py --root 本機資料夾 --seed-dir etf-daily   # 本機核對，不動 repo 的資料

本機資料夾需要有 config.yaml（可複製 etf-daily/config.yaml）。
GitHub Actions（.github/workflows/etf-daily.yml）每個交易日會自動執行並 commit 結果。
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent

log = logging.getLogger("fetch_etf")


def sync_snapshots(seed: Path | None, root: Path, tickers: list[str]) -> dict:
    """把 seed 歸檔有、本資料夾沒有的快照複製過來（不覆蓋既有檔案）。"""
    out = {}
    for t in tickers:
        dst_dir = root / "data" / "snapshots" / t
        dst_dir.mkdir(parents=True, exist_ok=True)
        if seed is None or seed.resolve() == root.resolve():
            out[t] = {"skipped": True}
            continue
        src_dir = seed / "data" / "snapshots" / t
        src_files = sorted(src_dir.glob("*.json")) if src_dir.is_dir() else []
        copied = []
        for f in src_files:
            dst = dst_dir / f.name
            if not dst.exists():
                shutil.copy2(f, dst)
                copied.append(f.stem)
        out[t] = {
            "seed_latest": src_files[-1].stem if src_files else None,
            "copied": copied,
        }
    return out


def _amount(raw: str | None) -> float | None:
    if not raw:
        return None
    digits = re.sub(r"[^\d.\-]", "", raw)
    try:
        return float(digits)
    except ValueError:
        return None


def _rel(p: Path) -> str:
    """回傳相對於 repo 根目錄的路徑（POSIX 格式），方便在任何機器上讀。"""
    try:
        return p.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return str(p)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=HERE, help="資料資料夾（含 config.yaml），預設為本腳本所在資料夾")
    ap.add_argument("--seed-dir", type=Path, default=None,
                    help="另一份歸檔資料夾（含 data/snapshots），缺少的快照會先複製過來")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(REPO / "src"))

    from tw_etf_pages.config import load_config
    from tw_etf_pages.compare import list_snapshot_dates
    from tw_etf_pages.pipeline import process_etf
    from tw_etf_pages.utils import now_taipei_iso

    cfg = load_config(args.root)
    tickers = [e.ticker for e in cfg.etfs]

    result: dict = {"run_at": now_taipei_iso(), "sync": None, "etfs": {}}
    result["sync"] = sync_snapshots(args.seed_dir, args.root, tickers)

    for etf in cfg.etfs:
        before = {d.isoformat() for d in list_snapshot_dates(cfg.snapshots_dir, etf.ticker)}
        entry: dict = {"name": etf.name}
        try:
            out = process_etf(cfg, etf, allow_fallback=True)
            snap, report = out["snapshot"], out["report"]
            meta = snap.get("meta") or {}
            as_of = snap["as_of_date"]
            entry.update({
                "ok": True,
                "as_of_date": as_of,
                # True = 這個資料日在抓取前就已有快照（官網還沒更新，或已歸檔過）
                "already_archived_before_fetch": as_of in before,
                "source": snap.get("source"),
                "fetched_at": snap.get("fetched_at"),
                "nav_total": _amount(meta.get("nav_total_raw")),
                "nav_total_raw": meta.get("nav_total_raw"),
                "units_raw": meta.get("units_raw"),
                "nav_per_unit_raw": meta.get("nav_pu_raw"),
                "holdings_count": snap.get("holdings_count"),
                "snapshot_file": _rel(cfg.snapshots_dir / etf.ticker / f"{as_of}.json"),
                "prev_as_of_date": report["prev_as_of_date"] if report else None,
                "change_file": _rel(cfg.changes_dir / etf.ticker / f"{as_of}.json") if report else None,
                "summary": report["summary"] if report else None,
                "changes": {k: report[k] for k in ("first_buy", "increase", "decrease", "full_exit")} if report else None,
            })
        except Exception as exc:  # noqa: BLE001
            log.exception("%s 抓取失敗", etf.ticker)
            dates = sorted(before)
            entry.update({"ok": False, "error": f"{type(exc).__name__}: {exc}",
                          "local_latest": dates[-1] if dates else None})
        result["etfs"][etf.ticker] = entry

    text = json.dumps(result, ensure_ascii=False, indent=2)
    (args.root / "data").mkdir(exist_ok=True)
    (args.root / "data" / "latest_run.json").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if all(e.get("ok") for e in result["etfs"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
