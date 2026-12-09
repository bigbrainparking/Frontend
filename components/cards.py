# 홈과 업무 화면에서 사용하는 요약 카드와 KPI 카드의 표현을 담당합니다.
from collections.abc import Callable
from html import escape

import streamlit as st

from components.status import DASHBOARD_STATUSES, metric_value
from domain.operations import FestivalPreparation


def field_numbers(values: tuple[tuple[str, int | str, str, str], ...]) -> str:
    cells = "".join(
        f'<div class="field-number-{tone}"><dt>{escape(label)}</dt>'
        f'<dd>{escape(str(value))}<small>{escape(unit)}</small></dd></div>'
        for label, value, unit, tone in values
    )
    return f'<dl class="field-numbers">{cells}</dl>'


def stage_card(
    key: str,
    title: str,
    count: int,
    unit: str,
    page: str,
    action: str,
    *,
    summary: str = "",
    note: str = "",
    note_detail: str = "",
    events: tuple[tuple[str, str], ...] = (),
    extra_events: int = 0,
) -> None:
    with st.container(key=f"home-stage-{key}"):
        rows = "".join(
            f"<li><strong>{escape(name)}</strong><span>{escape(period)}</span></li>"
            for name, period in events
        )
        event_list = f'<ul class="home-events">{rows}</ul>' if rows else ""
        more = f'<p class="home-stage-note">외 {extra_events}개</p>' if extra_events else ""
        headline = f'<p class="home-stage-summary">{escape(summary)}</p>' if summary else ""
        supporting = f'<p class="home-stage-note">{escape(note)}</p>' if note else ""
        detail = f'<p class="home-stage-note home-stage-note-detail">{escape(note_detail)}</p>' if note_detail else ""
        st.html(
            f'<div class="home-stage-content"><h2 class="home-stage-title">{escape(title)}</h2>'
            f'<p class="home-stage-value">{metric_value(count)}<small>{escape(unit)}</small></p>'
            f'<div class="home-stage-details">{headline}{supporting}{detail}{event_list}{more}</div></div>'
        )
        st.page_link(page, label=action, icon=":material/arrow_forward:", width="stretch")


def status_card(code: str, count: int | None, unit: str, page: str) -> None:
    status = DASHBOARD_STATUSES[code]
    suffix = escape(unit) if count is not None else "데이터 없음"
    with st.container(key=f"home-metric-{code}", gap=None):
        st.html(
            '<div class="home-metric-content"><div class="home-metric-heading">'
            f'<h2 class="home-metric-title">{escape(status.label)}</h2>'
            f'<span class="home-metric-icon" aria-hidden="true">{escape(status.symbol)}</span>'
            '</div><div class="home-metric-bottom">'
            f'<p class="home-metric-value">{metric_value(count)}<small>{suffix}</small></p>'
            '<span class="home-metric-arrow" aria-hidden="true">→</span></div></div>'
        )
        st.page_link(
            page,
            label=f"{status.label} · {metric_value(count)}{unit if count is not None else ' 데이터 없음'}",
            query_params={"status": code},
            width="stretch",
        )


def readiness_ring(percent: int | None) -> str:
    text = "데이터 없음" if percent is None else f"{percent}%"
    return (
        f'<span class="prep-ring" style="--prep-progress: {percent or 0}%">'
        f'<span><span>준비율</span><strong>{text}</strong></span></span>'
    )


def preparation_card(
    item: FestivalPreparation, percent: int | None, period: str,
    *, featured: bool, on_select: Callable[[str], None],
) -> None:
    festival = item.festival
    installed = (
        f"{item.installed_zones}/{len(item.zones)}"
        if item.installed_zones is not None else None
    )
    metrics = (
        ("관리 구역", len(item.zones) if item.zones else None, "곳", False),
        ("장비 설치", installed, "곳", False),
        ("점검 필요", item.zones_needing_checks, "곳", bool(item.zones_needing_checks)),
        ("지난 회차 위반 의심", item.past_count, "건", False),
    )
    metric_cards = []
    for label, value, unit, warning in metrics:
        style = " prep-metric-warning" if warning else ""
        number = (
            '<dd class="prep-metric-missing">데이터 없음</dd>' if value is None
            else f'<dd>{value}<small>{unit}</small></dd>'
        )
        metric_cards.append(f'<div class="prep-metric{style}"><dt>{label}</dt>{number}</div>')
    featured_key = "featured-" if featured else ""
    heading = "가장 가까운 축제" if featured else "시작까지"
    with st.container(key=f"prep-card-{featured_key}{festival['id']}", height="stretch", gap="small"):
        st.html(
            '<div class="prep-card-content"><div class="prep-card-top">'
            f'<p class="prep-dday"><small>{heading}</small>D-{item.days_until_start}</p>'
            f'{readiness_ring(percent)}</div>'
            '<div class="prep-card-identity">'
            f'<h2 class="prep-card-title">{escape(festival["name"])}</h2>'
            f'<p class="prep-card-meta">{escape(festival["district"])} · {escape(festival["venue"])}</p>'
            f'<p class="prep-card-period">행사 기간 {escape(period)}</p></div>'
            f'<dl class="prep-metrics">{"".join(metric_cards)}</dl></div>'
        )
        st.button(
            "준비할 일 보기",
            key=f"prep-open-{festival['id']}",
            icon=":material/arrow_forward:",
            help=festival["name"],
            on_click=on_select,
            args=(festival["id"],),
            width="stretch",
        )
