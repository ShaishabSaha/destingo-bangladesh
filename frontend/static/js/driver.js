// Driver page: sends real GPS fixes from this device while sharing is switched on.
(function () {
  var box = document.getElementById("share");
  var api = box.dataset.api, csrf = box.dataset.csrf;
  var btn = document.getElementById("toggle"), status = document.getElementById("share-status");
  var watchId = null, lastSent = 0, SEND_EVERY_MS = 5000;

  function post(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf }, body: JSON.stringify(body) });
  }
  function onFix(pos) {
    var now = Date.now();
    if (now - lastSent < SEND_EVERY_MS) return;
    lastSent = now;
    post(api, { latitude: pos.coords.latitude, longitude: pos.coords.longitude,
      accuracy_m: pos.coords.accuracy, recorded_at: new Date(pos.timestamp).toISOString() })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (res) {
        status.textContent = res.ok ? "Sharing. Last sent " + new Date().toLocaleTimeString() : "Not accepted: " + (res.j.detail || "error");
      }).catch(function () { status.textContent = "Network problem. Will retry with the next GPS fix."; });
  }
  function onError(err) {
    status.textContent = err.code === 1 ? "Location permission denied. Allow location in your browser settings." : "GPS unavailable: " + err.message;
    stop();
  }
  function start() {
    if (!navigator.geolocation) { status.textContent = "This browser has no geolocation support."; return; }
    if (!window.isSecureContext) { status.textContent = "Location sharing requires HTTPS."; return; }
    status.textContent = "Waiting for GPS...";
    watchId = navigator.geolocation.watchPosition(onFix, onError, { enableHighAccuracy: true, maximumAge: 0, timeout: 20000 });
    btn.textContent = "Stop sharing";
  }
  function stop() {
    if (watchId !== null) navigator.geolocation.clearWatch(watchId);
    watchId = null; btn.textContent = "Start sharing";
  }
  btn.addEventListener("click", function () {
    if (watchId === null) start(); else { stop(); status.textContent = "Not sharing."; }
  });
  window.addEventListener("beforeunload", stop);

  var crowd = document.getElementById("crowd");
  if (crowd) {
    var cs = document.getElementById("crowd-status");
    document.querySelectorAll(".crowd-btn").forEach(function (b) {
      b.addEventListener("click", function () {
        post(crowd.dataset.api, { level: b.dataset.level }).then(function (r) {
          cs.textContent = r.ok ? "Crowd level updated." : "Could not update crowd level.";
        });
      });
    });
  }
})();
