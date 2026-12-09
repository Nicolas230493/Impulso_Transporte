// Comportamiento común. Sin scripts inline (CSP: script-src 'self').
(function () {
  "use strict";

  // Confirmación en formularios críticos.
  document.querySelectorAll("form[data-confirmar]").forEach(function (f) {
    f.addEventListener("submit", function (ev) {
      if (!window.confirm(f.dataset.confirmar)) { ev.preventDefault(); }
    });
  });

  // Barras de progreso: el ancho se define por data-ancho (no se usan estilos inline).
  document.querySelectorAll("[data-ancho]").forEach(function (el) {
    el.style.width = Math.max(0, Math.min(100, parseFloat(el.dataset.ancho) || 0)) + "%";
  });

  // Mostrar/ocultar bloques según un control: data-mostrar-si="nombre=valor".
  function actualizarCondicionales() {
    document.querySelectorAll("[data-mostrar-si]").forEach(function (bloque) {
      var partes = bloque.dataset.mostrarSi.split("=");
      var marcado = document.querySelector('[name="' + partes[0] + '"]:checked') || document.querySelector('[name="' + partes[0] + '"]');
      var valor = marcado ? marcado.value : "";
      bloque.classList.toggle("oculto", valor !== partes[1]);
    });
  }
  document.addEventListener("change", actualizarCondicionales);
  actualizarCondicionales();

  // Búsqueda de ciudadano por DNI (§11): /api/ciudadanos/buscar/
  var buscador = document.getElementById("buscar-dni");
  if (buscador) {
    var salida = document.getElementById("resultado-dni");
    var temporizador;
    buscador.addEventListener("input", function () {
      clearTimeout(temporizador);
      var valor = buscador.value.replace(/[.\s-]/g, "");
      if (!/^\d{7,8}$/.test(valor)) { salida.replaceChildren(); return; }
      temporizador = setTimeout(function () {
        fetch("/api/ciudadanos/buscar/?documento=" + encodeURIComponent(valor), { headers: { Accept: "application/json" } })
          .then(function (r) { return r.json(); })
          .then(function (j) {
            salida.replaceChildren();
            if (!j.ok) { return; }
            var div = document.createElement("div");
            div.className = "alert mt-2 " + (j.data.existe ? "alert-success" : "alert-warning");
            if (j.data.existe) {
              div.textContent = j.data.nombre_completo + " (" + j.data.edad + " años) ";
              var a = document.createElement("a");
              a.className = "btn btn-sm btn-primary ms-2";
              a.href = buscador.dataset.destino.replace("UUID", j.data.uuid);
              a.textContent = buscador.dataset.textoExiste || "Continuar";
              div.appendChild(a);
            } else {
              div.textContent = "No hay un ciudadano registrado con ese DNI. ";
              var b = document.createElement("a");
              b.className = "btn btn-sm btn-outline-primary ms-2";
              b.href = buscador.dataset.alta + "?documento=" + valor + (buscador.dataset.siguiente ? "&siguiente=" + buscador.dataset.siguiente : "");
              b.textContent = "Registrar";
              div.appendChild(b);
            }
            salida.appendChild(div);
          });
      }, 250);
    });
  }

  // Disponibilidad de turnos.
  var selAgenda = document.getElementById("id_agenda");
  var selFecha = document.getElementById("id_fecha");
  var listaHoras = document.getElementById("horas-disponibles");
  function cargarDisponibilidad() {
    if (!selAgenda || !selFecha || !listaHoras || !selAgenda.value || !selFecha.value) { return; }
    fetch("/api/turnos/disponibilidad/?agenda=" + selAgenda.value + "&fecha=" + selFecha.value, { headers: { Accept: "application/json" } })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        listaHoras.replaceChildren();
        if (!j.ok) { return; }
        if (!j.data.habilitado) { listaHoras.textContent = "Día no habilitado para esta agenda."; return; }
        if (!j.data.franjas.length) { listaHoras.textContent = "Sin cupos disponibles."; return; }
        j.data.franjas.forEach(function (f) {
          var b = document.createElement("button");
          b.type = "button";
          b.className = "btn btn-sm btn-outline-secondary me-1 mb-1";
          b.textContent = f.hora + " (" + f.disponibles + ")";
          b.addEventListener("click", function () { document.getElementById("id_hora").value = f.hora; });
          listaHoras.appendChild(b);
        });
      });
  }
  if (selAgenda && selFecha && listaHoras) {
    selAgenda.addEventListener("change", cargarDisponibilidad);
    selFecha.addEventListener("change", cargarDisponibilidad);
    cargarDisponibilidad();
  }
})();
