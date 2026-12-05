// Presentation helper only: copies each table's column headings onto its cells (data-label)
// so tables can be shown as readable stacked cards on phones. No data or behaviour is changed.
(function () {
  document.querySelectorAll("table.table").forEach(function (table) {
    var labels = null, i;
    for (i = 0; i < table.rows.length && !labels; i++) {
      var cells = table.rows[i].cells;
      if (cells.length && cells[0].tagName === "TH") {
        labels = Array.prototype.map.call(cells, function (c) { return c.textContent.trim(); });
      }
    }
    if (!labels) return;
    Array.prototype.forEach.call(table.rows, function (row) {
      if (row.cells.length && row.cells[0].tagName === "TH") return;
      Array.prototype.forEach.call(row.cells, function (cell, idx) {
        if (cell.colSpan > 1) return;
        cell.setAttribute("data-label", labels[idx] || "");
      });
    });
  });
})();
