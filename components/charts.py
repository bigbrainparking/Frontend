# 운영 결과와 전체 통계에서 사용하는 차트의 표현을 담당합니다.
from collections.abc import Sequence
from html import escape

import altair as alt
import streamlit as st

from components.icons import icon_image


def _chart_style(chart: alt.Chart | alt.LayerChart) -> alt.Chart | alt.LayerChart:
    font = st.get_option("theme.font")
    return chart.configure(font=font).configure_axis(
        labelFont=font, titleFont=font,
        labelFontSize=12, titleFontSize=12, labelPadding=5,
        labelColor="#596379", titleColor="#0e1630", gridColor="#e3e7ef",
    ).configure_legend(labelFontSize=12, labelColor="#0e1630").configure_view(stroke=None)


def _stat_tip(label: str, count: int | None) -> str:
    value = f"{count:,}건" if count is not None else "데이터 없음"
    return f'tabindex="0" role="img" aria-label="{escape(label)} · {value}"'


def statistics_columns(items: Sequence[tuple[str, int | None]], *, weekly: bool) -> str:
    """원본의 첫 최댓값 강조 및 주간 수치 표시 규칙을 적용합니다."""
    if not any(value is not None for _, value in items):
        return '<div class="stats-empty">표시할 집계 데이터가 없습니다.</div>'
    peak = max(value for _, value in items if value is not None)
    first = next((i for i, (_, v) in enumerate(items) if peak and v == peak), None)
    columns = []
    for i, (label, value) in enumerate(items):
        tick = label if weekly else str(int(label.removesuffix("시")))
        tip = _stat_tip(f"{label} 주간" if weekly else label, value)
        height = max(2, 100 * value / peak) if value else 0
        marker = " stats-peak" if i == first else ""
        number = ""
        if value is None:
            number = "—"
        elif value and (i == first or (weekly and len(items) <= 8)):
            number = f"{value:,}"
        columns.append(
            f'<div class="stats-col{marker}" {tip}>'
            f'<div><i style="height:{height:.3f}%"><b>{number}</b></i></div>'
            f'<span>{escape(tick)}</span></div>'
        )
    return f'<div class="stats-columns">{"".join(columns)}</div>'


def statistics_rows(items: Sequence[tuple[str, int | None]]) -> str:
    if not items:
        return '<div class="stats-empty">표시할 데이터가 없어요</div>'
    peak = max((value for _, value in items if value is not None), default=0)
    rows = []
    for label, count in items:
        width = 100 * (count or 0) / (peak or 1)
        value = f"{count:,}" if count is not None else "—"
        rows.append(
            f'<div class="stats-row" {_stat_tip(label, count)}><span>{escape(label)}</span>'
            f'<div><i style="width:{width:.3f}%"></i></div><b>{value}</b></div>'
        )
    return f'<div class="stats-rows">{"".join(rows)}</div>'


def statistics_stack(items: Sequence[tuple[str, int, str]]) -> str:
    if not items:
        return '<div class="stats-empty">표시할 확인 상태 집계가 없습니다.</div>'
    total = sum(count for _, count, _ in items)
    bars, rows = [], []
    for (label, count, color), icon in zip(items, ("check", "clock", "alert"), strict=True):
        tip = _stat_tip(label, count)
        percent = (200 * count + total) // (2 * total) if total else 0
        if count:
            bars.append(f'<i style="flex:{count};background:{color}" {tip}></i>')
        rows.append(
            f'<div class="stats-status" {tip}><span style="background:{color}">'
            f'{icon_image(icon, 13, "#fff")}</span>{escape(label)}'
            f'<b>{count:,}건</b><em>{percent}%</em></div>'
        )
    return f'<div class="stats-stack">{"".join(bars)}</div>{"".join(rows)}'


