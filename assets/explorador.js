// Explorador de correlaciones: mapa de calor (r del artículo) + nube de puntos del par elegido.
(function () {
  const mapa = document.getElementById("expl-mapa");
  if (!mapa || typeof Plotly === "undefined") return;
  const FUENTE = "Inter, Segoe UI, Roboto, Arial, sans-serif";
  const ESCALA = [[0, "#104281"], [0.25, "#3987e5"], [0.5, "#f0efec"], [0.75, "#e66767"], [1, "#a52a2a"]];
  const sinCero = (x, d = 2) => (x < 0 ? "−" : "") + Math.abs(x).toFixed(d).replace(/^0/, "");
  const config = { displaylogo: false, responsive: true, modeBarButtonsToRemove: ["lasso2d", "select2d"] };
  const PISTAS = [
    ["X1_limite", "X2_pct_ext_lag1", "Límite y % en el exterior crecieron juntos (r = .612), pero eso no demuestra que el límite haya sido restrictivo."],
    ["X3_var_tc", "Y_rentab", "Correlación simple negativa (r = −.125)… pero en el modelo, controlando las bolsas, la asociación es positiva (b = 0.3142)."],
    ["X3_var_tc", "C1_rent_acwi", "Cuando el sol se deprecia suele caer la bolsa mundial (r = −.344): por eso la correlación simple con la rentabilidad sale negativa."],
    ["C1_rent_acwi", "Y_rentab", "La rentabilidad se mueve sobre todo con la bolsa mundial (r = .685)."],
  ];
  let D;

  function dibujarMapa() {
    const n = D.variables.length, et = D.variables.map(v => v.corta);
    const z = [], txt = [];
    for (let i = 1; i < n; i++) {
      const fz = [], ft = [];
      for (let j = 0; j < n - 1; j++) { const ok = j < i; fz.push(ok ? D.r[i][j] : null); ft.push(ok ? sinCero(D.r[i][j]) : ""); }
      z.push(fz); txt.push(ft);
    }
    Plotly.newPlot(mapa, [{ type: "heatmap", z, x: et.slice(0, -1), y: et.slice(1), text: txt, texttemplate: "%{text}",
      textfont: { size: 14 }, colorscale: ESCALA, zmin: -1, zmax: 1, xgap: 3, ygap: 3,
      hovertemplate: "r(%{y}, %{x}) = %{z:.3f}<br><b>Clic para ver la nube de puntos</b><extra></extra>",
      colorbar: { title: { text: "r" }, thickness: 12, len: .8 } }],
      { height: 430, margin: { l: 70, r: 10, t: 10, b: 50 }, font: { family: FUENTE, size: 13 },
        yaxis: { autorange: "reversed", showgrid: false }, xaxis: { showgrid: false }, paper_bgcolor: "#fff", plot_bgcolor: "#fff" }, config);
    mapa.on("plotly_click", ev => {
      const p = ev.points[0];
      if (p.z === null || p.z === undefined) return;
      nube(D.variables.find(v => v.corta === p.x).id, D.variables.find(v => v.corta === p.y).id);
    });
  }

  function nube(idx, idy) {
    if (idx === "Y_rentab") [idx, idy] = [idy, idx];   // la rentabilidad siempre en el eje vertical, como en la Figura 4
    const vx = D.variables.find(v => v.id === idx), vy = D.variables.find(v => v.id === idy);
    const i = D.variables.indexOf(vy), j = D.variables.indexOf(vx), r = D.r[Math.max(i, j)][Math.min(i, j)];
    document.getElementById("expl-titulo").innerHTML =
      `<span class="kicker">Par seleccionado</span><strong>${vy.etiqueta}</strong> frente a <strong>${vx.etiqueta}</strong> · <span class="r">r = ${sinCero(r, 3)}</span>`;
    const O = D.obs, trazas = [1, 2, 3].map(f => {
      const idxs = O.fondo.map((v, k) => v === f ? k : -1).filter(k => k >= 0);
      return { type: "scattergl", mode: "markers", name: D.nombre_fondo[f],
        x: idxs.map(k => O[idx][k]), y: idxs.map(k => O[idy][k]),
        customdata: idxs.map(k => [O.afp[k], O.periodo[k]]),
        marker: { color: D.color_fondo[f], size: 5, opacity: .45 },
        hovertemplate: `%{customdata[0]} · %{customdata[1]}<br>${vx.corta} = %{x:.2f}<br>${vy.corta} = %{y:.2f}<extra></extra>` };
    });
    Plotly.react("expl-nube", trazas, {
      height: 400, margin: { l: 60, r: 10, t: 10, b: 50 }, font: { family: FUENTE, size: 12 },
      xaxis: { title: { text: vx.etiqueta + " (%)" }, gridcolor: "#e6e1d4", zeroline: false },
      yaxis: { title: { text: vy.corta + " (%)" }, gridcolor: "#e6e1d4", zeroline: false },
      legend: { orientation: "h", y: -0.2 }, paper_bgcolor: "#fff", plot_bgcolor: "#fff" }, config);
    document.querySelectorAll(".expl-pista").forEach(b => b.classList.toggle("activo", b.dataset.par === idx + "|" + idy || b.dataset.par === idy + "|" + idx));
  }

  function pistas() {
    const cont = document.getElementById("expl-pistas");
    cont.innerHTML = `<span class="et">Pares para la exposición:</span>` + PISTAS.map(([a, b, t]) =>
      `<button type="button" class="expl-pista" data-par="${a}|${b}" title="${t}">${D.variables.find(v => v.id === b).corta} × ${D.variables.find(v => v.id === a).corta}<small>${t}</small></button>`).join("");
    cont.querySelectorAll(".expl-pista").forEach(bt => bt.addEventListener("click", () => {
      const [a, b] = bt.dataset.par.split("|");
      const ia = D.variables.findIndex(v => v.id === a), ib = D.variables.findIndex(v => v.id === b);
      ia < ib ? nube(a, b) : nube(b, a);
    }));
  }

  fetch("datos/explorador.json").then(r => r.json()).then(j => { D = j; dibujarMapa(); pistas(); nube("X1_limite", "X2_pct_ext_lag1"); });
})();
