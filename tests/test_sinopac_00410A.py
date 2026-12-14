"""Minimal tests: config loads 00410A; parse_sinopac on saved sample."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tw_etf_pages.config import load_config
from tw_etf_pages.parse import parse_sinopac_pcf


def test_config_loads_00410A_sinopac():
    cfg = load_config(ROOT)
    etf = cfg.etf("00410A")
    assert etf.name == "主動永豐科技趨勢"
    assert etf.issuer == "sinopac"
    assert "sitc.sinopac.com" in etf.source_page


def test_parse_sinopac_00410A_sample():
    cfg = load_config(ROOT)
    path = ROOT / "samples" / "sinopac_00410A_holdings.json"
    assert path.is_file(), "missing samples/sinopac_00410A_holdings.json"
    snap = parse_sinopac_pcf(path, "00410A", cfg.placeholder)
    assert snap["etf_ticker"] == "00410A"
    assert snap["source"] == "sinopac"
    assert snap["as_of_date"] == "2026-12-14"
    assert snap["holdings_count"] == 17
    codes = {h["stock_code"] for h in snap["holdings"]}
    assert "2330" in codes
    assert all(isinstance(h["weight_pct"], float) for h in snap["holdings"])


if __name__ == "__main__":
    test_config_loads_00410A_sinopac()
    test_parse_sinopac_00410A_sample()
    print("OK")
