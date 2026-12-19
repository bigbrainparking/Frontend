// Streamlit v2 renderer. Only public map data and the browser SDK key enter this component.
function loadMaps(key) {
    if (window.kakao?.maps?.Map) return Promise.resolve(window.kakao.maps);
    if (!window.parkingKakaoLoader) {
        window.parkingKakaoLoader = new Promise((resolve, reject) => {
            const script = document.createElement("script");
            const timer = setTimeout(reject, 12000);
            script.src = "https://dapi.kakao.com/v2/maps/sdk.js?autoload=false&appkey=" + encodeURIComponent(key);
            script.onerror = () => { clearTimeout(timer); reject(); };
            script.onload = () => {
                if (!window.kakao?.maps?.load) return reject();
                window.kakao.maps.load(() => {
                    clearTimeout(timer);
                    resolve(window.kakao.maps);
                });
            };
            document.head.appendChild(script);
        }).catch(() => {
            delete window.parkingKakaoLoader;
            throw new Error("Map SDK unavailable");
        });
    }
    return window.parkingKakaoLoader;
}

function draw(maps, host, data, select) {
    const point = ([lon, lat]) => new maps.LatLng(lat, lon);
    const center = point(data.center);
    // A fragment may remount its DOM. Keep only the last public viewport in this tab.
    const saved = window.parkingViewport?.context === data.context ? window.parkingViewport : null;
    const map = new maps.Map(host, {center: saved ? point(saved.coords) : center, level: saved?.level ?? 4});
    let previousSelection = saved?.selected ?? data.selected;
    function remember() {
        if (!host.isConnected) return;
        const pos = map.getCenter();
        window.parkingViewport = {
            context: data.context, coords: [pos.getLng(), pos.getLat()],
            level: map.getLevel(), selected: previousSelection
        };
    }
    maps.event.addListener(map, "idle", remember);
    map.addControl(new maps.ZoomControl(), maps.ControlPosition.RIGHT);
    const circle = new maps.Circle({
        map, center, radius: data.radius, strokeWeight: 2, strokeColor: "#1F5BFF",
        strokeOpacity: 0.85, strokeStyle: "shortdash", fillColor: "#1F5BFF", fillOpacity: 0.07
    });
    const bounds = circle.getBounds();
    const markers = new Map();
    function addMarker(lot) {
        const position = point(lot.coords);
        bounds.extend(position);
        const button = document.createElement("button");
        button.type = "button";
        button.className = "parking-kakao-pin";
        button.style.backgroundColor = lot.color;
        button.textContent = "P";
        button.title = lot.name + " · " + lot.status;
        button.setAttribute("aria-label", button.title);
        button.onclick = () => select(lot.id);
        const overlay = new maps.CustomOverlay({map, position, content: button, clickable: true});
        markers.set(lot.id, {button, overlay, position, coords: lot.coords});
    }
    data.lots.forEach(addMarker);
    const label = document.createElement("div");
    label.className = "parking-kakao-venue";
    label.textContent = "⚑ " + data.name;
    new maps.CustomOverlay({map, position: center, content: label, yAnchor: 1.2, zIndex: 2});
    let width, height;
    function fit() {
        if (width === host.clientWidth && height === host.clientHeight && width) return;
        width = host.clientWidth;
        height = host.clientHeight;
        map.relayout();
    }
    fit();
    if (!saved) map.setBounds(bounds, 56, 44, 48, 44);
    const observer = new ResizeObserver(fit);
    observer.observe(host);
    return {
        observer,
        update(lots, id) {
            const ids = new Set(lots.map(lot => lot.id));
            for (const [key, marker] of markers) {
                if (!ids.has(key)) {
                    marker.overlay.setMap(null);
                    markers.delete(key);
                }
            }
            for (const lot of lots) {
                const marker = markers.get(lot.id);
                if (!marker) {
                    addMarker(lot);
                    continue;
                }
                if (lot.coords.some((v, i) => v !== marker.coords[i])) {
                    marker.position = point(lot.coords);
                    marker.coords = lot.coords;
                    marker.overlay.setPosition(marker.position);
                }
                marker.button.style.backgroundColor = lot.color;
                marker.button.title = lot.name + " · " + lot.status;
                marker.button.setAttribute("aria-label", marker.button.title);
            }
            for (const [key, marker] of markers) {
                const active = key === id;
                marker.button.setAttribute("aria-pressed", String(active));
                marker.overlay.setZIndex(active ? 4 : 1);
                if (active && previousSelection !== id && !map.getBounds().contain(marker.position)) {
                    map.panTo(marker.position);
                }
            }
            previousSelection = id;
            remember();
        }
    };
}

export default function ({parentElement, data, setTriggerValue}) {
    const host = parentElement.querySelector(".parking-kakao-map");
    const version = Symbol();
    host.renderVersion = version;
    host.selectLot = id => setTriggerValue("lot", id);
    const signature = JSON.stringify([data.context, data.center, data.name, data.radius]);
    loadMaps(data.sdkKey).then(maps => {
        if (host.renderVersion !== version || !host.isConnected) return;
        if (host.signature !== signature) {
            host.scene?.observer.disconnect();
            host.replaceChildren();
            host.scene = draw(maps, host, data, id => host.selectLot(id));
            host.signature = signature;
        } else {
            host.scene.observer.observe(host);
        }
        host.scene.update(data.lots, data.selected);
    }).catch(() => {
        if (host.renderVersion !== version) return;
        host.scene?.observer.disconnect();
        host.signature = null;
        host.textContent = "카카오맵을 표시할 수 없습니다. JavaScript 키, 등록 도메인과 SDK 연결을 확인해 주세요.";
    });
    return () => {
        host.renderVersion = null;
        host.scene?.observer.disconnect();
    };
}
