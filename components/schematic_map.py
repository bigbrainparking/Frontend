# 원본 좌표를 사용하는 읽기 전용 및 클릭 가능한 시연용 개략도입니다.
from collections.abc import Callable
from html import escape
from unicodedata import east_asian_width

import streamlit as st

from components.status import MAP_ZONE_LABELS, device_status_label
from domain.models import Device, DeviceSnapshot, Festival, ParkingZone
from domain.operations import FestivalPreparation, FieldZone

# 원본 SVG의 하천과 도로 배경을 재사용합니다.
RIVERS = (
    "M150,20 C190,140 110,240 150,360 S110,560 230,700",
    "M880,600 C780,540 720,470 650,440 S540,380 470,300 S380,220 330,170",
)
ROADS = (
    "M40,250 C300,228 600,250 960,300",
    "M480,40 C470,250 520,450 560,700",
    "M200,480 C400,525 650,525 900,455",
    "M330,90 C420,330 300,520 380,690",
)
DISTRICT_SHAPES = (
    "40,140 330,90 380,260 360,450 300,600 70,560 20,330",
    "330,90 520,60 760,50 940,170 900,360 690,300 560,270 380,260",
    "380,260 560,270 600,450 450,480 360,450",
    "560,270 690,300 900,360 820,520 600,450",
    "360,450 450,480 600,450 820,520 700,640 420,660 300,600",
)
DISTRICT_LABELS = (
    ("광산구", 170, 250), ("북구", 760, 140), ("서구", 520, 400),
    ("동구", 640, 330), ("남구", 580, 620),
)
DISTRICT_FILLS = ("#e3ebf8", "#e8eef9", "#dfe8f6", "#e5ecfa", "#e1e9f7")

MAP_CAPTION = "시연용 지도 · 실제 위치와 축척은 다릅니다."
FIELD_MARKERS = {
    "urgent": ("#e0343a", "!", "#b0141b"),
    "prog": ("#f2a20c", "…", "#7e4e00"),
    "ok": ("#12a46e", "✓", "#08623f"),
    "unknown": ("#8a94a6", "?", "#4a5468"),
}
FIELD_MARKER_SCALE = 300 / 800 * 1.3
MANAGEMENT_MARKERS = {
    **FIELD_MARKERS,
    "prep": ("#ff9a1f", "", "#844500"),
    "ended": ("#6b7a99", "", "#3f4a64"),
}
MapZone = tuple[ParkingZone, list[Device], str]
Box = tuple[int, int, int, int]
MapSelection = tuple[str, str]
Venue = tuple[Festival, str]

