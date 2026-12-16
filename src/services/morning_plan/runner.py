# -*- coding: utf-8 -*-
"""Generate morning plan from prior review + 9:25 snapshot."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional, Tuple
from zoneinfo import ZoneInfo

from src.services.morning_plan.evaluator import CheckResult, collect_metrics, evaluate_item
from src.services.morning_plan.parser import (
    OpeningCheckItem,
    extract_default_mode,
    extract_ladder_name_codes,
    extract_name_code_map,
    extract_opening_checklist,
    load_prior_review,
)

logger = logging.getLogger(__name__)
_SH = ZoneInfo("Asia/Shanghai")
REPORTS_DIR = Path(__file__).resolve().parents[3] / "reports"


def _session_yyyymmdd() -> str:
    return datetime.now(_SH).strftime("%Y%m%d")


def _build_hithink_fetcher(config: Any) -> Any:
    from data_provider.hithink_fetcher import HithinkFetcher

    api_key = getattr(config, "hithink_api_key", None)
    if not api_key:
        raise RuntimeError("HITHINK_FINANCE_API_KEY is required for morning plan snapshots")
    return HithinkFetcher(api_key=api_key)


def render_morning_plan_markdown(
    session_date: str,
    review_date: str,
    review_path: str,
    default_mode: str,
    metrics_summary: str,
    results: List[CheckResult],
) -> str:
    lines = [
        f"[dsa-market-region]: # (cn)",
        "",
        f"# 早盘计划 {session_date}",
        "",
        f"- 生成时刻：{datetime.now(_SH).strftime('%Y-%m-%d %H:%M:%S')}（Asia/Shanghai）",
        f"- 依据复盘：`{Path(review_path).name}`（交易日 {review_date}）",
    ]
    if default_mode:
        lines.append(f"- 复盘默认动作：**{default_mode}**")
    lines.extend(["", "## 符合复盘机会", ""])
    opps = [r for r in results if r.is_opportunity and r.status in ("match", "partial")]
    if opps:
        for r in opps:
            lines.append(f"- **{r.opportunity_action or r.item.action_hint}** — {r.detail}")
            lines.append(f"  - 核对条：{r.item.raw}")
    else:
        lines.append("- 当前快照下 **无自动判定为「符合」的机会**；以复盘默认动作与观望条件为准。")
    lines.extend(["", "## 开盘核对明细", ""])
    for r in results:
        flag = {"match": "✅", "partial": "⚠️", "miss": "❌", "unknown": "❓"}.get(r.status, "❓")
        lines.append(f"- {flag} {r.detail}")
        lines.append(f"  - 复盘条目：{r.item.raw}")
    lines.extend(["", "## 数据快照", "", metrics_summary, ""])
    lines.append("_以上为程序根据前日复盘条目与当时行情快照的自动核对，不构成投资建议。_")
    return "\n".join(lines)


def run_morning_plan(
    config: Any,
    *,
    session_date: Optional[str] = None,
    send_notification: bool = True,
) -> Tuple[str, Path]:
    session = session_date or _session_yyyymmdd()
    review_date, review_text, review_path = load_prior_review(session)
    checklist = extract_opening_checklist(review_text)
    if not checklist:
        raise RuntimeError(f"no opening checklist in prior review {review_path}")

    fetcher = _build_hithink_fetcher(config)
    name_to_code = extract_name_code_map(review_text)
    name_to_code.update(
        extract_ladder_name_codes(review_text, fetcher=fetcher, review_date=review_date)
    )
    default_mode = extract_default_mode(review_text)
    stock_names: List[str] = []
    topic_kw: List[str] = []
    for item in checklist:
        stock_names.extend(item.stock_names)
        topic_kw.extend(item.topic_keywords)
    metrics = collect_metrics(
        fetcher,
        review_date,
        name_to_code,
        list(dict.fromkeys(stock_names)),
        list(dict.fromkeys(topic_kw)),
    )

    results = [evaluate_item(item, metrics, name_to_code) for item in checklist]

    metric_lines = [
        f"- {metrics.index_name} 涨跌幅：{_pct(metrics.index_change_pct)}",
        f"- 涨跌家数：涨 {metrics.up_count} / 跌 {metrics.down_count}",
        f"- 涨跌停（快照）：涨停 {metrics.limit_up_count} / 跌停 {metrics.limit_down_count}",
        f"- 昨涨停股（{review_date}）今日均涨幅：{_pct(metrics.prev_limit_up_avg_pct)}（{metrics.prev_limit_up_count} 只）",
    ]
    if metrics.topic_limit_up_counts:
        metric_lines.append(
            "- 今日涨停题材计数：" + "；".join(f"{k}{v}家" for k, v in metrics.topic_limit_up_counts.items())
        )
    for name, q in metrics.stock_quotes.items():
        seal = q.get("seal_yi")
        extra = f"，封单 {seal:.2f}亿" if seal is not None else ""
        metric_lines.append(f"- {name}（{q.get('code')}）：{_pct(q.get('change_pct'))}{extra}")

    body = render_morning_plan_markdown(
        session,
        review_date,
        review_path,
        default_mode,
        "\n".join(metric_lines),
        results,
    )

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = REPORTS_DIR / f"morning_plan_{session}.md"
    out_path.write_text(body, encoding="utf-8")
    logger.info("[MorningPlan] saved: %s", out_path)

    if send_notification:
        _notify(config, body, session)
    return body, out_path


def _pct(v: Optional[float]) -> str:
    if v is None:
        return "—"
    return f"{'+' if v >= 0 else ''}{v:.2f}%"


def _notify(config: Any, content: str, session: str) -> None:
    from src.notification import NotificationService

    notifier = NotificationService()
    title = f"【早盘计划】{session} 09:25"
    payload = f"{title}\n\n{content}"
    if len(payload) > 18000:
        payload = payload[:18000] + "\n\n…(内容过长已截断，请打开 reports/morning_plan 文件)"
    ok = notifier.send(
        payload,
        route_type="morning_plan",
        dedup_key=f"morning_plan:{session}",
    )
    if ok:
        logger.info("[MorningPlan] notification dispatched")
    else:
        logger.warning(
            "[MorningPlan] notification not sent; configure DINGTALK_WEBHOOK_URL or other channels"
        )