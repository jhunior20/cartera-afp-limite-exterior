// Mapa del estudio: hilo argumental en anillo. Textos tomados del artículo.
(function () {
  const PASOS = [
    { t: "Problema", d: "El BCRP fija un límite operativo a la inversión en el exterior de las AFP, que subió de 24 % en enero de 2010 a 50 % en setiembre de 2018. El signo de su relación con la rentabilidad no es evidente de antemano.", url: "articulo.html#introducción" },
    { t: "Antecedentes", d: "Veinte estudios en tres ejes: regulación y diversificación internacional, tipo de cambio y riesgo cambiario, y gestión, desempeño y retiros. Ninguno examina esta relación para el caso peruano.", url: "antecedentes.html" },
    { t: "Hipótesis", d: "H1: el límite se asocia con la rentabilidad, sin signo previo. H2: lo mismo para el % invertido en el exterior. H3: la depreciación del sol se asocia con una mayor rentabilidad.", url: "articulo.html#introducción" },
    { t: "Datos", d: "Panel AFP-fondo-mes de 2 303 observaciones (15 unidades, 192 meses), construido con extracción programática: API de BCRPData, Yahoo Finance, reportes de la SBS y circulares del BCRP.", url: "datos.html" },
    { t: "Método", d: "Modelo de efectos fijos con errores estándar de Driscoll-Kraay (ancho de banda 4), robustos a la dependencia entre fondos y a la autocorrelación, con controles por la bolsa mundial y la de Lima.", url: "metodologia.html" },
    { t: "Resultados", d: "Límite: b = −0.0183 (p = .125). % en el exterior (t−1): b = 0.0015 (p = .818). Variación del tipo de cambio: b = 0.3142 (p < .001). R² intragrupal = .656.", url: "resultados.html" },
    { t: "Robustez", d: "Dieciséis especificaciones alternativas. El coeficiente del límite es negativo en 15 de 16 y ninguno es significativo al 5 %; el tipo de cambio es positivo y significativo al 1 % en todas salvo el Fondo 1.", url: "resultados.html" },
    { t: "Conclusiones", d: "El límite debería evaluarse también por sus efectos sobre la diversificación y el riesgo de largo plazo, no solo por la rentabilidad mensual.", url: "articulo.html#conclusiones" },
  ];
  const CENTRO = { t: "Reproducible", d: "Código 01 → 04 en Python 3.11.9, datos crudos congelados y base procesada con huella SHA-256 f896a5e1…9e23. Dos ejecuciones producen salidas analíticas idénticas.", url: "reproducibilidad.html" };

  const mapa = document.getElementById("mapa-estudio");
  const panel = document.getElementById("panel-nodo");
  if (!mapa || !panel) return;

  const N = PASOS.length, R = 38; // radio en % del contenedor
  const pos = PASOS.map((_, i) => {
    const a = -Math.PI / 2 + (2 * Math.PI * i) / N;
    return { x: 50 + R * Math.cos(a), y: 50 + R * Math.sin(a) };
  });

  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 100 100");
  svg.setAttribute("aria-hidden", "true");
  const anillo = document.createElementNS(ns, "circle");
  Object.entries({ cx: 50, cy: 50, r: R, class: "anillo" }).forEach(([k, v]) => anillo.setAttribute(k, v));
  const flujo = anillo.cloneNode(); flujo.setAttribute("class", "flujo"); flujo.setAttribute("r", R + 4.5);
  flujo.setAttribute("vector-effect", "non-scaling-stroke"); anillo.setAttribute("vector-effect", "non-scaling-stroke");
  svg.append(anillo, flujo);
  const rayos = pos.map(p => {
    const l = document.createElementNS(ns, "line");
    Object.entries({ x1: 50, y1: 50, x2: p.x, y2: p.y, class: "rayo" }).forEach(([k, v]) => l.setAttribute(k, v));
    l.setAttribute("vector-effect", "non-scaling-stroke");
    svg.appendChild(l); return l;
  });
  mapa.appendChild(svg);

  const nodos = PASOS.map((p, i) => {
    const a = document.createElement("a");
    a.className = "nodo"; a.href = p.url;
    a.style.left = pos[i].x + "%"; a.style.top = pos[i].y + "%";
    a.innerHTML = `<span class="num">${String(i + 1).padStart(2, "0")}</span><span>${p.t}</span>`;
    a.addEventListener("mouseenter", () => mostrar(i));
    a.addEventListener("focus", () => mostrar(i));
    mapa.appendChild(a); return a;
  });
  const c = document.createElement("a");
  c.className = "nodo centro"; c.href = CENTRO.url; c.style.left = "50%"; c.style.top = "50%";
  c.innerHTML = `<span class="num">Núcleo</span><span>${CENTRO.t}</span>`;
  c.addEventListener("mouseenter", () => mostrar(-1)); c.addEventListener("focus", () => mostrar(-1));
  mapa.appendChild(c);

  let actual = 0;
  function mostrar(i) {
    actual = i;
    nodos.forEach((n, k) => n.classList.toggle("activo", k === i));
    rayos.forEach((r, k) => r.classList.toggle("activo", k === i));
    c.classList.toggle("activo", i === -1);
    const p = i === -1 ? CENTRO : PASOS[i];
    const paso = i === -1 ? "Núcleo del estudio" : `Paso ${i + 1} de ${N}`;
    panel.innerHTML = `<div class="paso">${paso}</div><h3>${p.t}</h3><p>${p.d}</p>
      <a class="ir" href="${p.url}">Abrir la sección →</a>
      <div class="nav-pasos"><button type="button" data-d="-1" aria-label="Paso anterior">←</button><button type="button" data-d="1" aria-label="Paso siguiente">→</button></div>`;
    panel.querySelectorAll("button").forEach(b => b.addEventListener("click", () => {
      const d = +b.dataset.d; const base = actual === -1 ? (d > 0 ? -1 : 0) : actual;
      mostrar((base + d + N) % N);
    }));
  }
  document.addEventListener("keydown", e => {
    if (["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
    if (e.key === "ArrowRight") mostrar(((actual === -1 ? -1 : actual) + 1) % N);
    if (e.key === "ArrowLeft") mostrar(((actual === -1 ? 0 : actual) - 1 + N) % N);
  });
  mostrar(0);
})();
