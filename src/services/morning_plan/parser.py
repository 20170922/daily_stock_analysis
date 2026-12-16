# -*- coding: utf-8 -*-
"""Parse prior market-review report for opening checklist and symbol hints."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.core.trading_calendar import get_trading_dates

REPO_ROOT = Path(__file__).resolve().parents[3]
REPORTS_DIR = REPO_ROOT / "reports"
_REPORT_NAME_RE = re.compile(r"^market_review_(\d{8})\.md$")

_YI_THRESHOLD_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*亿")
_PCT_THRESHOLD_RE = re.compile(r"([+-]?[0-9]+(?:\.[0-9]+)?)\s*%")
_STOCK_IN_PAREN_RE = re.compile(r"([\u4e00-\u9fffA-Za-z0-9]+)（")
_ACTION_ARROW_RE = re.compile(r"→\s*(.+)$")


@dataclass
class OpeningCheckItem:
    raw: str
    time_window: str = ""
    stock_names: List[str] = field(default_factory=list)
    action_hint: str = ""
    seal_yi_min: Optional[float] = None
    seal_yi_weak: Optional[float] = None
    pct_high_open: Optional[float] = None
    pct_low_open_max: Optional[float] = None
    pct_low_open_min: Optional[float] = None
    limit_up_min_count: Optional[int] = None
    topic_keywords: List[str] = field(default_factory=list)


def _shanghai_today() -> date:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("Asia/Shanghai")).date()
    except Exception:
        return datetime.now().date()


def previous_cn_trading_day(session: date) -> Optional[str]:
    """Return YYYYMMDD of the last CN session strictly before ``session``."""
    start = session - timedelta(days=20)
    sessions = get_trading_dates("cn", start, session - timedelta(days=1))
    if sessions is None or len(sessions) == 0:
        return None
    last = sessions[-1]
    if hasattr(last, "date"):
        return last.date().strftime("%Y%m%d")
    return pd_timestamp_to_ymd(last)


def pd_timestamp_to_ymd(ts: object) -> str:
    try:
        return ts.strftime("%Y%m%d")  # type: ignore[attr-defined]
    except Exception:
        return str(ts).replace("-", "")[:8]


def review_report_path(review_date_yyyymmdd: str) -> Path:
    return REPORTS_DIR / f"market_review_{review_date_yyyymmdd}.md"


def load_prior_review(session_yyyymmdd: str) -> Tuple[str, str, str]:
    """Resolve (review_date, text, path) for morning of ``session_yyyymmdd``."""
    try:
        session = datetime.strptime(session_yyyymmdd, "%Y%m%d").date()
    except ValueError as exc:
        raise ValueError(f"invalid session date: {session_yyyymmdd}") from exc
    prev = previous_cn_trading_day(session)
    if not prev:
        raise FileNotFoundError("no previous CN trading session in calendar")
    path = review_report_path(prev)
    if not path.is_file():
        raise FileNotFoundError(f"prior review missing: {path}")
    return prev, path.read_text(encoding="utf-8"), str(path)


def extract_ladder_name_codes(review_text: str, fetcher: Any = None, review_date: str = "") -> Dict[str, str]:
    """Map names from ladder lines; optionally fill codes from prior limit-up pool."""
    mapping: Dict[str, str] = {}
    for line in review_text.splitlines():
        m = re.search(r"板[：:]\s*([\u4e00-\u9fffA-Za-z0-9]+)", line)
        if m:
            mapping.setdefault(m.group(1), "")
    if fetcher and review_date:
        try:
            pool = fetcher.get_limit_up_pool(date=review_date, n=200, page_size=200) or []
            by_name = {str(x.get("name") or ""): str(x.get("code") or "") for x in pool}
            for name in list(mapping.keys()):
                if by_name.get(name):
                    mapping[name] = by_name[name]
        except Exception:
            pass
    return {k: v for k, v in mapping.items() if k}


def extract_name_code_map(review_text: str) -> Dict[str, str]:
    """Hotlist table: | rank | name | code | ..."""
    mapping: Dict[str, str] = {}
    for line in review_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or stripped.count("|") < 4:
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 3 or cells[0] in ("排名", "---", "-"):
            continue
        name, code = cells[1], cells[2]
        if name and code and "." in code:
            mapping[name] = code.split(".")[0]
    return mapping


def extract_opening_checklist(review_text: str) -> List[OpeningCheckItem]:
    lines = review_text.splitlines()
    items: List[OpeningCheckItem] = []
    capturing = False
    for line in lines:
        stripped = line.strip()
        if not capturing:
            if "开盘只核对" in stripped or "只核对" in stripped:
                capturing = True
            continue
        if stripped.startswith("|"):
            if "---" in stripped:
                continue
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if len(cells) >= 3 and cells[0] not in ("时段",):
                raw = f"{cells[0]} {cells[1]} → {cells[2]}"
                items.append(_enrich_check_item(raw, cells[0]))
            continue
        if stripped.startswith(("- ", "* ")):
            raw = stripped[2:].strip()
            if raw:
                items.append(_enrich_check_item(raw, _parse_time_window(raw)))
            continue
        if stripped.startswith("#"):
            if items:
                break
            continue
        if items and stripped == "":
            break
    return items[:10]


def _parse_time_window(text: str) -> str:
    match = re.search(r"【([^】]+)】", text)
    return match.group(1) if match else ""


def _enrich_check_item(raw: str, time_window: str) -> OpeningCheckItem:
    item = OpeningCheckItem(raw=raw, time_window=time_window or _parse_time_window(raw))
    item.stock_names = _STOCK_IN_PAREN_RE.findall(raw)
    action_match = _ACTION_ARROW_RE.search(raw)
    if action_match:
        item.action_hint = action_match.group(1).strip()

    yi_vals = [float(x) for x in _YI_THRESHOLD_RE.findall(raw)]
    if "封单" in raw and yi_vals:
        if "≥" in raw or ">=" in raw or "不低于" in raw:
            item.seal_yi_min = yi_vals[0]
        if "<" in raw and len(yi_vals) >= 1:
            item.seal_yi_weak = yi_vals[-1]

    if "高开" in raw:
        gt = re.search(r"高开\s*[>＞]\s*([0-9]+)", raw)
        if gt:
            item.pct_high_open = float(gt.group(1))
    if "低开" in raw:
        range_m = re.search(r"低开\s*(-?[0-9]+)\s*%?\s*[～~\-－]\s*(-?[0-9]+)\s*%?", raw)
        if range_m:
            item.pct_low_open_min = float(range_m.group(1))
            item.pct_low_open_max = float(range_m.group(2))

    cnt = re.search(r"涨停\s*[≥>=]\s*([0-9]+)", raw)
    if cnt:
        item.limit_up_min_count = int(cnt.group(1))

    if "机器人" in raw or "灵巧手" in raw:
        item.topic_keywords = ["机器人", "人形", "灵巧手"]
    elif "热榜" in raw:
        item.topic_keywords = ["热榜"]

    return item


def extract_default_mode(review_text: str) -> str:
    if "默认动作" in review_text and "低吸" in review_text:
        m = re.search(r"默认动作.*?\*\*([^*]+)\*\*", review_text, re.DOTALL)
        if m and "低吸" in m.group(1):
            return "低吸"
        if "| **低吸**" in review_text or "| 低吸 |" in review_text:
            return "低吸"
    return ""