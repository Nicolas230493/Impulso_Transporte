(function () {
  "use strict";
  var lienzo = document.getElementById("grafico-semanal");
  if (!lienzo || typeof Chart === "undefined") { return; }
  fetch("/api/dashboard/serie-semanal/", { headers: { Accept: "application/json" } })
    .then(function (r) { return r.json(); })
    .then(function (j) {
      if (!j.ok) { return; }
      new Chart(lienzo, {
        type: "bar",
        data: {
          labels: j.data.etiquetas,
          datasets: [
            { label: "Trámites iniciados", data: j.data.iniciados, backgroundColor: "#2b7bb9" },
            { label: "Licencias entregadas", data: j.data.entregados, backgroundColor: "#2f9e62" }
          ]
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
          plugins: { legend: { position: "bottom" } }
        }
      });
    });
})();
