// Optional Barikoi autocomplete. Plain text search remains usable when the API is unavailable.
(function () {
  if (!window.DG_BARIKOI_KEY || !window.Bkoi) return;
  document.querySelectorAll(".place-input").forEach(function (input) {
    var list = input.parentNode.querySelector('.place-list[data-for="' + input.name + '"]');
    var form = input.form, timer;
    function clear() { list.innerHTML = ""; list.hidden = true; }
    function show(places) {
      list.innerHTML = "";
      (places || []).slice(0, 6).forEach(function (place) {
        var item = document.createElement("button"); item.type = "button"; item.className = "place-option";
        item.textContent = place.address || place.name || "Unnamed place";
        item.addEventListener("click", function () {
          input.value = place.address || place.name || "";
          form.elements[input.dataset.prefix + "lat"].value = place.latitude || "";
          form.elements[input.dataset.prefix + "lng"].value = place.longitude || "";
          clear();
        });
        list.appendChild(item);
      });
      list.hidden = !(places || []).length;
    }
    input.addEventListener("input", function () {
      clear(); clearTimeout(timer);
      var query = input.value.trim(); if (query.length < 2) return;
      timer = setTimeout(function () { Bkoi.search(query, show); }, 250);
    });
    input.addEventListener("blur", function () { setTimeout(clear, 200); });
  });
})();
