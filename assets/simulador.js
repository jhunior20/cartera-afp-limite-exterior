// Simulador de escenarios: asociación estimada (Tabla 4, col. 3) con IC 95 % Driscoll-Kraay.
// Aporte de cada variable = b·x ; total = Σ b·x ; Var(total) = x' V x (matriz de covarianzas completa).
(function () {
  const CONTROLES = {
    X1_limite: { titulo: "Límite operativo de inversión en el exterior", unidad: "p. p.", modo: "cambio",
      ayuda: "Cambio del límite frente a su nivel actual. Observado: de 24 % a 50 %.", paso: 0.5, rango: [-26, 26] },
    X2_pct_ext_lag1: { titulo: "% de la cartera en el exterior (mes anterior)", unidad: "p. p.", modo: "cambio",
      ayuda: "Cambio del porcentaje invertido afuera. Variable potencialmente endógena: el rezago no garantiza que sea independiente de la rentabilidad.", paso: 1, rango: [-30, 30], aviso: true },
    X3_var_tc: { titulo: "Variación del tipo de cambio en el mes", unidad: "%", modo: "nivel",
      ayuda: "Positivo = el sol se deprecia (sube el precio del dólar).", paso: 0.1 },
    C1_rent_acwi: { titulo: "Rendimiento de la bolsa mundial (ACWI) en el mes", unidad: "%", modo: "nivel",
      ayuda: "Control del modelo.", paso: 0.5 },
    C2_rent_igbvl: { titulo: "Rendimiento de la Bolsa de Lima (IGBVL) en el mes", unidad: "%", modo: "nivel",
      ayuda: "Control del modelo.", paso: 0.5 },
  };
  const PRESETS = [
    { t: "Límite +10 p. p.", d: "¿Se asocia un límite más alto con más rentabilidad? (H1)", v: { X1_limite: 10 } },
    { t: "Sol se deprecia 1 %", d: "Efecto de valoración del tipo de cambio (H3)", v: { X3_var_tc: 1 } },
    { t: "Bolsa mundial −10 %", d: "Un mes de caída bursátil global", v: { C1_rent_acwi: -10 } },
    { t: "Depreciación + caída bursátil", d: "Sol +2 %, bolsa mundial −5 % y de Lima −5 %", v: { X3_var_tc: 2, C1_rent_acwi: -5, C2_rent_igbvl: -5 } },
  ];

  const $ = id => document.getElementById(id);
  const num = (x, d = 2) => (x < 0 ? "−" : "") + Math.abs(x).toFixed(d);
  const conSigno = (x, d = 2) => (x > 0 ? "+" : "") + num(x, d);
  let M, x = {};

  function construir() {
    M.variables.forEach(v => {
      const c = CONTROLES[v.id];
      c.rango = c.rango || [Math.floor(v.min * 10) / 10, Math.ceil(v.max * 10) / 10];
      x[v.id] = 0;
    });
    $("sim-controles").innerHTML = M.variables.map(v => {
      const c = CONTROLES[v.id];
      return `<div class="sim-control${c.aviso ? " con-aviso" : ""}">
        <div class="sim-control-cab"><label for="r-${v.id}"><span class="cod">${v.corta}</span>${c.titulo}</label>
          <output id="o-${v.id}">0</output></div>
        <input type="range" id="r-${v.id}" min="${c.rango[0]}" max="${c.rango[1]}" step="${c.paso}" value="0" aria-describedby="a-${v.id}">
        <div class="sim-escala"><span>${num(c.rango[0], 1)}</span><span>0</span><span>${conSigno(c.rango[1], 1)}</span></div>
        <div class="sim-ayuda" id="a-${v.id}">${c.ayuda}${c.aviso ? ' <span class="etq-aviso">potencialmente endógena</span>' : ""}</div>
      </div>`;
    }).join("") + `<button type="button" class="boton" id="sim-reiniciar">Reiniciar escenario</button>`;
    M.variables.forEach(v => $("r-" + v.id).addEventListener("input", e => { x[v.id] = +e.target.value; marcarPreset(null); calcular(); }));
    $("sim-reiniciar").addEventListener("click", () => aplicar({}));

    $("sim-presets").innerHTML = PRESETS.map((p, i) =>
      `<button type="button" class="sim-preset" data-i="${i}"><strong>${p.t}</strong><span>${p.d}</span></button>`).join("");
    document.querySelectorAll(".sim-preset").forEach(b => b.addEventListener("click", () => { aplicar(PRESETS[+b.dataset.i].v); marcarPreset(b); }));

    $("sim-nota").innerHTML = `Fuente: ${M.fuente}; R² intragrupal = ${M.r2_within.toFixed(3).replace(/^0/, "")}. ` +
      `Intervalos con t(${M.gl}) = ${M.t_critico.toFixed(3)}; el del total usa la matriz de covarianzas Driscoll-Kraay completa, por lo que considera la correlación entre los coeficientes. ` +
      `Los resultados se interpretan como asociaciones estadísticas y no como efectos causales.`;
    aplicar(PRESETS[0].v); marcarPreset(document.querySelector('.sim-preset[data-i="0"]'));
  }

  function marcarPreset(b) { document.querySelectorAll(".sim-preset").forEach(p => p.classList.toggle("activo", p === b)); }

  function aplicar(vals) {
    M.variables.forEach(v => { x[v.id] = vals[v.id] || 0; $("r-" + v.id).value = x[v.id]; });
    calcular();
  }

  function calcular() {
    const t = M.t_critico, filas = [];
    M.variables.forEach((v, i) => {
      const c = CONTROLES[v.id];
      $("o-" + v.id).textContent = (x[v.id] === 0 ? "0" : conSigno(x[v.id], c.paso < 1 ? 1 : 0)) + " " + c.unidad;
      const est = v.b * x[v.id], de = Math.abs(x[v.id]) * v.ee;
      filas.push({ v, c, est, lo: est - t * de, hi: est + t * de, activo: x[v.id] !== 0 });
    });
    const vec = M.variables.map(v => x[v.id]);
    let varTot = 0;
    for (let i = 0; i < vec.length; i++) for (let j = 0; j < vec.length; j++) varTot += vec[i] * M.cov[i][j] * vec[j];
    const tot = filas.reduce((s, f) => s + f.est, 0), sdT = Math.sqrt(Math.max(varTot, 0));
    const tlo = tot - t * sdT, thi = tot + t * sdT, hayAlgo = vec.some(a => a !== 0);
    const sigT = hayAlgo && (tlo > 0 || thi < 0);

    $("sim-total").innerHTML = hayAlgo ? `
      <div class="et">Variación asociada de la rentabilidad mensual</div>
      <div class="valor ${sigT ? "sig" : "nosig"}">${conSigno(tot)} <small>p. p.</small></div>
      <div class="ic">IC 95 %: [${num(tlo)}; ${num(thi)}] p. p.</div>
      <span class="veredicto ${sigT ? "si" : "no"}">${sigT ? "Significativa al 5 %" : "No significativa: el intervalo incluye el cero"}</span>`
      : `<div class="et">Mueve un control o elige un escenario de ejemplo</div><div class="valor nosig">0.00 <small>p. p.</small></div>`;

    // gráfico de aportes (escala común)
    const lim = Math.max(0.5, ...filas.flatMap(f => [Math.abs(f.lo), Math.abs(f.hi)]), Math.abs(tlo), Math.abs(thi)) * 1.1;
    const pos = val => 50 + (val / lim) * 50;
    const fila = (nombre, est, lo, hi, activo, total) => {
      const sig = activo && (lo > 0 || hi < 0);
      return `<div class="sim-fila${activo ? "" : " inactiva"}${total ? " total" : ""}">
        <div class="nom">${nombre}</div>
        <div class="pista"><span class="cero" style="left:50%"></span>
          ${activo ? `<span class="ic-linea ${sig ? "sig" : "nosig"}" style="left:${pos(lo)}%;width:${pos(hi) - pos(lo)}%"></span>
          <span class="punto ${sig ? "sig" : "nosig"}" style="left:${pos(est)}%"></span>` : ""}
        </div>
        <div class="val">${activo ? conSigno(est) : "—"}</div></div>`;
    };
    $("sim-grafico").innerHTML = filas.map(f => fila(`<b>${f.v.corta}</b> ${f.c.titulo.split(" (")[0].split(" en el mes")[0]}`, f.est, f.lo, f.hi, f.activo)).join("")
      + fila("<b>Total</b> del escenario", tot, tlo, thi, hayAlgo, true)
      + `<div class="sim-eje"><span>${num(-lim, 2)}</span><span>0</span><span>${conSigno(lim, 2)} p. p.</span></div>`;

    // lectura en palabras
    const textos = filas.filter(f => f.activo).map(f => {
      const sig = f.lo > 0 || f.hi < 0;
      const accion = f.c.modo === "cambio" ? `Un cambio de ${conSigno(x[f.v.id], 1)} ${f.c.unidad} en ${f.v.corta}`
        : `Un mes con ${f.v.corta} = ${conSigno(x[f.v.id], 1)} %`;
      return `<li><strong>${accion}</strong> se asocia con <strong>${conSigno(f.est)} p. p.</strong> de rentabilidad mensual (IC 95 %: ${num(f.lo)} a ${num(f.hi)}). ` +
        (sig ? `<span class="ok">El intervalo no incluye el cero: asociación significativa al 5 %.</span>`
             : `<span class="gris">El intervalo incluye el cero: no hay evidencia de asociación significativa.</span>`) + `</li>`;
    });
    $("sim-lectura").innerHTML = textos.length ? `<h4>Lectura</h4><ul>${textos.join("")}</ul>` : "";
  }

  fetch("datos/modelo_principal.json").then(r => r.json()).then(j => { M = j; construir(); })
    .catch(() => { $("sim-controles").textContent = "No se pudo cargar el modelo."; });
})();