def render_report_bars(
    items: Sequence[tuple[str, int]], *, category: str,
) -> None:
    """종료 보고서의 막대와 최댓값을 같은 원천 데이터로 그립니다."""
    if not items:
        st.caption("표시할 집계 데이터가 없습니다.")
        return
    peak = max(count for _, count in items)
    if not peak:
        st.caption("조회 범위의 위반 의심 탐지 0건")
    peak_index = next(index for index, (_, count) in enumerate(items) if count == peak)
    rows = [
        {"항목": label, "탐지 건수": count, "강조": peak > 0 and index == peak_index}
        for index, (label, count) in enumerate(items)
    ]
    daily = category == "일자"
    axis = alt.Axis(domain=False, ticks=False, grid=False, labelAngle=0, labelFontWeight=600,
                    labelPadding=6, labelOverlap="greedy")
    source = alt.Chart(alt.Data(values=rows)).encode(
        x=alt.X("항목:N", title=None, sort=[label for label, _ in items], axis=axis,
                scale=alt.Scale(type="band", paddingInner=0.06)),
        y=alt.Y("탐지 건수:Q", axis=None, scale=alt.Scale(domain=[0, peak * 1.16 or 1], nice=False)),
        tooltip=[alt.Tooltip("항목:N", title=category), alt.Tooltip("탐지 건수:Q", title="위반 의심(건)")],
    )
    annotation = source.mark_text(dy=-10, color="#0E1630", fontWeight=700, fontSize=13).encode(
        text="탐지 건수:Q"
    )
    if not daily:
        annotation = annotation.transform_filter("datum['강조']")
    bars = source.mark_bar(
        cornerRadiusEnd=6, width=alt.ExprRef(expr="min(40, bandwidth('x') * 0.9)"),
    ).encode(
        color=alt.condition("datum['강조']", alt.value("#0C9467"), alt.value("#67BFA3")),
    )
    chart = _chart_style((bars + annotation).properties(background="#ffffff"))
    st.altair_chart(chart, width="stretch", height=162, theme=None)


def render_report_stacked_days(rows: Sequence[tuple[str, int, int, int, int]]) -> None:
    """(일자, 총계, 완료, 확인중, 미처리) 누적 막대입니다. 합계는 전달받은 총계를 표시합니다."""
    states = ("확인 완료", "확인중", "미처리")
    values = [
        {"일자": day, "상태": state, "건수": count, "순서": order, "총계": total}
        for day, total, *counts in rows for order, (state, count) in enumerate(zip(states, counts, strict=True))
    ]
    peak = max((max(row[1], sum(row[2:])) for row in rows), default=0)
    x = alt.X("일자:N", title=None, sort=[row[0] for row in rows],
              scale=alt.Scale(type="band", paddingInner=0.06),
              axis=alt.Axis(domain=False, ticks=False, grid=False, labelAngle=0, labelFontWeight=600,
                            labelPadding=6, labelOverlap="greedy"))
    scale = alt.Scale(domain=[0, peak * 1.16 or 1], nice=False)
    layers = alt.Chart(alt.Data(values=values)).mark_bar(
        stroke="#ffffff", strokeWidth=1, width=alt.ExprRef(expr="min(40, bandwidth('x') * 0.9)"),
    ).encode(
        x=x, y=alt.Y("건수:Q", axis=None, scale=scale, stack="zero"), order="순서:Q",
        color=alt.Color("상태:N", scale=alt.Scale(domain=states, range=["#0c9467", "#f2a20c", "#e0343a"]),
                        legend=alt.Legend(title=None, orient="top", direction="horizontal")),
        tooltip=["일자:N", "상태:N", alt.Tooltip("건수:Q", title="건수"),
                 alt.Tooltip("총계:Q", title="위반 의심 총계")],
    )
    if len(rows) <= 14:  # More labels than this collide; the tooltip and table keep every value.
        totals = alt.Data(values=[{"일자": row[0], "총계": row[1]} for row in rows])
        layers += alt.Chart(totals).mark_text(
            dy=-10, color="#0E1630", fontWeight=700, fontSize=13,
        ).encode(x=x, y=alt.Y("총계:Q", axis=None, scale=scale), text="총계:Q")
    chart = _chart_style(layers.properties(background="#ffffff"))
    st.altair_chart(chart, width="stretch", height=190, theme=None)


def render_report_zone_bars(items: Sequence[tuple[str, int | None]]) -> None:
    """구역명을 자연스럽게 줄바꿈하고 건수와 막대를 같은 행 항목에 표시합니다."""
    if not items:
        st.caption("표시할 집계 데이터가 없습니다.")
        return
    peak = max((count for _, count in items if count is not None), default=0)
    rows = []
    for name, count in items:
        value = "집계 없음" if count is None else f"{count:,}건"
        width = 100 * (count or 0) / (peak or 1)
        rows.append(
            f'<li><span>{escape(name)}</span>'
            f'<div aria-hidden="true"><i style="width:{width:.2f}%"></i></div>'
            f'<strong>{value}</strong></li>'
        )
    st.html(f'<ul class="res-zones" aria-label="구역별 위반 의심 탐지">{"".join(rows)}</ul>')
