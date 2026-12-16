# -*- coding: utf-8 -*-
"""Evaluate opening checklist items against live snapshot (fail-open per metric)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from src.services.morning_plan.parser import OpeningCheckItem

logger = logging.getLogger(__name__)
_YI = 1e8


@dataclass
class MetricSnapshot:
    index_name: str = "上证"
    index_change_pct: Optional[float] = None
    up_count: Optional[int] = None
    down_count: Optional[int] = None
    limit_up_count: Optional[int] = None
    limit_down_count: Optional[int] = None
    prev_limit_up_avg_pct: Optional[float] = None
    prev_limit_up_count: int = 0
    stock_quotes: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    topic_limit_up_counts: Dict[str, int] = field(default_factory=dict)


@dataclass
class CheckResult:
    item: OpeningCheckItem
    status: str  # match | partial | miss | unknown
    detail: str
    is_opportunity: bool = False
    opportunity_action: str = ""


def _fmt_pct(v: Optional[float]) -> str:
    if v is None:
        return "—"
    return f"{'+' if v >= 0 else ''}{v:.2f}%"


def collect_metrics(
    fetcher: Any,
    review_date_yyyymmdd: str,
    name_to_code: Dict[str, str],
    stock_names: List[str],
    topic_keywords: List[str],
) -> MetricSnapshot:
    snap = MetricSnapshot()
    try:
        q = fetcher.get_realtime_quote("000001")
        if q is not None:
            snap.index_change_pct = getattr(q, "change_pct", None)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[MorningPlan] index quote failed: %s", exc)

    try:
        stats = fetcher.get_market_stats()
        if isinstance(stats, dict):
            snap.up_count = stats.get("up_count")
            snap.down_count = stats.get("down_count")
            snap.limit_up_count = stats.get("limit_up_count")
            snap.limit_down_count = stats.get("limit_down_count")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[MorningPlan] market stats failed: %s", exc)

    prev_codes: List[str] = []
    try:
        pool = fetcher.get_limit_up_pool(date=review_date_yyyymmdd, n=200, page_size=200)
        if pool:
            prev_codes = [str(x.get("code") or "") for x in pool if x.get("code")]
            snap.prev_limit_up_count = len(prev_codes)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[MorningPlan] prior limit-up pool failed: %s", exc)

    changes: List[float] = []
    for code in prev_codes:
        try:
            q = fetcher.get_realtime_quote(code)
            if q is not None and getattr(q, "change_pct", None) is not None:
                changes.append(float(q.change_pct))
        except Exception:
            continue
    if changes:
        snap.prev_limit_up_avg_pct = round(sum(changes) / len(changes), 2)

    seen_codes = set()
    for name in stock_names:
        code = name_to_code.get(name)
        if not code or code in seen_codes:
            continue
        seen_codes.add(code)
        try:
            q = fetcher.get_realtime_quote(code)
            if q is None:
                continue
            snap.stock_quotes[name] = {
                "code": code,
                "change_pct": getattr(q, "change_pct", None),
                "price": getattr(q, "price", None),
                "open_price": getattr(q, "open_price", None),
            }
        except Exception as exc:  # noqa: BLE001
            logger.debug("[MorningPlan] quote %s failed: %s", code, exc)

    try:
        today_pool = fetcher.get_limit_up_pool(date=None, n=200, page_size=200) or []
    except Exception:
        today_pool = []

    for name, meta in snap.stock_quotes.items():
        code = meta.get("code")
        for row in today_pool:
            if str(row.get("code")) == code:
                meta["seal_yi"] = round(float(row.get("seal_amount") or 0) / _YI, 2)
                meta["limit_up"] = True
                break

    keywords = topic_keywords or ["机器人", "人形", "灵巧手", "电池", "锂电", "光芯片", "CPO"]
    counts: Dict[str, int] = {k: 0 for k in keywords}
    for row in today_pool:
        reason = str(row.get("reason") or "")
        for kw in keywords:
            if kw in reason:
                counts[kw] = counts.get(kw, 0) + 1
    snap.topic_limit_up_counts = {k: v for k, v in counts.items() if v > 0}
    return snap


def evaluate_item(item: OpeningCheckItem, metrics: MetricSnapshot, name_to_code: Dict[str, str]) -> CheckResult:
    raw = item.raw
    action = item.action_hint or ""
    opportunity = any(k in action for k in ("低吸", "追涨", "候选", "回封"))
    skip_action = any(k in action for k in ("空手", "不接", "观望", "禁"))

    if ("昨涨停" in raw or "昨日" in raw and "涨停" in raw) and (
        "竞价均值" in raw or "涨停股" in raw or "竞价" in raw
    ):
        avg = metrics.prev_limit_up_avg_pct
        need_up_breadth = "涨家数" in raw and "跌家数" in raw
        breadth_ok = (
            metrics.up_count is not None
            and metrics.down_count is not None
            and metrics.up_count > metrics.down_count
        )
        if avg is None:
            return CheckResult(item, "unknown", "昨涨停股竞价均值：数据未取得", False, "")
        ge1 = "≥+1%" in raw or "≥1%" in raw or ">=+1%" in raw
        le0 = "≤0%" in raw or "<=0" in raw
        if ge1 and avg >= 1.0:
            det = f"昨涨停均涨幅 {_fmt_pct(avg)}（样本 {metrics.prev_limit_up_count} 只）"
            if need_up_breadth and not breadth_ok:
                return CheckResult(
                    item,
                    "partial",
                    det + f"；竞价宽度 {metrics.up_count}/{metrics.down_count} 未达标",
                    False,
                    "",
                )
            return CheckResult(item, "match", det, opportunity, action)
        if le0 and avg <= 0:
            return CheckResult(item, "match", f"昨涨停均涨幅 {_fmt_pct(avg)}", opportunity, action)
        return CheckResult(
            item,
            "miss",
            f"昨涨停均涨幅 {_fmt_pct(avg)}（未达本条阈值）",
            False,
            "",
        )

    if (
        metrics.up_count is not None
        and metrics.down_count is not None
        and "涨家数" in raw
        and "涨停股" not in raw
    ):
        ok = metrics.up_count > metrics.down_count
        det = f"涨 {metrics.up_count} / 跌 {metrics.down_count}"
        if ok and ">" in raw:
            return CheckResult(item, "match", det, opportunity, action)
        if not ok and ("≥" in raw or ">" in raw):
            return CheckResult(item, "miss", det, False, "")

    for name in item.stock_names:
        quote = metrics.stock_quotes.get(name)
        if not quote and name in name_to_code:
            quote = metrics.stock_quotes.get(name)
        if not quote:
            continue
        pct = quote.get("change_pct")
        seal_yi = quote.get("seal_yi")
        if pct is None:
            continue

        if item.seal_yi_min is not None and "封单" in raw:
            if seal_yi is None:
                return CheckResult(item, "unknown", f"{name} 封单未取得（未在涨停池或未封板）", False, "")
            if seal_yi >= item.seal_yi_min:
                return CheckResult(
                    item,
                    "match",
                    f"{name} 竞价/现价封单 {seal_yi:.2f}亿 ≥ {item.seal_yi_min}亿",
                    not skip_action,
                    action,
                )
            if item.seal_yi_weak is not None and seal_yi < item.seal_yi_weak:
                return CheckResult(
                    item,
                    "match",
                    f"{name} 封单 {seal_yi:.2f}亿 < {item.seal_yi_weak}亿（偏弱信号）",
                    opportunity and "低吸" in action,
                    action,
                )
            return CheckResult(item, "partial", f"{name} 封单 {seal_yi:.2f}亿", False, "")

        if item.pct_high_open is not None and pct > item.pct_high_open:
            return CheckResult(
                item,
                "match",
                f"{name} 涨跌幅 {_fmt_pct(pct)}（高开> {item.pct_high_open}%）",
                False,
                action,
            )
        if item.pct_low_open_min is not None and item.pct_low_open_max is not None:
            lo, hi = sorted([item.pct_low_open_min, item.pct_low_open_max])
            if lo <= pct <= hi:
                return CheckResult(
                    item,
                    "match",
                    f"{name} 涨跌幅 {_fmt_pct(pct)}（落在低开试错区 {lo}%~{hi}%）",
                    opportunity and "低吸" in action,
                    action,
                )

    if item.limit_up_min_count and item.topic_keywords:
        total = sum(metrics.topic_limit_up_counts.get(k, 0) for k in item.topic_keywords)
        for kw in item.topic_keywords:
            total = max(total, metrics.topic_limit_up_counts.get(kw, 0))
        if total >= item.limit_up_min_count:
            return CheckResult(
                item,
                "match",
                f"主线涨停 {total} 家（阈值 ≥{item.limit_up_min_count}）",
                opportunity,
                action,
            )
        return CheckResult(
            item,
            "miss",
            f"主线涨停 {total} 家（未达 ≥{item.limit_up_min_count}）",
            False,
            "",
        )

    return CheckResult(
        item,
        "unknown",
        "未实现自动核对，请对照复盘稿人工判断",
        False,
        "",
    )