_interactive_map = st.components.v2.component(
    "parking_schematic_map",
    html='<div class="map-surface"></div>',
    css="""
    .map-surface > svg {
        display: block;
        width: 100%;
        height: auto;
        border-radius: .75rem;
        background: #d3dfef;
        font-family: var(--dashboard-font, "Malgun Gothic", "Noto Sans KR", sans-serif);
    }
    [data-marker-kind] { cursor: pointer; }
    .zone-outline, .zone-label, .zone-link { pointer-events: none; }
    .zone-outline { visibility: hidden; }
    [data-marker-kind]:is(:hover, :focus-visible, [aria-pressed="true"]) .zone-outline {
        visibility: visible;
    }
    [data-marker-kind]:hover .zone-outline {
        stroke: var(--dashboard-muted, #596379);
        stroke-width: 1.5px;
    }
    [data-marker-kind][aria-pressed="true"] .zone-outline {
        stroke: var(--dashboard-focus, #2959c3);
        stroke-width: 2px;
    }
    [data-marker-kind]:focus-visible .zone-outline {
        stroke: var(--dashboard-focus, #2959c3);
        stroke-width: 2px;
        stroke-dasharray: 3px 2px;
    }
    [data-marker-kind]:focus-visible { outline: none; }
    [data-zone-id][aria-pressed="true"] .zone-label-box { fill: #e4efff; stroke: #1f5bff; }
    .map-field .zone-halo, .map-field .zone-keyboard-ring { visibility: hidden; pointer-events: none; }
    /* SVG focus outlines enclose the whole group, including its offset label. */
    .map-field [data-zone-id]:focus { outline: none; }
    .map-field [data-zone-id][aria-pressed="true"] .zone-halo { visibility: visible; }
    .map-field [data-zone-id][aria-pressed="true"] .zone-outline {
        stroke: #0e1630;
        stroke-dasharray: 4 3;
    }
    .map-field [data-zone-id]:focus-visible .zone-keyboard-ring { visibility: visible; }
    .map-field [data-zone-id]:focus-visible .zone-outline { stroke-dasharray: none; }
    .map-management [data-marker-kind]:focus { outline: none; }
    .map-surface > .map-management {
        height: var(--mgmt-map-height, auto);
        border-radius: 22px;
    }
    .map-management [data-marker-kind][aria-pressed="true"] .zone-outline {
        stroke: #0e1630;
        stroke-dasharray: 3 2;
    }
    .map-management .management-urgent-ring { pointer-events: none; opacity: .14; }
    .map-management :is(.zone-halo, .zone-keyboard-ring) { visibility: hidden; pointer-events: none; }
    .map-management [aria-pressed="true"] .zone-halo,
    .map-management [data-marker-kind]:focus-visible .zone-keyboard-ring { visibility: visible; }
    .map-management [data-marker-kind]:focus-visible .zone-outline { stroke-dasharray: none; }
    .map-surface:has(.map-management) { position: relative; }
    .map-marker-name {
        position: absolute;
        inset-block-start: 52px;
        inset-inline-start: 14px;
        max-width: calc(100% - .9rem);
        padding: .26rem .55rem;
        border-radius: .45rem;
        background: #0d1838;
        color: #fff;
        font-size: .85rem;
        overflow-wrap: anywhere;
        pointer-events: none;
    }
    .map-marker-name[data-selected] { background: #1746aa; }
    """,
    js="""
    export default function ({parentElement, data, setTriggerValue}) {
        const surface = parentElement.querySelector(".map-surface");
        const focused = parentElement.activeElement?.dataset;
        if (surface.renderedSvg !== data.svg) {
            surface.innerHTML = data.svg;
            surface.renderedSvg = data.svg;
            if (focused?.markerId) {
                const markers = [...surface.querySelectorAll("[data-marker-kind]")];
                markers.find(({dataset}) => dataset.markerId === focused.markerId &&
                    dataset.markerKind === focused.markerKind)
                    ?.focus({preventScroll: true});
            }
        }
        function select(marker) {
            const {markerKind, markerId} = marker.dataset;
            if (markerKind === "zone") setTriggerValue("zone", markerId);
            else setTriggerValue("entity", {kind: markerKind, id: markerId});
        }
        surface.onclick = event => {
            const marker = event.target.closest("[data-marker-kind]");
            if (marker) select(marker);
        };
        surface.onkeydown = event => {
            if (!["Enter", " "].includes(event.key)) return;
            const marker = event.target.closest("[data-marker-kind]");
            if (marker && !event.repeat) {
                event.preventDefault();
                select(marker);
            }
        };
        if (surface.querySelector(".map-management")) {
            let label = surface.querySelector(".map-marker-name");
            if (!label) {
                label = document.createElement("div");
                label.className = "map-marker-name";
                label.setAttribute("aria-hidden", "true");
                surface.append(label);
            }
            const markerFor = target => target instanceof Element && target.closest("[data-marker-kind]");
            function show(marker) {
                const selected = surface.querySelector('[aria-pressed="true"]');
                const current = marker || markerFor(parentElement.activeElement) || selected;
                label.textContent = current?.getAttribute("aria-label") || "";
                label.hidden = !current;
                label.toggleAttribute("data-selected", !!current && current === selected);
            }
            surface.onpointerover = event => show(markerFor(event.target));
            surface.onpointerout = event => show(markerFor(event.relatedTarget));
            surface.onfocusin = event => show(markerFor(event.target));
            surface.onfocusout = event => show(markerFor(event.relatedTarget));
            show();
        }
    }
    """,
)


