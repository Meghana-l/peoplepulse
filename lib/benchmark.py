"""Public benchmark: the quits rate for the U.S. Finance and Insurance industry.

Source: U.S. Bureau of Labor Statistics, Job Openings and Labor Turnover Survey (JOLTS), read through
the same free FRED key as the rest of the project (series JTS5200QUR: quits as a percent of employment,
monthly, seasonally adjusted).

Without a FRED key (or if the call fails) a clearly labelled SAMPLE series is used instead.
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from typing import Callable, Dict, List, Optional

from . import refdata as R

SERIES_ID = "JTS5200QUR"
TTL_SECONDS = 6 * 3600
_cache: Dict[str, tuple] = {}


def _fetch(url: str, timeout: int = 12) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "PeoplePulse/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _window_start(as_of: str) -> str:
    y, m = int(as_of[:4]), int(as_of[5:7])
    total = y * 12 + (m - 1) - (R.WINDOW_MONTHS - 1)
    return f"{total // 12:04d}-{total % 12 + 1:02d}-01"


def _sample(as_of: str, note: str) -> dict:
    start = _window_start(as_of)
    y, m = int(start[:4]), int(start[5:7])
    rows = []
    for i in range(R.WINDOW_MONTHS):
        total = y * 12 + (m - 1) + i
        rows.append({"month": f"{total // 12:04d}-{total % 12 + 1:02d}", "rate": 1.1})
    return {"source": "sample", "note": note, "series": SERIES_ID, "rows": rows}


def parse_observations(payload: dict) -> List[dict]:
    rows = []
    for o in payload.get("observations", []):
        try:
            rows.append({"month": str(o["date"])[:7], "rate": float(o["value"])})
        except (KeyError, TypeError, ValueError):
            continue          # FRED marks missing values as "."
    return rows


def get_benchmark(env=None, as_of: str = R.AS_OF, fetch: Callable[[str], bytes] = _fetch) -> dict:
    env = os.environ if env is None else env
    key = (env.get("FRED_API_KEY") or "").strip()
    if not key:
        return _sample(as_of, "No FRED_API_KEY set. The industry line is a SAMPLE flat 1.1%, not real data.")
    hit = _cache.get(as_of)
    if hit and time.time() - hit[0] < TTL_SECONDS:
        return hit[1]
    try:
        url = ("https://api.stlouisfed.org/fred/series/observations?" + urllib.parse.urlencode(
            {"series_id": SERIES_ID, "api_key": key, "file_type": "json",
             "observation_start": _window_start(as_of)}))
        rows = parse_observations(json.loads(fetch(url).decode("utf-8")))
        if not rows:
            return _sample(as_of, "FRED returned no data. The industry line is a SAMPLE, not real data.")
        out = {"source": "live", "series": SERIES_ID, "rows": rows,
               "note": "Live: BLS JOLTS quits rate, Finance and Insurance, via FRED (monthly, seasonally adjusted)."}
        _cache[as_of] = (time.time(), out)
        return out
    except Exception as exc:           # never echo the URL: it contains the key
        return _sample(as_of, f"Could not reach FRED ({type(exc).__name__}). The industry line is a SAMPLE.")


def compare(firm_monthly: List[dict], bench: dict) -> dict:
    """Line up the firm's monthly quits rate with the industry's, for months both have."""
    ind = {r["month"]: r["rate"] for r in bench["rows"]}
    rows = [{"month": r["month"], "firm_quits_rate": r["quits_rate"], "industry_quits_rate": ind.get(r["month"])}
            for r in firm_monthly]
    both = [r for r in rows if r["firm_quits_rate"] is not None and r["industry_quits_rate"] is not None]
    last12 = both[-12:]
    avg = lambda xs: round(sum(xs) / len(xs), 2) if xs else None
    return {
        "source": bench["source"], "note": bench["note"], "series": bench["series"], "rows": rows,
        "firm_average_12m": avg([r["firm_quits_rate"] for r in last12]),
        "industry_average_12m": avg([r["industry_quits_rate"] for r in last12]),
        "months_compared": len(last12),
    }
