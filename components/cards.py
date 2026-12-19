# 홈과 업무 화면에서 사용하는 요약 카드와 KPI 카드의 표현을 담당합니다.
from collections.abc import Callable
from html import escape
from math import tau

import streamlit as st

from components.icons import icon_image, svg_url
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
    page: str | None,
    action: str,
    *,
    summary: str = "",
    note: str = "",
    days_until_start: int | None = None,
    events: tuple[tuple[str, str], ...] = (),
    extra_events: int = 0,
) -> None:
    icon, ghost, ink = {
        "prep": ("clip", "clip", "#2B1600"),
        "field": ("flag", "radar", "#FFFFFF"),
        "results": ("result", "result", "#FFFFFF"),
    }[key]
    with st.container(key=f"home-stage-{key}", gap=None):
        rows = "".join(
            f"<li><strong>{escape(name)}</strong><span>{escape(period)}</span></li>"
            for name, period in events
        )
        more = f'<li class="home-events-more">외 {extra_events}개</li>' if extra_events else ""
        event_list = f'<ul class="home-events">{rows}{more}</ul>' if rows else ""
        dday = f' <span class="home-stage-dday">D-{days_until_start}</span>' if days_until_start is not None else ""
        headline = f'<p class="home-stage-summary">{escape(summary)}{dday}</p>' if summary else ""
        supporting = f'<p class="home-stage-note">{escape(note)}</p>' if note else ""
        footer = (f'<div class="home-stage-action" aria-hidden="true">{escape(action)}'
                  f'{icon_image("arrow", 20, ink)}</div>') if page else ""
        st.html(
            '<div class="home-stage-content">'
            f'{icon_image(ghost, 230, ink, stroke="1.3", css_class="home-stage-ghost")}'
            f'<h2 class="home-stage-title"><span>{icon_image(icon, 26, ink)}</span>{escape(title)}</h2>'
            f'<p class="home-stage-value">{metric_value(count)}<small>{escape(unit)}</small></p>'
            f'{headline}{supporting}{event_list}'
            f'{footer}'
            '</div>'
        )
        if page:
            st.page_link(page, label=action, width="stretch")


def status_card(code: str, count: int | None, unit: str, page: str | None) -> None:
    status = DASHBOARD_STATUSES[code]
    icon = {"done": "check", "prog": "clock", "warn": "alert", "unk": "help"}[code]
    label = status.label if count is not None else f"{status.label} · 데이터 없음"
    arrow = icon_image("arrow", 18, "#B3BBCC") if page else ""
    with st.container(key=f"home-metric-{code}", gap=None):
        st.html(
            '<div class="home-metric-content">'
            f'<span class="home-metric-icon">{icon_image(icon, 22, "#FFFFFF")}</span>'
            f'<div><b>{metric_value(count)}</b><span>{escape(label)}</span></div>'
            f'{arrow}</div>'
        )
        if not page:
            return
        st.page_link(
            page,
            label=f"{status.label} · {metric_value(count)}{unit if count is not None else ' 데이터 없음'}",
            query_params={"status": code},
            width="stretch",
        )


def readiness_ring(percent: int | None, *, size: int, featured: bool = False) -> str:
    text = "데이터 없음" if percent is None else f"{percent}%"
    center = size / 2
    radius = center - 7
    length = tau * radius
    ink = "#2B1600" if featured else "#E07E00"
    fill = "#2B1600" if featured else "#FF9A1F"
    circle = f'<circle cx="{center}" cy="{center}" r="{radius}"'
    progress = (
        f'{circle} stroke="{fill}" stroke-linecap="round" '
        f'stroke-dasharray="{length * percent / 100} {length}" transform="rotate(-90 {center} {center})"/>'
        if percent else ""
    )
    url = svg_url(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" fill="none" stroke-width="9">'
        f'{circle} stroke="{ink}" stroke-opacity=".18"/>{progress}</svg>'
    )
    missing = " prep-ring-missing" if percent is None else ""
    return (
        f'<span class="prep-ring{missing}" role="img" aria-label="준비율 {text}" '
        f'style="--prep-ring-size:{size}px;--prep-ring-ink:{ink};--prep-ring-font:{size * .24}px">'
        f'<img src="{url}" width="{size}" height="{size}" alt=""><strong aria-hidden="true">{text}</strong></span>'
    )


def preparation_card(
    item: FestivalPreparation, percent: int | None, period: str,
    *, featured: bool, on_select: Callable[[str], None],
) -> None:
    festival = item.festival
    devices = sum(len(row.devices) for row in item.zones)
    installed = (
        f"{item.installed_zones}/{len(item.zones)} · {devices}대"
        if item.installed_zones is not None else None
    )
    metrics = (
        ("park", "관리 구역", len(item.zones) if item.zones else None, False),
        ("device", "장비 설치", installed, False),
        ("alert", "점검 필요", item.zones_needing_checks, bool(item.zones_needing_checks)),
        ("stats", "지난 회차 위반 의심", item.past_count, False),
    )
    ink = "#2B1600" if featured else "#0E1630"
    metric_cards = []
    for icon, label, value, warning in metrics:
        style = " prep-metric-warning" if warning else ""
        number = escape(str(value)) if value is not None else "데이터 없음"
        metric_cards.append(
            f'<div class="prep-metric{style}"><dt>{icon_image(icon, 16, "#B0141B" if warning else ink)}'
            f'{label}</dt><dd>{number}</dd></div>'
        )
    featured_key = "featured-" if featured else ""
    action = "준비할 일 보기"
    with st.container(key=f"prep-card-{featured_key}{festival['id']}", height="stretch", gap=None):
        st.html(
            '<div class="prep-card-content"><div class="prep-card-top">'
            f'<p class="prep-dday"><small>시작까지</small><b>D-{item.days_until_start}</b></p>'
            f'{readiness_ring(percent, size=110 if featured else 80, featured=featured)}</div>'
            f'<h2 class="prep-card-title">{escape(festival["name"])}</h2>'
            f'<p class="prep-card-meta">{icon_image("pin", 16, "#5A3300" if featured else "#596379")}'
            f'<span>{escape(festival["district"])} {escape(festival["venue"])} · {escape(period)}</span></p>'
            f'<dl class="prep-metrics">{"".join(metric_cards)}</dl>'
            f'<div class="prep-card-action" aria-hidden="true">{action}{icon_image("arrow", 18, ink)}</div></div>'
        )
        st.button(
            f"{action} · {festival['name']}",
            key=f"prep-open-{festival['id']}",
            on_click=on_select,
            args=(festival["id"],),
            width="stretch",
        )
