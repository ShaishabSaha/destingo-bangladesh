// Live bus page: Barikoi map + protected tracking API. Never invents positions.
(function () {
  var box = document.getElementById("status");
  var stops = JSON.parse(document.getElementById("stops-data").textContent);
  var api = box.dataset.api, etaApi = box.dataset.eta;
  var pill = document.getElementById("state-pill"), age = document.getElementById("age");
  var crowd = document.getElementById("crowd"), etaEl = document.getElementById("eta");
  var select = document.getElementById("stop-select");
  var map = null, marker = null, fitted = false;
  var stopMarkers = [];

  function initMap() {
    var el = document.getElementById("map");
    if (!el || !window.bkoigl || !window.DG_BARIKOI_KEY) return;
    var pts = stops.filter(function (s) { return s.lat != null && s.lng != null; });
    var center = pts.length ? [pts[0].lng, pts[0].lat] : [90.4125, 23.8103];
    var style = window.DG_BARIKOI_STYLE || "https://map.barikoi.com/styles/osm-liberty/style.json";
    if (style.indexOf("key=") === -1) style += (style.indexOf("?") === -1 ? "?" : "&") + "key=" + encodeURIComponent(window.DG_BARIKOI_KEY);
    map = new bkoigl.Map({ container: el, center: center, zoom: 12,
      style: style,
      accessToken: window.DG_BARIKOI_KEY });
    map.on("load", function () {
      if (!pts.length) return;
      map.addSource("route-stops", { type: "geojson", data: { type: "Feature", properties: {}, geometry: {
        type: "LineString", coordinates: pts.map(function (s) { return [s.lng, s.lat]; })
      }}});
      map.addLayer({ id: "route-stops-line", type: "line", source: "route-stops",
        paint: { "line-color": "#0b6b3a", "line-width": 4 } });
      var bounds = new bkoigl.LngLatBounds();
      pts.forEach(function (s) {
        var node = document.createElement("div"); node.className = "stop-marker"; node.textContent = String(s.order);
        stopMarkers.push(new bkoigl.Marker({ element: node }).setLngLat([s.lng, s.lat]).addTo(map));
        bounds.extend([s.lng, s.lat]);
      });
      map.fitBounds(bounds, { padding: 40, maxZoom: 15 });
    });
  }
  window.dgInitMap = initMap;
  if (window.bkoigl) initMap();

  function setBusMarker(d) {
    if (!map || d.latitude == null) { if (marker) { marker.setMap(null); marker = null; } return; }
    var pos = [d.longitude, d.latitude];
    if (!marker) marker = new bkoigl.Marker({ color: "#b42318" }).setLngLat(pos).addTo(map);
    marker.setLngLat(pos);
    if (!fitted) { map.panTo(pos); fitted = true; }
  }

  function refresh() {
    fetch(api, { credentials: "same-origin" }).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    }).then(function (d) {
      pill.textContent = d.label; pill.className = "pill " + d.state;
      age.textContent = d.age_seconds != null ? "Last update " + d.age_seconds + "s ago" : "";
      crowd.textContent = d.crowd_text;
      setBusMarker(d);
    }).catch(function () { pill.textContent = "Tracking service unavailable"; pill.className = "pill unavailable"; });
  }
  function refreshEta() {
    if (!select || !select.value) return;
    fetch(etaApi + "?stop=" + encodeURIComponent(select.value), { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        etaEl.textContent = d.available ? "About " + d.minutes + " min (estimate)" : (d.reason || "ETA unavailable");
      }).catch(function () { etaEl.textContent = "ETA unavailable"; });
  }
  if (select) select.addEventListener("change", refreshEta);
  refresh(); refreshEta();
  setInterval(refresh, 10000); setInterval(refreshEta, 30000);
})();