def _label_boxes(
    zones: list[MapZone], viewport: Box, venues: list[Venue],
    *, visible_ids: set[str] | None = None,
) -> dict[str, Box]:
    occupied = [
        (f["map_x"] - 21, f["map_y"] - 18, f["map_x"] + 21, f["map_y"] + 32)
        for f, _ in venues
    ]
    if visible_ids is not None:
        occupied.extend(
            (f["map_x"] - len(f["short_name"]) * 7, f["map_y"] + 14,
             f["map_x"] + len(f["short_name"]) * 7, f["map_y"] + 31)
            for f, _ in venues
        )
    for zone, devices, _ in zones:
        x, y = zone["map_x"], zone["map_y"]
        occupied.append((x - 17, y - 17, x + 17, y + 17))
        for device in devices:
            dx, dy = device["map_x"], device["map_y"]
            occupied.append((dx - 8, dy - 8, dx + 8, dy + 8))

    x0, y0, width, height = viewport
    left, right = x0 + 6, x0 + width - 6
    top, bottom = y0 + 6, y0 + height - 6
    labels = {}
    for zone, _, _ in sorted(zones, key=lambda row: row[0]["id"]):
        if visible_ids is not None and zone["id"] not in visible_ids:
            continue
        x, y = zone["map_x"], zone["map_y"]
        width = 16 + sum(13 if east_asian_width(char) in ("W", "F") else 8 for char in zone["name"])
        preferred = [(x + 19, y - 10), (x - width - 19, y - 10),
                     (x - width // 2, y - 40), (x - width // 2, y + 20)]
        nearby = sorted(
            ((ax, ay) for ax in range(left, right - width + 1, 8)
             for ay in range(top, bottom - 19, 8)),
            key=lambda point: (point[0] + width // 2 - x) ** 2 + (point[1] + 10 - y) ** 2,
        )
        for ax, ay in (*preferred, *nearby):
            if not left <= ax <= right - width or not top <= ay <= bottom - 20:
                continue
            box = (ax, ay, ax + width, ay + 20)
            if all(box[2] + 2 <= bx or box[0] >= br + 2 or box[3] + 2 <= by or box[1] >= bb + 2
                   for bx, by, br, bb in occupied):
                labels[zone["id"]] = box
                occupied.append(box)
                break
    return labels


def preparation_map(item: FestivalPreparation, snapshots: dict[str, DeviceSnapshot]) -> None:
    with st.container(key="prep-map-preview"):
        st.image(
            _map_svg(
                [(item.festival, "up")], [(row.zone, row.devices, "prep") for row in item.zones],
                snapshots, _focus(item.festival, 330, 238), interactive=False,
                zone_numbers={row.zone["id"]: index for index, row in enumerate(item.zones, 1)},
            ),
            width="stretch", caption=MAP_CAPTION,
        )
        st.caption("깃발: 행사장 · 번호: 주차구역 목록 · 원형 점: 설치 장비")


def field_map(
    festival: Festival, zones: list[FieldZone], snapshots: dict[str, DeviceSnapshot],
    *, key: str, selected: str | None, on_select: Callable[[str], None],
) -> None:
    interactive_schematic(
        [(festival, "on")], [(row.zone, row.devices, row.priority.status) for row in zones],
        snapshots, viewport=_focus(festival, 300, 216), key=key,
        selected=("zone", selected) if selected else None, on_zone=on_select, field_style=True,
    )


def _focus(festival: Festival, width: int = 500, height: int = 238) -> Box:
    return festival["map_x"] - width // 2, festival["map_y"] - height // 2, width, height


def management_schematic(
    venues: list[Venue], zones: list[MapZone], snapshots: dict[str, DeviceSnapshot],
    *, focus: Festival | None, layers: set[str], key: str, selected: MapSelection | None,
    on_select: Callable[[str, str], None], show_zone_names: bool = False,
) -> None:
    venue_ids = {zone["festival_id"] for zone, _, _ in zones}
    interactive_schematic(
        [(festival, status) for festival, status in venues if festival["id"] in venue_ids],
        zones, snapshots, viewport=_focus(focus, 400, 288) if focus else (0, 40, 960, 640),
        key=key, layers=layers, selected=selected, on_zone=lambda zone_id: on_select("zone", zone_id),
        on_entity=on_select, show_zone_names=show_zone_names,
    )


def interactive_schematic(
    venues: list[Venue], zones: list[MapZone], snapshots: dict[str, DeviceSnapshot],
    *, viewport: Box, key: str, selected: MapSelection | None, on_zone: Callable[[str], None],
    layers: set[str] | None = None, on_entity: Callable[[str, str], None] | None = None,
    field_style: bool = False,
    show_zone_names: bool = False,
) -> None:
    visible = layers if layers is not None else {"zone", "venue", "device"}
    allowed = {zone["id"] for zone, _, _ in zones} if "zone" in visible else set()
    entities = {
        "venue": {festival["id"] for festival, _ in venues} if "venue" in visible else set(),
        "device": {device["id"] for _, devices, _ in zones for device in devices} if "device" in visible else set(),
    }

    def handle_click() -> None:
        zone_id = st.session_state.get(key, {}).get("zone")
        if isinstance(zone_id, str) and zone_id in allowed:
            on_zone(zone_id)

    def handle_entity() -> None:
        payload = st.session_state.get(key, {}).get("entity")
        if not isinstance(payload, dict) or on_entity is None:
            return
        kind, identifier = payload.get("kind"), payload.get("id")
        if isinstance(kind, str) and isinstance(identifier, str) and identifier in entities.get(kind, set()):
            on_entity(kind, identifier)

    _interactive_map(
        key=key, data={"svg": _map_svg(
            venues, zones, snapshots, viewport, interactive=True, selected=selected,
            layers=visible, entity_markers=on_entity is not None, field_style=field_style,
            show_zone_names=show_zone_names,
        )},
        on_zone_change=handle_click, height="content", width="stretch",
        **({"on_entity_change": handle_entity} if on_entity else {}),
    )
    if not field_style and on_entity is None:
        st.caption(MAP_CAPTION)


def _map_svg(
    venues: list[Venue],
    zones: list[MapZone],
    snapshots: dict[str, DeviceSnapshot],
    viewport: Box,
    *,
    interactive: bool = False,
    selected: MapSelection | None = None,
    layers: set[str] | None = None,
    entity_markers: bool = False,
    zone_numbers: dict[str, int] | None = None,
    field_style: bool = False,
    show_zone_names: bool = False,
) -> str:
    x, y, width, height = viewport
    management_scale = width / 800 * (.72 if width == 960 else 1.15) if entity_markers else None
    styled_scale = FIELD_MARKER_SCALE if field_style else management_scale
    visible = layers if layers is not None else {"zone", "venue", "device"}
    venues = venues if "venue" in visible else []
    shapes = (
        "".join(
            f'<polygon points="{shape}" fill="{fill}"/>'
            for shape, fill in zip(DISTRICT_SHAPES, DISTRICT_FILLS, strict=True)
        )
        if field_style or entity_markers else "".join(f'<polygon points="{shape}"/>' for shape in DISTRICT_SHAPES)
    )
    rivers = (
        "".join(
            f'<path d="{path}" stroke-width="{stroke * styled_scale}"/>'
            for path, stroke in zip(RIVERS, (16, 8), strict=True)
        )
        if styled_scale is not None else "".join(f'<path d="{path}"/>' for path in RIVERS)
    )
    roads = "".join(f'<path d="{path}"/>' for path in ROADS)
    boundary_style = f'stroke-width="{4 * styled_scale}" stroke-linejoin="round"' if styled_scale is not None else 'stroke-width="3"'
    road_style = f'stroke-width="{7 * styled_scale}" stroke-linecap="round" opacity=".85"' if styled_scale is not None else 'stroke-width="5"'
    district_anchor = ' text-anchor="middle"' if entity_markers else ""
    districts = (
        "".join(
            f'<text x="{dx}" y="{dy}" fill="{("#7887a6" if entity_markers else "#526884")}" '
            f'font-size="19" font-weight="{800 if entity_markers else 700}"{district_anchor}>{name}</text>'
            for name, dx, dy in DISTRICT_LABELS
        )
        if width == 960 else ""
    )
    visible_ids = (
        {zone["id"] for zone, _, status in zones
         if show_zone_names or status == "urgent" or selected == ("zone", zone["id"])}
        if entity_markers else None
    )
    labels = (
        _label_boxes(zones, viewport, venues, visible_ids=visible_ids)
        if not field_style and (interactive or zone_numbers) and "zone" in visible else {}
    )
    zone_markers, device_markers = [], []
    for zone, devices, zone_status in zones:
        color, marker, foreground = {
            "prep": ("#ff9a1f", "P", "#2b1600"),
            "urgent": ("#e0343a", "!", "#fff"),
            "prog": ("#f2a20c", "…", "#2b1600"),
            "ok": ("#12a46e", "✓", "#fff"),
            "unknown": ("#8a94a6", "?", "#fff"),
            "ended": ("#6b7a99", "P", "#fff"),
        }[zone_status]
        number = zone_numbers.get(zone["id"]) if zone_numbers else None
        if number is not None:
            marker = str(number)
        zone_label = MAP_ZONE_LABELS[zone_status]
        title = escape(f'{zone["name"]} · {zone_label}')
        zx, zy = zone["map_x"], zone["map_y"]
        attributes, outline, leader, label = "", "", "", ""
        if interactive:
            attributes = _marker_attributes("zone", zone["id"], title, selected)
            if management_scale is not None:
                outline = (
                    '<circle class="management-urgent-ring" r="25" fill="#e0343a"/>'
                    if zone_status == "urgent" else ""
                ) + _management_rings(16)
            elif field_style:
                outline = (
                    '<circle class="zone-halo" r="19" fill="#1f5bff" fill-opacity=".16"/>'
                    '<circle class="zone-outline" r="16" fill="none" stroke="#2959c3" stroke-width="2"/>'
                    '<circle class="zone-keyboard-ring" r="20" fill="none" stroke="#1746aa" stroke-width="1.5" stroke-dasharray="3 2"/>'
                )
            else:
                outline = '<rect class="zone-outline" x="-15" y="-15" width="30" height="30" rx="8" fill="none" stroke="#0e1630" stroke-width="3"/>'
        if field_style:
            label = _field_zone_label(zone, x + width)
        elif box := labels.get(zone["id"]):
            left, top, right, _ = box
            leader = f'<path class="zone-link" d="M0 0 L{(left + right) / 2 - zx} {top + 10 - zy}" stroke="#596379" stroke-width="1"/>'
            label = (
                f'<rect class="zone-label-box" x="{left - zx}" y="{top - zy}" width="{right - left}" height="20" rx="4" fill="#fff" stroke="#bac8df"/>'
                f'<text class="zone-label" x="{left - zx + 8}" y="{top - zy + 14}" fill="#0e1630" font-size="13" font-weight="700">{escape(zone["name"])}</text>'
            )
        if "zone" in visible:
            radius = 13 if number is not None else 11
            pin = (
                _parking_pin(zone_status, FIELD_MARKER_SCALE)
                if field_style else _parking_pin(zone_status, management_scale, management=True)
                if management_scale is not None else
                f'<rect x="{-radius}" y="{-radius}" width="{2 * radius}" height="{2 * radius}" rx="6" fill="{color}" stroke="#fff" stroke-width="2"/>'
                f'<text y="4" text-anchor="middle" fill="{foreground}" font-size="12" font-weight="bold">{marker}</text>'
            )
            zone_markers.append(
                f'<g transform="translate({zx} {zy})"{attributes}>'
                f'{"" if entity_markers else f"<title>{title}</title>"}{leader}{outline}'
                f'{pin}{label}</g>'
            )
        for device in devices if "device" in visible else []:
            snapshot = snapshots.get(device["id"])
            status = snapshot["status"] if snapshot else None
            color = {"ok": "#12a46e", "warn": "#f2a20c", "unk": "#8a94a6", None: "#8a94a6"}[status]
            title = escape(f'{device["id"]} · {device_status_label(status)}')
            attrs = _marker_attributes("device", device["id"], title, selected) if entity_markers else ""
            ring = _management_rings(9) if entity_markers else ""
            pin = (
                f'<circle r="7" fill="#0e1630" stroke="{color}" stroke-width="3.5" transform="scale({styled_scale})"/>'
                if styled_scale is not None else f'<circle r="5" fill="#0e1630" stroke="{color}" stroke-width="2"/>'
            )
            device_markers.append(
                f'<g transform="translate({device["map_x"]} {device["map_y"]})"{attrs}>'
                f'{"" if entity_markers else f"<title>{title}</title>"}{ring}'
                f'{pin}</g>'
            )
    role = "group" if interactive else "img"
    map_class = ' class="map-field"' if field_style else ' class="map-management"' if entity_markers else ""
    accessible_name = (
        'aria-label="행사장, 주차구역, 장비 시연용 개략도">' if entity_markers else
        'aria-labelledby="map-title"><title id="map-title">행사장, 주차구역, 장비 시연용 개략도</title>'
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg"{map_class} width="{width}" height="{height}" '
        f'viewBox="{x} {y} {width} {height}" role="{role}" {accessible_name}'
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="#d3dfef"/>'
        f'<g fill="#e3ebf8" stroke="#fff" {boundary_style}>{shapes}</g>'
        f'<g fill="none" stroke="#a7cbee" stroke-width="9">{rivers}</g>'
        f'<g fill="none" stroke="#fff" {road_style}>{roads}</g>'
        f'{districts}'
        f'{"".join(device_markers)}{"".join(zone_markers)}'
        f'{"".join(_venue_marker(f, status, selected, entity_markers, field_style=field_style, management_scale=management_scale) for f, status in venues)}'
        '</svg>'
    )


def _parking_pin(status: str, scale: float, *, management: bool = False) -> str:
    color, symbol, symbol_color = (MANAGEMENT_MARKERS if management else FIELD_MARKERS)[status]
    ink = "#2b1600" if status in ("prog", "prep") else "#fff"
    indicator = (
        f'<circle cx="14" cy="-14" r="8" fill="#fff" stroke="{color}" stroke-width="2"/>'
        f'<text x="14" y="-10" text-anchor="middle" fill="{symbol_color}" font-size="11" font-weight="900">{symbol}</text>'
        if symbol else ""
    )
    return (
        f'<g transform="scale({scale})">'
        f'<rect x="-14" y="-14" width="28" height="28" rx="8" fill="{color}" stroke="#fff" stroke-width="3"/>'
        f'<text y="5.5" text-anchor="middle" fill="{ink}" font-size="16" font-weight="800">P</text>'
        f'{indicator}</g>'
    )


def _field_zone_label(zone: ParkingZone, right_edge: int) -> str:
    name = zone["name"]
    # Prefer the reference's right-hand label. Reverse it only at the map edge.
    width = sum(1 if east_asian_width(char) in ("F", "W") else .55 for char in name) * 13
    x, anchor = (24, "start") if zone["map_x"] + (24 + width) * FIELD_MARKER_SCALE <= right_edge else (-24, "end")
    return (
        f'<text class="zone-label" x="{x}" y="5" text-anchor="{anchor}" font-size="13" '
        f'font-weight="800" fill="#0e1630" stroke="#fff" stroke-width="4" stroke-linejoin="round" '
        f'paint-order="stroke" transform="scale({FIELD_MARKER_SCALE})">{escape(name)}</text>'
    )


def _marker_attributes(kind: str, identifier: str, title: str, selected: MapSelection | None) -> str:
    pressed = "true" if (kind, identifier) == selected else "false"
    zone_attr = f' data-zone-id="{escape(identifier)}"' if kind == "zone" else ""
    return (
        f' data-marker-kind="{kind}" data-marker-id="{escape(identifier)}"{zone_attr}'
        f' role="button" tabindex="0" aria-label="{title}" aria-pressed="{pressed}"'
    )


def _venue_marker(
    festival: Festival, status: str, selected: MapSelection | None, clickable: bool, *,
    field_style: bool = False,
    management_scale: float | None = None,
) -> str:
    title = escape(f'{festival["name"]} 행사장')
    attrs = _marker_attributes("venue", festival["id"], title, selected) if clickable else ""
    ring = _management_rings(18) if clickable else ""
    color = {"up": "#ff9a1f", "on": "#1f5bff", "end": "#0c9467"}[status]
    label = escape(festival["short_name"]) if clickable else "행사장"
    if field_style:
        return (
            f'<g transform="translate({festival["map_x"]} {festival["map_y"]}) scale({FIELD_MARKER_SCALE})">'
            f'<title>{title}</title><circle r="19" fill="{color}" stroke="#fff" stroke-width="3.5"/>'
            '<path d="M-5 9V-9h11l-2.5 4 2.5 4H-5" fill="#fff" stroke="#fff" stroke-width="2" stroke-linejoin="round"/>'
            '<text y="37" text-anchor="middle" fill="#0e1630" font-size="14" font-weight="800" '
            'stroke="#fff" stroke-width="4" stroke-linejoin="round" paint-order="stroke">행사장</text></g>'
        )
    if management_scale is not None:
        return (
            f'<g transform="translate({festival["map_x"]} {festival["map_y"]})"{attrs}>{ring}'
            f'<g transform="scale({management_scale})"><circle r="19" fill="{color}" stroke="#fff" stroke-width="3.5"/>'
            '<path d="M-5 9V-9h11l-2.5 4 2.5 4H-5" fill="#fff" stroke="#fff" stroke-width="2" stroke-linejoin="round"/>'
            f'<text y="37" text-anchor="middle" fill="#0e1630" font-size="14" font-weight="800" '
            f'stroke="#fff" stroke-width="4" stroke-linejoin="round" paint-order="stroke">{label}</text></g></g>'
        )
    return (
        f'<g transform="translate({festival["map_x"]} {festival["map_y"]})"{attrs}>'
        f'{"" if clickable else f"<title>{title}</title>"}{ring}'
        f'<circle r="14" fill="{color}" stroke="#fff" stroke-width="2"/>'
        '<path d="M-4 7V-7h9l-2 3 2 3h-9" fill="#fff" stroke="#fff"/>'
        f'<text y="26" text-anchor="middle" fill="#0d1838" font-size="12" font-weight="bold">{label}</text></g>'
    )


def _management_rings(radius: int) -> str:
    return (
        f'<circle class="zone-halo" r="{radius + 3}" fill="#1f5bff" fill-opacity=".16"/>'
        f'<circle class="zone-outline" r="{radius}" fill="none" stroke="#2959c3" stroke-width="2"/>'
        f'<circle class="zone-keyboard-ring" r="{radius + 4}" fill="none" stroke="#1746aa" stroke-width="1.5" stroke-dasharray="3 2"/>'
    )
