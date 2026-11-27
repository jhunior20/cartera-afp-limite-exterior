// Gráfico de fondo de la portada: serie real del estudio (datos/portada_serie.json)
(function () {
  const svg = document.getElementById("hero-grafico");
  if (!svg) return;
  const ns = "http://www.w3.org/2000/svg";
  const COLORES = { 1: "#2a78d6", 2: "#eb6834", 3: "#1baf7a" };

  function el(tag, attrs, padre) {
    const e = document.createElementNS(ns, tag);
    Object.entries(attrs).forEach(([k, v]) => e.setAttribute(k, v));
    (padre || svg).appendChild(e); return e;
  }

  function dibujar(d) {
    svg.innerHTML = "";
    const W = svg.clientWidth || 1200, H = svg.clientHeight || 600;
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    const x0 = W * 0.30, x1 = W - 40, yTop = H * 0.12, yBot = H - 175; // zona derecha del héroe
    const n = d.periodos.length;
    const X = i => x0 + (x1 - x0) * (i / (n - 1));
    const Y = v => yBot - (yBot - yTop) * (v / 75);  // misma escala 0–75 % que la Figura 1

    const defs = el("defs", {});
    const g = el("linearGradient", { id: "gradLimite", x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
    el("stop", { offset: "0%", "stop-color": "#c19a3f", "stop-opacity": ".22" }, g);
    el("stop", { offset: "100%", "stop-color": "#c19a3f", "stop-opacity": "0" }, g);

    [0, 25, 50, 75].forEach(v => {
      el("line", { x1: x0, x2: x1, y1: Y(v), y2: Y(v), class: "rejilla" });
      el("text", { x: x1, y: Y(v) - 6, "text-anchor": "end", class: "eje" }).textContent = v + " %";
    });
    [0, 48, 96, 144, 191].forEach(i => {
      el("text", { x: X(i), y: yBot + 18, "text-anchor": "middle", class: "eje" }).textContent = d.periodos[i].slice(0, 4);
    });

    // escalón del límite (vigente al cierre del mes)
    let p = `M${X(0)},${Y(d.limite[0])}`;
    for (let i = 1; i < n; i++) p += `H${X(i)}V${Y(d.limite[i])}`;
    el("path", { d: `${p}V${yBot}H${X(0)}Z`, class: "area" });

    ["1", "2", "3"].forEach(f => {
      const s = d.fondos[f];
      let q = "";
      s.forEach((v, i) => { if (v == null) return; q += (q ? "L" : "M") + X(i) + "," + Y(v); });
      const path = el("path", { d: q, class: "fondo trazo", stroke: COLORES[f] });
      path.style.setProperty("--len", path.getTotalLength());
    });
    const lim = el("path", { d: p, class: "limite trazo" });
    lim.style.setProperty("--len", lim.getTotalLength());
  }

  fetch("datos/portada_serie.json").then(r => r.json()).then(d => {
    dibujar(d);
    let t; window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => dibujar(d), 150); });
  }).catch(() => {});
})();
