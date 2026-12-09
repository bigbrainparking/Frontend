# 운영 결과와 전체 통계에서 사용하는 차트의 표현을 담당합니다.
from collections.abc import Sequence
from html import escape

import altair as alt
import streamlit as st


def _chart_style(chart: alt.Chart | alt.LayerChart) -> alt.Chart | alt.LayerChart:
    return chart.configure_axis(
        labelFontSize=12, titleFontSize=12, labelPadding=5,
        labelColor="#596379", titleColor="#0e1630", gridColor="#e3e7ef",
    ).configure_legend(labelFontSize=12, labelColor="#0e1630").configure_view(stroke=None)


def render_count_bars(
    items: Sequence[tuple[str, int | None]], *, category: str, horizontal: bool = False,
    color: str = "#0c9467", height: int | None = None,
) -> None:
    if not any(count is not None for _, count in items):
        st.caption("표시할 집계 데이터가 없습니다.")
        return
    labels = [label for label, _ in items]
    chart = alt.Chart(alt.Data(values=[{"항목": label, "탐지 건수": count} for label, count in items]))
    label_axis = alt.Axis(
        labelLimit=210, labelAngle=0 if horizontal or len(labels) <= 6 else -35,
        labelOverlap=False if horizontal else "greedy",
    )
    count_axis = alt.Axis(tickMinStep=1)
    if horizontal:
        chart = chart.encode(
            x=alt.X("탐지 건수:Q", axis=count_axis),
            y=alt.Y("항목:N", title=category, sort=labels, axis=label_axis),
        )
    else:
        chart = chart.encode(
            x=alt.X("항목:N", title=category, sort=labels, axis=label_axis),
            y=alt.Y("탐지 건수:Q", axis=count_axis),
        )
    st.altair_chart(
        _chart_style(chart.mark_bar(color=color).encode(
            tooltip=[alt.Tooltip("항목:N", title=category), "탐지 건수:Q"]
        )),
        width="stretch", height=height if height is not None else (max(150, len(items) * 30) if horizontal else 205),
    )


def render_status_stack(items: Sequence[tuple[str, int, str]]) -> None:
    """확인 상태를 원본처럼 누적 막대와 건수로 비교합니다."""
    if not items:
        st.caption("표시할 확인 상태 집계가 없습니다.")
        return
    names = [label for label, _, _ in items]
    colors = [color for _, _, color in items]
    if any(count for _, count, _ in items):
        chart = alt.Chart(alt.Data(values=[
            {"상태": label, "건수": count, "순서": index}
            for index, (label, count, _) in enumerate(items)
        ])).mark_bar(size=24).encode(
            x=alt.X("건수:Q", stack="zero", title="건수(건)", axis=alt.Axis(tickMinStep=1)),
            color=alt.Color(
                "상태:N", scale=alt.Scale(domain=names, range=colors),
                legend=alt.Legend(title=None, orient="bottom"),
            ),
            order=alt.Order("순서:Q"),
            tooltip=["상태:N", "건수:Q"],
        )
        st.altair_chart(_chart_style(chart), width="stretch", height=45)
    for column, (label, count, _) in zip(st.columns(len(items), gap="small"), items, strict=True):
        with column, st.container(gap=None):
            st.markdown(f"**{count}건**")
            st.caption(label)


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
    axis = alt.Axis(domain=False, ticks=False, labelAngle=0, labelLimit=75, labelOverlap="greedy")
    counts = alt.Axis(domain=False, ticks=False, tickMinStep=1, gridOpacity=.65)
    scale = alt.Scale(domain=[0, peak * 1.19 or 1])
    tooltip = [alt.Tooltip("항목:N", title=category), alt.Tooltip("탐지 건수:Q", title="위반 의심(건)")]
    source = alt.Chart(alt.Data(values=rows)).encode(
        x=alt.X("항목:N", title=None, sort=[label for label, _ in items], axis=axis),
        y=alt.Y("탐지 건수:Q", title="위반 의심(건)", axis=counts, scale=scale),
        tooltip=tooltip,
    )
    annotation = source.mark_text(dy=-7, color="#08623f", fontWeight=700).transform_filter(
        "datum['강조']"
    ).encode(text="탐지 건수:Q")
    bar_width = 44 if len(items) <= 3 else alt.RelativeBandSize(band=.76)
    bars = source.mark_bar(cornerRadiusEnd=3, width=bar_width).encode(
        color=alt.condition("datum['강조']", alt.value("#087852"), alt.value("#a6d9c8")),
    )
    chart = _chart_style((bars + annotation).properties(background="#ffffff"))
    st.altair_chart(chart, width="stretch", height=156)


def render_report_zone_bars(items: Sequence[tuple[str, int | None]]) -> None:
    """구역명을 자연스럽게 줄바꿈하고 건수와 막대를 같은 행 항목에 표시합니다."""
    if not items:
        st.caption("표시할 집계 데이터가 없습니다.")
        return
    peak = max((count for _, count in items if count is not None), default=0)
    peak_index = next((index for index, (_, count) in enumerate(items) if count == peak > 0), None)
    rows = []
    for index, (name, count) in enumerate(items):
        value = "집계 없음" if count is None else f"{count:,}건"
        marker = " class=\"report-zone-peak\"" if index == peak_index else ""
        description = escape(f"{name} · 위반 의심 {value}", quote=True)
        bar = ""
        if count is not None:
            width = 100 * count / (peak or 1)
            bar = f'<div class="report-zone-track" aria-hidden="true"><span style="width:{width:.2f}%"></span></div>'
        rows.append(
            f'<li{marker} title="{description}"><div class="report-zone-label">'
            f'<span>{escape(name)}</span><strong>{value}</strong></div>{bar}</li>'
        )
    st.html(f'<ul class="report-zone-bars" aria-label="구역별 위반 의심 탐지">{"".join(rows)}</ul>')
