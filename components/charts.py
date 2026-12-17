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
    daily = category == "일자"
    axis = alt.Axis(domain=False, ticks=False, grid=False, labelAngle=0, labelFontWeight=600,
                    labelPadding=6, labelOverlap="greedy")
    source = alt.Chart(alt.Data(values=rows)).encode(
        x=alt.X("항목:N", title=None, sort=[label for label, _ in items], axis=axis,
                scale=alt.Scale(type="band", paddingInner=0.06)),
        y=alt.Y("탐지 건수:Q", axis=None, scale=alt.Scale(domain=[0, peak * 1.16 or 1], nice=False)),
        tooltip=[alt.Tooltip("항목:N", title=category), alt.Tooltip("탐지 건수:Q", title="위반 의심(건)")],
    )
    annotation = source.mark_text(dy=-10, color="#0E1630", fontWeight=800, fontSize=13).encode(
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
