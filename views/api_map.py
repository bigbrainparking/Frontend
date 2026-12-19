"""Shared public map view. Authentication and navigation live in the calling app."""
import os
from html import escape
from pathlib import Path

import streamlit as st

from data.api_repository import RADIUS, fields, number, require, timestamp

COLORS = {"부족": "#D62D43", "혼잡": "#C55B00", "여유": "#008361", "정보없음": "#626E83"}
_JS = Path(__file__).resolve().parents[1] / "components" / "kakao_map.js"
_canvas = st.components.v2.component(
    "parking_kakao_map",
    html='<div class="parking-kakao-map" aria-label="행사장과 주변 주차장">카카오맵을 불러오는 중입니다.</div>',
    js=_JS.read_text(encoding="utf-8"),
    isolate_styles=False,
    css="""
    .parking-kakao-map {height:var(--mgmt-map-height,540px);width:100%;overflow:hidden;
        border-radius:22px;color:#0d1838;background:#e1eaf6}
    .parking-kakao-map .parking-kakao-pin, .parking-kakao-map .parking-kakao-venue {
        box-shadow:0 3px 9px #0d183852;border:2px solid white;color:white;
        font:700 14px/1 Pretendard,sans-serif;border-radius:20px}
    .parking-kakao-map .parking-kakao-pin {height:30px;width:30px;padding:0;cursor:pointer}
    .parking-kakao-map .parking-kakao-pin:is(:hover,:focus-visible,[aria-pressed="true"]) {
        outline:3px solid #0d1838;transform:scale(1.18)}
    .parking-kakao-map .parking-kakao-venue {background:#0d1838;padding:10px 14px;white-space:nowrap}
    """,
)


def lots_for_map(geo, festival_id):
    if "festival" in geo:
        fields(geo["festival"], int, "festival_id")
        require(geo["festival"]["festival_id"] == festival_id)
    require(geo.get("radius_m", RADIUS) == RADIUS)
    lots = {}
    for feature in geo["features"]:
        p = feature["properties"]
        fields(p, int, "lot_id")
        fields(p, str, "name status")
        fields(p, int, "disabled_spaces disabled_occupied disabled_free additional_needed", nullable=True)
        fields(p, bool, "disabled_estimated")
        require("distance_m" in p and (p["distance_m"] is None or number(p["distance_m"])))
        require(p["lot_id"] not in lots)
        timestamp(p.get("observed_at"))
        lots[p["lot_id"]] = {**p, "coords": feature["geometry"]["coordinates"]}
    return lots


def _value(value, unit):
    return "데이터 없음" if value is None else f"{value:,}{unit}"


def _details(lot):
    distance = _value(lot["distance_m"], "m")
    color = COLORS.get(lot["status"], COLORS["정보없음"])
    st.html(f'<p class="mgmt-detail-kicker" style="color:{color}">{escape(lot["status"])}'
            f' · 행사장에서 {distance}</p><div class="mgmt-panel-title"><h2>{escape(lot["name"])}</h2></div>')
    if isinstance(lot.get("address"), str):
        st.html(f'<p class="mgmt-card-label">{escape(lot["address"])}</p>')
    labels = [("장애인전용" + (" (추정)" if lot["disabled_estimated"] else ""), "disabled_spaces"),
              ("사용", "disabled_occupied"), ("빈 면", "disabled_free"), ("추가 필요", "additional_needed")]
    cells = "".join(f'<div><dt>{label}</dt><dd>{_value(lot[key], "면")}</dd></div>' for label, key in labels)
    st.html(f'<dl class="mgmt-device-info">{cells}</dl>')
    observed = timestamp(lot.get("observed_at"))
    st.caption(f"관측 시각 {observed:%Y-%m-%d %H:%M} KST" if observed else "관측 시각 정보 없음")


def select_marker(component_key, picker, lots):
    lot_id = st.session_state.get(component_key, {}).get("lot")
    if type(lot_id) is int and lot_id in lots:
        st.session_state[picker] = lot_id


