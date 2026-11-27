// Antecedentes: fichas, línea de tiempo y matriz comparativa a partir de datos/antecedentes.json
(function () {
  const TEMAS = [
    { id: "Regulación de las inversiones y diversificación internacional", corto: "Regulación y diversificación", color: "var(--tema-reg)" },
    { id: "Tipo de cambio y riesgo cambiario", corto: "Tipo de cambio y riesgo cambiario", color: "var(--tema-tc)" },
    { id: "Gestión, desempeño y retiros extraordinarios", corto: "Gestión, desempeño y retiros", color: "var(--tema-ges)" },
  ];
  const SECC = ["Contexto", "Problema", "Objetivo", "Metodología", "Resultados", "Conclusiones"];
  const colorTema = t => (TEMAS.find(x => x.id === t) || {}).color || "var(--dorado)";
  const cortoTema = t => (TEMAS.find(x => x.id === t) || {}).corto || t;
  const $ = s => document.querySelector(s);
  const plano = h => { const d = document.createElement("div"); d.innerHTML = h; return d.textContent; };

  let datos = [], vista = "fichas", temaActivo = null, texto = "";

  function campoMetodo(f, etiquetas) {
    const d = document.createElement("div"); d.innerHTML = f.secciones["Metodología"];
    for (const li of d.querySelectorAll("li")) {
      const s = li.querySelector("strong"); if (!s) continue;
      const et = s.textContent.replace(":", "").trim().toLowerCase();
      if (etiquetas.some(e => et.startsWith(e))) return li.textContent.replace(s.textContent, "").trim();
    }
    return "—";
  }

  function filtrados() {
    const q = texto.trim().toLowerCase();
    return datos.filter(f => (!temaActivo || f.tema === temaActivo) &&
      (!q || [f.titulo_es, f.autores, f.revista, f.referencia_apa, plano(f.secciones["Metodología"])].join(" ").toLowerCase().includes(q)));
  }

  function chips() {
    const cont = $("#ant-temas");
    const todos = [{ id: null, corto: "Todos", color: "var(--tinta-3)" }, ...TEMAS];
    cont.innerHTML = todos.map(t => {
      const n = t.id ? datos.filter(f => f.tema === t.id).length : datos.length;
      return `<button type="button" class="chip" data-tema="${t.id ?? ""}" aria-pressed="${temaActivo === t.id}">
        <span class="punto" style="background:${t.color}"></span>${t.corto} <span style="opacity:.6">${n}</span></button>`;
    }).join("");
    cont.querySelectorAll(".chip").forEach(b => b.addEventListener("click", () => {
      temaActivo = b.dataset.tema || null; chips(); pintar();
    }));
  }

  function ficha(f) {
    const repo = f.repo_url && f.repo_url !== f.doi_url
      ? `<a class="boton" href="${f.repo_url}" target="_blank" rel="noopener">Datos y código del estudio</a>` : "";
    return `<article class="ficha" id="ficha-${f.id}" style="--c:${colorTema(f.tema)}">
      <div class="ficha-cab" role="button" tabindex="0" aria-expanded="false">
        <div class="col-anio"><span class="anio">${f.anio}</span><span class="marca"></span></div>
        <div>
          <div class="tema">${cortoTema(f.tema)}</div>
          <h3>${f.titulo_es}</h3>
          <div class="meta">${f.autores.replace(/\s*\(\d{4}\)\s*$/, "")} · <em>${f.revista}</em></div>
        </div>
        <button class="toggle" type="button" tabindex="-1" aria-hidden="true">+</button>
      </div>
      <div class="ficha-cuerpo">
        <div class="pestanas" role="tablist">${SECC.map((s, i) => `<button type="button" role="tab" aria-selected="${i === 0}" data-s="${s}">${s}</button>`).join("")}</div>
        <div class="pestana-contenido">${f.secciones[SECC[0]]}</div>
        <div class="ficha-acciones">
          <a class="boton principal" href="${f.doi_url}" target="_blank" rel="noopener">Artículo original (DOI)</a>
          <a class="boton" href="${f.poster_pdf}" target="_blank" rel="noopener">Póster en español (PDF)</a>
          ${repo}
          <button class="boton copiar" type="button">Copiar cita APA</button>
        </div>
        <div class="apa">${f.referencia_apa} ${f.doi_url}</div>
      </div>
    </article>`;
  }

  function enlazarFichas(cont) {
    cont.querySelectorAll(".ficha").forEach(el => {
      const f = datos.find(x => "ficha-" + x.id === el.id);
      const cab = el.querySelector(".ficha-cab");
      const alternar = () => { const a = el.classList.toggle("abierta"); cab.setAttribute("aria-expanded", a); };
      cab.addEventListener("click", alternar);
      cab.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); alternar(); } });
      el.querySelectorAll(".pestanas button").forEach(b => b.addEventListener("click", () => {
        el.querySelectorAll(".pestanas button").forEach(x => x.setAttribute("aria-selected", x === b));
        el.querySelector(".pestana-contenido").innerHTML = f.secciones[b.dataset.s];
      }));
      el.querySelector(".copiar").addEventListener("click", async e => {
        await navigator.clipboard.writeText(`${f.referencia_apa} ${f.doi_url}`);
        e.target.textContent = "¡Cita copiada!"; setTimeout(() => (e.target.textContent = "Copiar cita APA"), 1800);
      });
    });
  }

  function abrirFicha(id) {
    vista = "fichas"; temaActivo = null; texto = ""; $("#ant-buscar").value = "";
    marcarVista(); chips(); pintar();
    const el = document.getElementById("ficha-" + id);
    if (el) { el.classList.add("abierta"); el.scrollIntoView({ behavior: "smooth", block: "start" }); }
  }

  function pintar() {
    const lista = filtrados();
    const cont = $("#ant-contenido");
    $("#ant-conteo").textContent = `${lista.length} de ${datos.length} estudios`;
    if (vista === "fichas") {
      const orden = [...lista].sort((a, b) => b.anio - a.anio || a.autores.localeCompare(b.autores));
      cont.innerHTML = orden.map(ficha).join("") || "<p>No hay estudios que coincidan con la búsqueda.</p>";
      enlazarFichas(cont);
    } else if (vista === "tiempo") {
      const anios = [...new Set(datos.map(f => f.anio))].sort();
      cont.innerHTML = `<div class="linea-tiempo">${anios.map(a => `<div class="lt-anio"><h4>${a}</h4>${
        lista.filter(f => f.anio === a).map(f => `<div class="lt-item" style="--c:${colorTema(f.tema)}" data-id="${f.id}" role="button" tabindex="0">
          <strong>${f.cita_corta.replace(/\s*\(\d{4}\)/, "")}</strong><span>${f.titulo_es}</span></div>`).join("")}</div>`).join("")}</div>`;
      cont.querySelectorAll(".lt-item").forEach(it => it.addEventListener("click", () => abrirFicha(it.dataset.id)));
    } else {
      cont.innerHTML = `<div class="matriz-wrap"><table class="matriz"><thead><tr>
        <th>Estudio</th><th>Eje</th><th>Enfoque</th><th>Período</th><th>Datos o muestra</th></tr></thead><tbody>${
        [...lista].sort((a, b) => a.tema.localeCompare(b.tema) || a.anio - b.anio).map(f => `<tr style="--c:${colorTema(f.tema)}">
          <td><a href="#" data-id="${f.id}">${f.cita_corta}</a></td><td>${cortoTema(f.tema)}</td>
          <td>${campoMetodo(f, ["enfoque", "diseño", "método"])}</td>
          <td>${campoMetodo(f, ["período", "periodo", "horizonte"])}</td>
          <td>${campoMetodo(f, ["datos", "muestra", "fuentes", "variables"])}</td></tr>`).join("")}</tbody></table></div>
        <p class="nota-tabla" style="margin-top:.6rem">Campos tomados de la sección «Metodología» de cada póster; «—» indica que el póster no usa esa etiqueta.</p>`;
      cont.querySelectorAll("a[data-id]").forEach(a => a.addEventListener("click", e => { e.preventDefault(); abrirFicha(a.dataset.id); }));
    }
  }

  function marcarVista() {
    document.querySelectorAll(".vistas button").forEach(b => b.setAttribute("aria-pressed", b.dataset.vista === vista));
  }

  document.querySelectorAll(".vistas button").forEach(b => b.addEventListener("click", () => { vista = b.dataset.vista; marcarVista(); pintar(); }));
  $("#ant-buscar").addEventListener("input", e => { texto = e.target.value; pintar(); });

  fetch("datos/antecedentes.json").then(r => r.json()).then(j => { datos = j; chips(); pintar(); })
    .catch(() => { $("#ant-contenido").innerHTML = "<p>No se pudieron cargar los antecedentes.</p>"; });
})();
