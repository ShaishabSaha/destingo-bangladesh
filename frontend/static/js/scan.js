// QR scanning uses the browser's BarcodeDetector when available; otherwise use the typed code form.
(function () {
  var btn = document.getElementById("start-scan"), video = document.getElementById("cam");
  var status = document.getElementById("scan-status");
  var form = document.getElementById("code-form"), input = document.getElementById("code");

  function go(value) {
    var token = value.trim();
    try {
      var u = new URL(token);
      if (u.origin !== location.origin) { status.textContent = "That QR code is not for DestinGo."; return false; }
      var m = u.pathname.match(/\/tickets\/board\/([^/]+)\//);
      if (!m) { status.textContent = "That QR code is not a bus boarding code."; return false; }
      token = decodeURIComponent(m[1]);
    } catch (e) { /* not a URL: treat as a typed code */ }
    location.href = "/tickets/board/" + encodeURIComponent(token) + "/";
    return true;
  }
  form.addEventListener("submit", function (e) { e.preventDefault(); go(input.value); });

  if (!("BarcodeDetector" in window) || !navigator.mediaDevices || !window.isSecureContext) {
    btn.disabled = true;
    status.textContent = "Camera scanning is not available here. Please type the bus code.";
    return;
  }
  btn.addEventListener("click", async function () {
    try {
      var stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      video.srcObject = stream; video.hidden = false; await video.play();
      var detector = new BarcodeDetector({ formats: ["qr_code"] });
      status.textContent = "Point the camera at the QR code.";
      var timer = setInterval(async function () {
        var codes = await detector.detect(video).catch(function () { return []; });
        if (codes.length && go(codes[0].rawValue)) { clearInterval(timer); stream.getTracks().forEach(function (t) { t.stop(); }); }
      }, 400);
    } catch (e) { status.textContent = "Could not open the camera. Please type the bus code."; }
  });
})();