def render_workspace(festival, at, lots, *, field=False, zones=None, map_failed=False):
    context = f"{'field' if field else 'map'}-{festival['festival_id']}-{at:%Y%m%d%H%M}"
    picker, component_key = f"lot-{context}", f"kakao-{context}"
    by_zone = {row["lot_id"]: row for row in zones or []}
    choices = {**by_zone, **{i: lot for i, lot in lots.items() if i not in by_zone}}
    selected = st.session_state.get(picker)
    if selected not in choices:
        selected = next(iter(choices), None)
        st.session_state[picker] = selected
    grid = st.container(key="field-grid" if field else "management-map-workspace")
    left, right = grid.columns([1.4 if field else 1.8, 1], gap="small")
    with left, st.container(key="field-map-card" if field else "management-map-canvas", gap=None):
        sdk_key = os.getenv("KAKAO_MAP_JS_KEY", "").strip()
        lon, lat = festival["lon"], festival["lat"]
        if map_failed:
            st.info("지도를 표시할 수 없습니다.")
        elif not sdk_key:
            st.warning("KAKAO_MAP_JS_KEY가 설정되지 않았습니다. 목록에서 주차장 정보를 확인할 수 있습니다.")
        elif lon is None or lat is None or not (-180 <= lon <= 180 and -90 <= lat <= 90):
            st.info("행사장 좌표가 없어 지도를 표시할 수 없습니다.")
        else:
            markers = [dict(id=i, name=p["name"], coords=p["coords"], status=p["status"],
                            color=COLORS.get(p["status"], COLORS["정보없음"])) for i, p in lots.items()]
            _canvas(key=component_key, height="content", width="stretch",
                    data=dict(sdkKey=sdk_key, center=[lon, lat], radius=RADIUS, context=context,
                              name=festival["short_name"], lots=markers, selected=selected),
                    on_lot_change=lambda: select_marker(component_key, picker, lots))
    with right, st.container(key="management-map-detail"):
        if field and zones == []:
            st.info("축제 반경 안에 관리 구역이 없습니다.")
        if field and by_zone:
            from views.api_zones import priority, zone_detail

            chosen = st.selectbox("주차장 선택", list(choices), key=picker, label_visibility="collapsed",
                                  format_func=lambda i: f"{choices[i]['name'] or '데이터 없음'} · #{i}")
            if chosen in by_zone:
                zone_detail(by_zone[chosen], COLORS[by_zone[chosen]["status"]])
                if chosen not in lots and not map_failed:
                    st.caption("이 구역의 지도 마커가 없습니다.")
            else:
                st.caption("선택한 주차장의 관리 구역 데이터 없음")
            priority(zones, picker, chosen, COLORS)
            return
        if map_failed:
            return
        st.html(f'<div class="mgmt-panel-title"><h2>주차장 상세</h2>'
                f'<p>{escape(festival["short_name"])} · {RADIUS}m 내 {len(lots)}곳</p></div>')
        if lots:
            chosen = st.selectbox("주차장 선택", list(lots), key=picker,
                                  format_func=lambda i: f"{lots[i]['name']} · #{i}")
            _details(lots[chosen])
        else:
            st.info("반경 안에 조회된 주차장이 없습니다.")
        st.divider()
        for status, color in COLORS.items():
            count = sum(p["status"] == status for p in lots.values())
            st.html(f'<div style="display:flex;justify-content:space-between;font-size:14px">'
                    f'<span><b style="color:{color}">●</b> {status}</span><b>{count}곳</b></div>')


@st.fragment
def _workspace(festival, at, lots):
    render_workspace(festival, at, lots)


def render_map(repo, festival, at):
    with st.container(key="management-map-page"):
        st.html('<div class="mgmt-heading"><h1>관리 지도</h1>'
                f'<p>{escape(festival["name"])} · {at:%Y-%m-%d %H:%M} KST · 반경 {RADIUS}m</p></div>')
        geo = repo.festival_map(festival["festival_id"], at, RADIUS)
        _workspace(festival, at, lots_for_map(geo, festival["festival_id"]))
