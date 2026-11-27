# Autor: Isai Jhunior Laymito Tacza
# Código de matrícula: 2024200505K
# Tema N.º 75: Cartera de las AFP y el límite de inversión en el exterior
# Fecha de extracción: 2026-11-19

# =============================================================================
# 04_analisis.py
# Análisis del panel mensual AFP x fondo (ene-2010 a dic-2025, N = 2 303):
#   1) estadística descriptiva   2) figuras   3) correlaciones
#   4) diagnósticos              5) modelo de efectos fijos (Driscoll-Kraay)
#   6) pruebas de robustez       7) tablas de métodos y anexo (variables, cronología,
#      operacionalización, cobertura, datos y código, correspondencia de archivos)
# Lee datos_procesados/ (base, diccionario y registro de exclusiones) y, solo para X1
# (cronología y sensibilidad de fechas), el crudo de X1 en datos_crudos/. No modifica ninguno.
# Todo lo que genera va a salidas/. Las figuras no llevan títulos generales ni notas:
# el número, el título y la nota de cada tabla y figura van en el artículo (APA 7).
# Los resultados se interpretan como asociaciones, no como efectos causales.
# =============================================================================

import datetime as dt
import hashlib
import platform
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")                       # genera imágenes sin abrir ventanas
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.colors import LinearSegmentedColormap
from scipy import stats
import statsmodels.api as sm
from statsmodels.tsa.stattools import adfuller
from statsmodels.stats.outliers_influence import variance_inflation_factor
from linearmodels.panel import PanelOLS, PooledOLS

# Aviso informativo de statsmodels sobre el formato futuro de adfuller (no afecta resultados)
warnings.filterwarnings("ignore", message="adfuller currently returns")

# --- Meses en español (para etiquetas y nombres de especificaciones) -------------
MESES_ES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"]


def mes_es(periodo) -> str:
    """'2022-04' o Period('2022-04') -> 'abr-2022'."""
    p = pd.Period(periodo, freq="M")
    return f"{MESES_ES[p.month - 1]}-{p.year}"


# --- Parámetros congelados ----------------------------------------------------
CODIGO = "2024200505K"
FECHA_INICIO = "2009-12-01"             # dic-2009: mes base (índice de la figura 2 = 100)
FECHA_CORTE = "2025-12-31"
PERIODO_INICIO = "2010-01"
PERIODO_FIN = "2025-12"
CORTE_LIMITE_FIJO = "2018-09"          # desde aquí el límite queda en 50 %
COVID = ("2020-01", "2021-12")          # ventana de retiros de fondos (robustez)
AFP_COMPLETAS = ["Integra", "Prima", "Profuturo"]
AFP_SALIDA = "Horizonte"                # sale del mercado en 2013 (robustez sin Horizonte)
ANCHO_BANDA = 4                         # Newey-West: floor(4*(T/100)^(2/9)), T = 192
ANCHOS_SENSIBILIDAD = [6, 8]
CIPS_PMAX = 4                           # rezago máximo de la CADF; el rezago de cada unidad se elige por AIC
CIPS_REPLICAS = 2000                    # réplicas Monte Carlo para valores críticos de CIPS
SEMILLA = 505                           # semilla fija (simulación CIPS y desplazamiento visual de X1)
# Meses en que el X2 del sistema (montos SBS) difiere del BCRP (PN01198MM) en más de 0.5 p.p.
# Con rezago de un mes, afectan al X2(t-1) del mes siguiente: esos meses se excluyen SOLO en
# una estimación de sensibilidad (la base y sus rezagos no se recalculan).
MESES_DISCREPANCIA_X2 = ["2022-03", "2022-11"]
MESES_AFECTADOS_X2 = [str(pd.Period(m, freq="M") + 1) for m in MESES_DISCREPANCIA_X2]
NOTA_CORR = ("Correlaciones descriptivas: no se reporta significancia, porque X1, X3, C1 y C2 "
             "se repiten entre fondos cada mes y las observaciones no son independientes.")
NOTA_ASTERISCOS = "* p < .10, ** p < .05, *** p < .01 (calculados con los p-valores sin redondear)"
N_ESPERADO = 2303

# Nombres de las especificaciones de robustez (se usan en la tabla 5, la 5a y la figura 7)
ESP_PRINCIPAL = "Principal: EF + DK"
ESP_COVID = "Sin 2020-2021 (retiros)"
ESP_SIN_HOR = f"Sin {AFP_SALIDA}"
ESP_BAL = "Solo 3 AFP completas (balanceado)"
ESP_DISC = "Sin " + " ni ".join(mes_es(m) for m in MESES_AFECTADOS_X2)
ESP_FECHAS = "X1 con vigencia aproximada al mes siguiente"
# Robustez con las 4 AFP que operan al cierre de la muestra: panel balanceado desde el primer mes
# en que sus 12 unidades AFP-fondo tienen datos (el fondo 3 de Habitat entra en oct-2013)
AFP_VIGENTES = ["Habitat", "Integra", "Prima", "Profuturo"]
INICIO_4AFP = "2013-10"
ESP_4AFP = f"{len(AFP_VIGENTES)} AFP vigentes desde {mes_es(INICIO_4AFP)} (balanceado)"
ESP_SUB1 = "Ene-2010 a ago-2018 (con X1)"
ESP_SUB2 = "Set-2018 a dic-2025 (sin X1)"
ESP_DX2 = "X2 en primeras diferencias: ΔX2(t−1)"
# Selección para la tabla 5a (cuerpo del artículo); la tabla 5 completa va al anexo
SELECCION_5A = [ESP_PRINCIPAL, ESP_COVID, ESP_SIN_HOR, ESP_BAL, ESP_4AFP, ESP_DISC, ESP_FECHAS, ESP_SUB1,
                ESP_SUB2, ESP_DX2]

# Datos de documentación para la tabla del anexo "Datos, código y verificación" (anexo_datos_codigo).
# Endpoints y fechas copiados de 01/02 y del README; el SHA-256 y el tamaño de la base se calculan aquí.
REPOSITORIO = "https://github.com/jhunior20/afp-limite-inversion-exterior-peru"
API_BCRP = "https://estadisticas.bcrp.gob.pe/estadisticas/series/api/"
FECHA_EXTRACCION_API_SBS = "2026-11-05"
FECHA_EXTRACCION_CIRCULARES = "2026-11-19"

# --- Rutas relativas (con respaldo para Spyder) ---------------------------------
try:
    RAIZ = Path(__file__).resolve().parent.parent
except NameError:
    RAIZ = Path.cwd().parent if Path.cwd().name == "codigo" else Path.cwd()
ARCHIVO_DATOS = RAIZ / "datos_procesados" / f"datos_procesados_{CODIGO}.csv"
ARCHIVO_DICC = RAIZ / "datos_procesados" / "diccionario_variables.csv"
ARCHIVO_EXCL = RAIZ / "datos_procesados" / "registro_exclusiones.csv"
# Insumo adicional declarado (solo lectura): fechas de vigencia de X1 para la tabla A1
ARCHIVO_X1_CRUDO = RAIZ / "datos_crudos" / f"datos_crudos_web_X1_limite_operativo_{CODIGO}.csv"
ARCHIVO_CIRCULARES = RAIZ / "datos_crudos" / f"datos_crudos_bcrp_circulares_{CODIGO}.csv"
DIR_SAL = RAIZ / "salidas"
ARCHIVO_LOG = RAIZ / "log_ejecucion.txt"

# --- Nombres y estilo -------------------------------------------------------------
VARS_X = ["X1_limite", "X2_pct_ext_lag1", "X3_var_tc", "C1_rent_acwi", "C2_rent_igbvl"]
ETIQ = {
    "Y_rentab": "Y: Rentabilidad log. mensual del valor cuota",
    "X1_limite": "X1: Límite operativo",
    "X2_pct_ext": "X2: % en el exterior (t)",
    "X2_pct_ext_lag1": "X2: % en el exterior (t−1)",
    "X3_var_tc": "X3: Var. tipo de cambio",
    "C1_rent_acwi": "C1: Bolsa mundial (ACWI)",
    "C2_rent_igbvl": "C2: Bolsa de Lima (BVL)",
}
ETIQ_CORTA = {"Y_rentab": "Y", "X1_limite": "X1", "X2_pct_ext_lag1": "X2(t−1)",
              "X3_var_tc": "X3", "C1_rent_acwi": "C1", "C2_rent_igbvl": "C2"}
EJE_Y = "Rentabilidad log. mensual (%)"

# Paleta validada (CVD y visión normal) para 3 series; tinta y superficie neutras
COLOR_FONDO = {1: "#2a78d6", 2: "#eb6834", 3: "#1baf7a"}
NOMBRE_FONDO = {1: "Fondo 1 (conservador)", 2: "Fondo 2 (mixto)", 3: "Fondo 3 (crecimiento)"}
TINTA, TINTA_2, TINTA_3 = "#0b0b0b", "#52514e", "#8a8984"
REJILLA, SUPERFICIE = "#e6e5e1", "#ffffff"
DIVERGENTE = LinearSegmentedColormap.from_list(
    "azul_gris_rojo", ["#104281", "#3987e5", "#f0efec", "#e66767", "#a52a2a"])

plt.rcParams.update({
    "figure.facecolor": SUPERFICIE, "axes.facecolor": SUPERFICIE,
    "savefig.facecolor": SUPERFICIE, "savefig.dpi": 300, "savefig.bbox": "tight",
    "font.size": 9, "axes.titlesize": 9.5, "axes.labelsize": 9,
    "axes.edgecolor": TINTA_3, "axes.linewidth": 0.6,
    "axes.labelcolor": TINTA_2, "xtick.color": TINTA_2, "ytick.color": TINTA_2,
    "axes.titlecolor": TINTA, "text.color": TINTA,
    "axes.grid": True, "grid.color": REJILLA, "grid.linewidth": 0.6, "grid.linestyle": "-",
    "axes.spines.top": False, "axes.spines.right": False,
    "legend.frameon": False, "legend.fontsize": 8,
    "lines.linewidth": 1.6, "lines.solid_capstyle": "round", "lines.solid_joinstyle": "round",
})


# --- Utilidades ----------------------------------------------------------------------
def log(mensaje: str) -> None:
    linea = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} | 04_analisis | {mensaje}"
    print(linea)
    with open(ARCHIVO_LOG, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


def estrellas(p: float) -> str:
    """Asteriscos con el p-valor SIN redondear (ver NOTA_ASTERISCOS)."""
    return "***" if p < 0.01 else "**" if p < 0.05 else "*" if p < 0.10 else ""


def sin_cero(x: float, dec: int = 3) -> str:
    """APA 7: sin cero inicial en valores que no pueden superar 1 (p, r, R²). Solo presentación."""
    s = f"{x:.{dec}f}"
    return s.replace("0.", ".", 1) if s.startswith(("0.", "-0.")) else s


def fmt_p(p: float) -> str:
    """p-valor en formato APA: '< .001' o tres decimales sin cero inicial."""
    if pd.isna(p):
        return ""
    return "< .001" if p < 0.001 else sin_cero(p, 3)


def p_txt(p: float) -> str:
    """'p < .001' o 'p = .047' (para el resumen en texto)."""
    return "p < .001" if p < 0.001 else f"p = {sin_cero(p, 3)}"


def a_latex(df: pd.DataFrame, ruta: Path, alinear: str = None, sin_escapar: tuple = ()) -> None:
    """Escribe una tabla tabular con booktabs (sin depender de jinja2).
    Las columnas de sin_escapar ya traen LaTeX (p. ej., \\href) y se copian tal cual."""
    alinear = alinear or "l" + "r" * (df.shape[1] - 1)
    esc = lambda s: (str(s).replace("{", r"\{").replace("}", r"\}")
                     .replace("%", r"\%").replace("_", r"\_").replace("&", r"\&")
                     .replace("<", "$<$").replace(">", "$>$"))
    filas = [r"\begin{tabular}{" + alinear + "}", r"\toprule",
             " & ".join(esc(c) for c in df.columns) + r" \\", r"\midrule"]
    libres = [c in sin_escapar for c in df.columns]
    filas += [" & ".join(v if lib else esc(v) for v, lib in zip(fila, libres)) + r" \\"
              for fila in df.astype(str).values]
    filas += [r"\bottomrule", r"\end{tabular}"]
    ruta.write_text("\n".join(filas) + "\n", encoding="utf-8")


def guardar_tabla(df: pd.DataFrame, nombre: str, alinear: str = None,
                  tex: pd.DataFrame = None, sin_escapar: tuple = ()) -> None:
    """CSV con todas las columnas; el .tex usa `tex` si se entrega (p. ej., con enlaces \\href)."""
    df.to_csv(DIR_SAL / f"{nombre}.csv", index=False, encoding="utf-8")
    a_latex(df if tex is None else tex, DIR_SAL / f"{nombre}.tex", alinear, sin_escapar)
    log(f"Tabla guardada: {nombre} (.csv y .tex)")


def guardar_figura(fig, nombre: str) -> None:
    fig.savefig(DIR_SAL / f"{nombre}.png")
    plt.close(fig)
    log(f"Figura guardada: {nombre}.png")


def cargar_panel() -> pd.DataFrame:
    df = pd.read_csv(ARCHIVO_DATOS)
    assert len(df) == N_ESPERADO, f"N = {len(df)}, se esperaba {N_ESPERADO}"
    df["fecha"] = pd.PeriodIndex(df["periodo"], freq="M").to_timestamp()
    df["unidad"] = df["afp"] + "-F" + df["fondo"].astype(str)
    log(f"Datos leídos: {len(df)} filas, {df['unidad'].nunique()} unidades AFP-fondo")
    return df


# --- 1) Descriptivos ------------------------------------------------------------------
def tabla_descriptivos(df: pd.DataFrame) -> None:
    vars_ = ["Y_rentab", "X1_limite", "X2_pct_ext_lag1", "X3_var_tc", "C1_rent_acwi", "C2_rent_igbvl"]
    filas = []
    for v in vars_:
        s = df[v]
        filas.append([ETIQ[v], len(s), s.mean(), s.std(), s.min(), s.quantile(.25),
                      s.median(), s.quantile(.75), s.max()])
    t = pd.DataFrame(filas, columns=["Variable", "N", "Media", "DE", "Mín.", "P25",
                                     "Mediana", "P75", "Máx."])
    guardar_tabla(t.round(3), "tabla1_descriptivos")

    por_fondo = []
    for f in [1, 2, 3]:
        g = df[df["fondo"] == f]
        por_fondo.append([NOMBRE_FONDO[f], len(g),
                          g["Y_rentab"].mean(), g["Y_rentab"].std(),
                          g["Y_rentab"].min(), g["Y_rentab"].max(),
                          g["X2_pct_ext"].mean(), g["X2_pct_ext"].std()])
    t2 = pd.DataFrame(por_fondo, columns=["Fondo", "N", "Y media", "Y DE", "Y mín.", "Y máx.",
                                          "X2 media", "X2 DE"])
    guardar_tabla(t2.round(3), "tabla1b_descriptivos_por_fondo")


# --- 2) Figuras descriptivas ----------------------------------------------------------
# Sin títulos generales, notas metodológicas ni comentarios dentro de las imágenes; se
# conservan ejes, unidades, fechas, escalas, leyendas y etiquetas necesarias.
def eje_fechas(ax) -> None:
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.set_xlim(pd.Timestamp("2010-01-01"), pd.Timestamp("2026-06-01"))


def figura_limite_vs_exterior(df: pd.DataFrame) -> None:
    """Figura 1, en un solo eje (%): límite operativo X1 (uno solo para todo el sistema) y % de la
    cartera invertido en el exterior por tipo de fondo, PROMEDIO SIMPLE entre las AFP disponibles
    cada mes. Las líneas de color no son AFP. Es descriptiva: no evalúa cumplimiento del límite."""
    fig, ax = plt.subplots(figsize=(6.5, 4.0))
    lim = df.drop_duplicates("fecha").sort_values("fecha")
    ax.step(lim["fecha"], lim["X1_limite"], where="post", color=TINTA, lw=2.2, zorder=4,
            label="Límite operativo (X1)")
    for f in [1, 2, 3]:
        s_f = df[df["fondo"] == f].groupby("fecha")["X2_pct_ext"].mean()   # promedio simple entre AFP
        ax.plot(s_f.index, s_f.values, color=COLOR_FONDO[f], lw=1.6,
                label=f"{NOMBRE_FONDO[f]}: promedio entre AFP")
    ax.set_ylabel("% de la cartera")
    ax.set_ylim(0, 75)
    eje_fechas(ax)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.09), ncol=2, fontsize=7.5,
              handlelength=1.8, columnspacing=1.4)
    fig.tight_layout()
    guardar_figura(fig, "figura1_limite_vs_exterior")


def figura_rentabilidad_acumulada(df: pd.DataFrame) -> dict:
    """Figura 2. Índice sintético por tipo de fondo, base dic-2009 = 100.
    Cada mes se promedia (promedio simple) la rentabilidad logarítmica de las AFP disponibles
    y se acumula desde ene-2010:  I(dic-2009) = 100;  I(t) = 100 * exp(suma de los promedios
    de ene-2010 a t / 100). La composición de AFP cambia (sale Horizonte, entra Habitat).
    No es una rentabilidad oficial del sistema. Devuelve el valor final de cada índice."""
    fig, ax = plt.subplots(figsize=(6.5, 3.2))
    base = pd.Timestamp(FECHA_INICIO)
    meses = list(pd.period_range(PERIODO_INICIO, PERIODO_FIN, freq="M").astype(str))
    finales = {}
    for f in [1, 2, 3]:
        r = df[df["fondo"] == f].groupby("fecha")["Y_rentab"].mean().sort_index()
        assert list(r.index.to_period("M").astype(str)) == meses, "El índice requiere todos los meses"
        indice = pd.concat([pd.Series([100.0], index=[base]), 100 * np.exp(r.cumsum() / 100)])
        assert indice.index[0] == base and indice.iloc[0] == 100.0     # punto base explícito
        finales[f] = float(indice.iloc[-1])
        ax.plot(indice.index, indice.values, color=COLOR_FONDO[f], lw=1.8, label=NOMBRE_FONDO[f])
        ax.annotate(f"Fondo {f}: {indice.iloc[-1]:.0f}", xy=(indice.index[-1], indice.iloc[-1]),
                    xytext=(6, 0), textcoords="offset points", va="center", fontsize=8, color=TINTA_2)
    ax.axhline(100, color=TINTA_3, lw=0.8)
    ax.set_ylabel("Índice sintético (dic-2009 = 100)")
    eje_fechas(ax)
    ax.set_xlim(pd.Timestamp("2009-10-01"), pd.Timestamp("2026-06-01"))
    ax.legend(loc="upper left")
    guardar_figura(fig, "figura2_rentabilidad_acumulada")
    return finales


def figura_distribucion(df: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(6.5, 3.0))
    datos = [df.loc[df["fondo"] == f, "Y_rentab"].values for f in [1, 2, 3]]
    estilo = dict(widths=0.45, patch_artist=True, showfliers=True,
                  medianprops=dict(color=TINTA, lw=1.6),
                  whiskerprops=dict(color=TINTA_2, lw=1), capprops=dict(color=TINTA_2, lw=1),
                  flierprops=dict(marker="o", ms=3, alpha=0.5, markeredgewidth=0))
    try:                                   # matplotlib >= 3.10
        cajas = ax.boxplot(datos, orientation="horizontal", **estilo)
    except TypeError:                      # versiones anteriores
        cajas = ax.boxplot(datos, vert=False, **estilo)
    for i, f in enumerate([1, 2, 3]):
        cajas["boxes"][i].set(facecolor=COLOR_FONDO[f] + "33", edgecolor=COLOR_FONDO[f], lw=1.4)
        cajas["fliers"][i].set(markerfacecolor=COLOR_FONDO[f])
        ax.plot(np.mean(datos[i]), i + 1, marker="D", ms=5, color=COLOR_FONDO[f],
                markeredgecolor=SUPERFICIE, markeredgewidth=1.2, zorder=5)
        ax.text(12.6, i + 1,
                f"DE = {np.std(datos[i], ddof=1):.2f}", va="center", fontsize=8, color=TINTA_2)
    ax.set_yticks([1, 2, 3], [NOMBRE_FONDO[f] for f in [1, 2, 3]])
    ax.axvline(0, color=TINTA_3, lw=0.8)
    ax.set_xlabel(f"{EJE_Y}  ·  ◆ = media")
    ax.set_xlim(-17, 15.5)
    ax.grid(axis="y", visible=False)
    guardar_figura(fig, "figura3_distribucion_rentabilidad")


# --- 3) Correlaciones -----------------------------------------------------------------
def correlaciones(df: pd.DataFrame) -> pd.DataFrame:
    vars_ = ["Y_rentab"] + VARS_X
    n = len(vars_)
    r = df[vars_].corr(method="pearson").values          # solo descripción (sin inferencia)
    filas = []
    for i, a in enumerate(vars_):
        fila = [ETIQ[a]]
        for j in range(n):
            fila.append("1" if i == j else ("" if j > i else sin_cero(r[i, j], 3)))
        filas.append(fila)
    guardar_tabla(pd.DataFrame(filas, columns=["Variable"] + [ETIQ_CORTA[v] for v in vars_]),
                  "tabla2_correlaciones")
    log(NOTA_CORR)

    # Figura 4: mapa de calor (triángulo inferior), divergente azul-gris-rojo
    fig, ax = plt.subplots(figsize=(5.0, 4.2))
    sub_r = r[1:, :-1]                                     # sin diagonal: filas 2..n, columnas 1..n-1
    mascara = np.triu(np.ones_like(sub_r, dtype=bool), k=1)
    im = ax.imshow(np.ma.array(sub_r, mask=mascara), cmap=DIVERGENTE, vmin=-1, vmax=1)
    for i in range(n - 1):
        for j in range(n - 1):
            if j <= i:
                v = sub_r[i, j]
                ax.text(j, i, sin_cero(v, 2), ha="center", va="center",
                        fontsize=8.5, color="#ffffff" if abs(v) > 0.55 else TINTA)
    nombres = [ETIQ_CORTA[v] for v in vars_]
    ax.set_xticks(range(n - 1), nombres[:-1]); ax.set_yticks(range(n - 1), nombres[1:])
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.03)
    cb.outline.set_visible(False); cb.ax.tick_params(labelsize=7.5)
    cb.set_label("Correlación de Pearson", fontsize=8, color=TINTA_2)
    guardar_figura(fig, "figura4_mapa_correlaciones")
    return pd.DataFrame(r, index=vars_, columns=vars_)


def figura_dispersion(df: pd.DataFrame) -> None:
    """Y frente a cada explicativa: puntos por tipo de fondo + recta MCO simple (descriptiva, sin IC).
    X1 se desplaza levemente en horizontal solo para visualizar (se explica en la nota del artículo)."""
    rng = np.random.default_rng(SEMILLA)       # semilla fija: solo para el desplazamiento visual de X1
    fig, ejes = plt.subplots(2, 3, figsize=(7.0, 4.8), sharey=True)
    for ax, v in zip(ejes.flat, VARS_X):
        x = df[v].values.astype(float)
        x_vis = x + (rng.uniform(-0.35, 0.35, len(x)) if v == "X1_limite" else 0)
        for f in [1, 2, 3]:
            m = df["fondo"].values == f
            ax.scatter(x_vis[m], df["Y_rentab"].values[m], s=6, alpha=0.35,
                       color=COLOR_FONDO[f], linewidths=0, label=NOMBRE_FONDO[f])
        pend, inter = np.polyfit(x, df["Y_rentab"].values, 1)     # recta descriptiva (sin inferencia)
        xs = np.linspace(x.min(), x.max(), 100)
        ax.plot(xs, inter + pend * xs, color=TINTA, lw=1.6)
        r = np.corrcoef(x, df["Y_rentab"])[0, 1]
        ax.text(0.03, 0.96, f"r = {sin_cero(r, 2)}", transform=ax.transAxes, va="top",
                fontsize=8, color=TINTA, bbox=dict(boxstyle="round,pad=0.25", fc=SUPERFICIE, ec="none", alpha=0.85))
        ax.set_title(ETIQ[v], loc="left")
        ax.set_xlabel("%")
    ejes.flat[0].set_ylabel(EJE_Y); ejes.flat[3].set_ylabel(EJE_Y)
    leyenda = ejes.flat[5]
    leyenda.axis("off")
    manejadores, nombres = ejes.flat[0].get_legend_handles_labels()
    leg = leyenda.legend(manejadores, nombres, loc="upper left", markerscale=3, title="Tipo de fondo",
                         title_fontsize=8, alignment="left")
    for h in leg.legend_handles:
        h.set_alpha(1)
    fig.tight_layout()
    guardar_figura(fig, "figura5_dispersion_Y_vs_explicativas")


def figura_correlacion_por_fondo(df: pd.DataFrame) -> pd.DataFrame:
    filas = []
    for v in VARS_X:
        for f in [1, 2, 3]:
            g = df[df["fondo"] == f]
            filas.append([v, f, np.corrcoef(g[v], g["Y_rentab"])[0, 1]])
    t = pd.DataFrame(filas, columns=["variable", "fondo", "r"])

    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    alto = 0.24
    for k, v in enumerate(VARS_X):
        for f in [1, 2, 3]:
            fila = t[(t.variable == v) & (t.fondo == f)].iloc[0]
            yv = k + (f - 2) * (alto + 0.03)
            ax.barh(yv, fila.r, height=alto, color=COLOR_FONDO[f], label=NOMBRE_FONDO[f] if k == 0 else None)
            ax.text(fila.r + (0.015 if fila.r >= 0 else -0.015), yv, sin_cero(fila.r, 2),
                    va="center", ha="left" if fila.r >= 0 else "right", fontsize=7, color=TINTA_2)
    ax.set_yticks(range(len(VARS_X)), [ETIQ[v] for v in VARS_X])
    ax.invert_yaxis()
    ax.axvline(0, color=TINTA_2, lw=0.8)
    ax.set_xlim(-0.35, 1.0)
    ax.set_xlabel("Correlación con la rentabilidad mensual (r de Pearson)")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, -0.16), ncol=3, fontsize=7.5)
    guardar_figura(fig, "figura6_correlacion_por_fondo")
    t["variable"] = t["variable"].map(ETIQ)
    t["fondo"] = t["fondo"].map(NOMBRE_FONDO)
    t = t.rename(columns={"variable": "Variable", "fondo": "Fondo", "r": "r (descriptiva)"})
    guardar_tabla(t.assign(**{"r (descriptiva)": t["r (descriptiva)"].map(lambda x: sin_cero(x, 3))}),
                  "tabla2b_correlaciones_por_fondo")
    return t


# --- 4) Diagnósticos -------------------------------------------------------------------
def residuos_ef(df: pd.DataFrame) -> pd.Series:
    d = df.set_index(["unidad", "fecha"])
    res = PanelOLS(d["Y_rentab"], d[VARS_X], entity_effects=True).fit()
    return res.resids


def prueba_cd_pesaran(resid: pd.Series, t_min: int = 3):
    """CD de Pesaran para panel no balanceado: pares con >= t_min meses en común."""
    ancho = resid.unstack(level=0)
    unidades = ancho.columns
    suma, pares, rho_abs = 0.0, 0, []
    for i in range(len(unidades)):
        for j in range(i + 1, len(unidades)):
            par = ancho[[unidades[i], unidades[j]]].dropna()
            if len(par) >= t_min:
                rho = np.corrcoef(par.iloc[:, 0], par.iloc[:, 1])[0, 1]
                suma += np.sqrt(len(par)) * rho
                rho_abs.append(abs(rho)); pares += 1
    cd = suma / np.sqrt(pares)
    return cd, 2 * (1 - stats.norm.cdf(abs(cd))), np.mean(rho_abs), pares


def prueba_wooldridge(df: pd.DataFrame):
    """Wooldridge (2002) para autocorrelación de primer orden en paneles (H0: sin AR(1))."""
    d = df.sort_values(["unidad", "fecha"]).copy()
    d["per"] = pd.PeriodIndex(d["periodo"], freq="M")
    cols = ["Y_rentab"] + VARS_X
    g = d.groupby("unidad")
    consec = g["per"].diff().apply(lambda x: x.n if pd.notna(x) else np.nan) == 1
    dif = g[cols].diff()[consec].dropna()
    unidad = d.loc[dif.index, "unidad"]
    e = sm.OLS(dif["Y_rentab"], dif[VARS_X]).fit().resid
    tmp = pd.DataFrame({"e": e, "unidad": unidad})
    tmp["e_lag"] = tmp.groupby("unidad")["e"].shift(1)
    tmp = tmp.dropna()
    m = sm.OLS(tmp["e"], tmp[["e_lag"]]).fit(cov_type="cluster", cov_kwds={"groups": tmp["unidad"]})
    b, se = m.params["e_lag"], m.bse["e_lag"]
    F = ((b + 0.5) / se) ** 2
    gl2 = tmp["unidad"].nunique() - 1
    return F, 1 - stats.f.cdf(F, 1, gl2), b, gl2


def _cadf(y, ybar, dy, dybar, p, inicio):
    """Regresión CADF de una unidad con p rezagos, desde la fila 'inicio' (muestra común).
    Devuelve el t del coeficiente de y(t-1) y el AIC."""
    T = len(dy)
    cols = [np.ones(T - inicio), y[inicio:-1], ybar[inicio:-1], dybar[inicio:]]
    for j in range(1, p + 1):
        cols += [dy[inicio - j:T - j], dybar[inicio - j:T - j]]
    Xr = np.column_stack(cols); yr = dy[inicio:]
    b, *_ = np.linalg.lstsq(Xr, yr, rcond=None)
    e = yr - Xr @ b
    n, k = Xr.shape
    s2 = e @ e / (n - k)
    t_b = b[1] / np.sqrt(s2 * np.linalg.inv(Xr.T @ Xr)[1, 1])
    aic = n * np.log(e @ e / n) + 2 * k
    return t_b, aic


def _cips(Y: np.ndarray, p) -> tuple:
    """CIPS de Pesaran (2007): promedio de los t de las regresiones CADF con intercepto.
    Y: matriz T x N (panel balanceado); la media transversal recoge la dependencia por un
    factor común. p: entero (mismo rezago para todas las unidades) o "aic" (cada unidad elige
    p entre 0 y CIPS_PMAX por AIC, con la misma muestra efectiva para todas las opciones).
    Devuelve (estadístico, rezagos usados)."""
    ybar = Y.mean(axis=1)
    dY, dybar = np.diff(Y, axis=0), np.diff(ybar)
    ts, usados = [], []
    for i in range(Y.shape[1]):
        args = (Y[:, i], ybar, dY[:, i], dybar)
        if p == "aic":
            cand = [_cadf(*args, q, CIPS_PMAX) for q in range(CIPS_PMAX + 1)]
            q = int(np.argmin([c[1] for c in cand]))
            t_b = _cadf(*args, q, q)[0]          # se reestima con toda la muestra disponible
        else:
            q = int(p); t_b = _cadf(*args, q, q)[0]
        ts.append(t_b); usados.append(q)
    return float(np.mean(ts)), usados


def _simular_cips(p, T: int, N: int, factor: bool, rng) -> np.ndarray:
    """Distribución de CIPS bajo H0 (caminatas aleatorias), replicando el mismo
    procedimiento de rezagos. Con factor=True los choques tienen un factor común con
    cargas heterogéneas, para comprobar que los valores críticos no dependen de la
    dependencia entre unidades."""
    sim = []
    for _ in range(CIPS_REPLICAS):
        e = rng.standard_normal((T, N))
        if factor:
            e = e + rng.uniform(0.5, 1.5, N) * 1.5 * rng.standard_normal((T, 1))
        sim.append(_cips(np.cumsum(e, axis=0), p)[0])
    return np.array(sim)


def subpanel_balanceado(df: pd.DataFrame, var: str) -> np.ndarray:
    sub = df[df["afp"].isin(AFP_COMPLETAS)].pivot(index="fecha", columns="unidad", values=var).sort_index()
    assert not sub.isna().any().any(), "El subpanel para CIPS debe estar balanceado"
    return sub.values


_CACHE_CIPS = {}   # cada prueba se simula una sola vez por corrida (misma semilla => mismo resultado)


def prueba_cips(df: pd.DataFrame, var: str, p="aic", factor=False):
    """CIPS sobre el subpanel balanceado (3 AFP completas, 9 unidades x 192 meses).
    p-valor y valor crítico al 5 % por Monte Carlo bajo H0 con el MISMO procedimiento de
    rezagos (semilla fija = reproducible)."""
    clave = (var, str(p), factor)
    if clave not in _CACHE_CIPS:
        Y = subpanel_balanceado(df, var)
        est, usados = _cips(Y, p)
        T, N = Y.shape
        sim = _simular_cips(p, T, N, factor, np.random.default_rng(SEMILLA))
        _CACHE_CIPS[clave] = (est, float((sim <= est).mean()), float(np.quantile(sim, 0.05)), usados, N, T)
    return _CACHE_CIPS[clave]


def tabla_sensibilidad_cips(df: pd.DataFrame) -> pd.DataFrame:
    """Tabla 3b: CIPS con rezagos fijos 0..PMAX y por AIC; valores críticos con y sin factor común.
    Devuelve los p-valores numéricos (sin redondear) para las decisiones."""
    filas, num = [], []
    for p in list(range(CIPS_PMAX + 1)) + ["aic"]:
        ey, py, _, uy, *_ = prueba_cips(df, "Y_rentab", p)
        ex, px, vc, ux, *_ = prueba_cips(df, "X2_pct_ext_lag1", p)
        vc_f = prueba_cips(df, "X2_pct_ext_lag1", p, factor=True)[2]
        etiqueta = (f"AIC por unidad [Y: {min(uy)}-{max(uy)}; X2: {min(ux)}-{max(ux)}]"
                    if p == "aic" else str(p))
        filas.append([etiqueta, f"{ey:.2f}", fmt_p(py), f"{ex:.2f}", fmt_p(px), f"{vc:.2f}", f"{vc_f:.2f}"])
        num.append({"rezagos": str(p), "p_y": py, "p_x2": px})
    t = pd.DataFrame(filas, columns=["Rezagos CADF", "CIPS Y", "p Y", "CIPS X2(t−1)", "p X2(t−1)",
                                     "VC 5 % (sin factor)", "VC 5 % (con factor común)"])
    guardar_tabla(t, "tabla3b_cips_sensibilidad_rezagos", alinear="lrrrrrr")
    return pd.DataFrame(num)


def decision(p: float) -> str:
    return "Se rechaza H0" if p < 0.05 else "No se rechaza H0"


def decision_cips(sens: pd.DataFrame, col: str) -> str:
    """Si la decisión al 5 % cambia según el rezago (0..PMAX o AIC), el resultado es no concluyente."""
    decisiones = set(sens[col].map(decision))
    return decisiones.pop() if len(decisiones) == 1 else "No concluyente: depende del rezago (tabla 3b)"


def diagnosticos(df: pd.DataFrame) -> dict:
    filas = []      # [prueba, aplicada a, estadístico, p, nota] con valores SIN redondear
    X = sm.add_constant(df[VARS_X])
    vif = {v: variance_inflation_factor(X.values, k) for k, v in enumerate(VARS_X, start=1)}
    for v, val in vif.items():
        filas.append(["Colinealidad (VIF)", ETIQ[v], val, np.nan, "Referencia: VIF < 10"])

    cd, p_cd, rho_m, pares = prueba_cd_pesaran(residuos_ef(df))
    filas.append(["Dependencia transversal (CD de Pesaran)", "Residuos EF", cd, p_cd,
                  f"H0: independencia; |ρ| medio = {sin_cero(rho_m, 2)}; {pares} pares"])

    F, p_w, b_w, gl = prueba_wooldridge(df)
    filas.append(["Autocorrelación (Wooldridge)", "Residuos en diferencias", F, p_w,
                  f"H0: sin AR(1); F(1, {gl})"])

    sens = tabla_sensibilidad_cips(df)
    cips = {}
    for v in ["Y_rentab", "X2_pct_ext_lag1"]:
        est, p_c, vc5, usados, n_u, t_u = prueba_cips(df, v, "aic")
        cips[v] = (est, p_c)
        filas.append(["Raíz unitaria (CIPS)", ETIQ[v], est, p_c,
                      f"H0: raíz unitaria; rezagos por AIC (0-{CIPS_PMAX}; elegidos {min(usados)}-{max(usados)}); "
                      f"VC 5 % = {vc5:.2f}"])
    comunes = df.drop_duplicates("fecha").sort_values("fecha")
    adf = {}
    for v in ["X1_limite", "X3_var_tc", "C1_rent_acwi", "C2_rent_igbvl"]:
        est, p_a = adfuller(comunes[v].values, regression="c", autolag="AIC")[:2]
        adf[v] = (est, p_a)
        filas.append(["Raíz unitaria (ADF, serie común)", ETIQ[v], est, p_a, "H0: raíz unitaria"])

    d = df.set_index(["unidad", "fecha"])
    res = PanelOLS(d["Y_rentab"], d[VARS_X], entity_effects=True).fit()
    filas.append(["Efectos fijos (F convencional)", "Efectos fijos AFP-fondo", res.f_pooled.stat,
                  res.f_pooled.pval, "H0: α_1 = … = α_N; supone errores independientes"])
    w, p_w2, gl_w = wald_efectos_fijos(df)
    filas.append(["Efectos fijos (Wald robusto)", "Efectos fijos AFP-fondo", w, p_w2,
                  f"H0: α_1 = … = α_N; χ²({gl_w}); DK, ancho de banda {ANCHO_BANDA}"])

    t = pd.DataFrame(filas, columns=["Prueba", "Aplicada a", "Estadístico", "p", "Nota"])
    salida = t.assign(Estadístico=t["Estadístico"].map(lambda x: f"{x:.2f}"), p=t["p"].map(fmt_p))
    guardar_tabla(salida, "tabla3_diagnosticos", alinear="llrrl")

    # Tabla 3a (cuerpo del artículo): SELECCIÓN de los resultados calculados arriba (sin transcribir)
    v_max = max(vif, key=vif.get)
    dec_y, dec_x2 = decision_cips(sens, "p_y"), decision_cips(sens, "p_x2")
    resumen = [
        ["Colinealidad (VIF máximo)", ETIQ[v_max], "VIF < 10", vif[v_max], np.nan,
         "Sin colinealidad grave" if vif[v_max] < 10 else "Colinealidad alta"],
        ["CD de Pesaran", "Residuos EF", "Independencia transversal", cd, p_cd, decision(p_cd)],
        ["Wooldridge", "Residuos en diferencias", "Sin autocorrelación de primer orden", F, p_w, decision(p_w)],
        ["CIPS (rezagos por AIC)", ETIQ["Y_rentab"], "Raíz unitaria", *cips["Y_rentab"], dec_y],
        ["CIPS (rezagos por AIC)", ETIQ["X2_pct_ext_lag1"], "Raíz unitaria", *cips["X2_pct_ext_lag1"], dec_x2],
        ["ADF", ETIQ["X1_limite"], "Raíz unitaria", *adf["X1_limite"], decision(adf["X1_limite"][1])],
        ["Wald robusto (DK)", "Efectos fijos AFP-fondo", "α_1 = … = α_N", w, p_w2, decision(p_w2)],
    ]
    t3a = pd.DataFrame(resumen, columns=["Prueba", "Aplicada a", "H0 o criterio", "Estadístico", "p",
                                         "Decisión al 5 %"])
    t3a = t3a.assign(Estadístico=t3a["Estadístico"].map(lambda x: f"{x:.2f}"), p=t3a["p"].map(fmt_p))
    guardar_tabla(t3a, "tabla3a_diagnosticos_resumen", alinear="lllrrl")

    return {"cd_p": p_cd, "rho_m": rho_m, "wool_p": p_w, "adf_x1_p": adf["X1_limite"][1],
            "cips_y_p": cips["Y_rentab"][1], "cips_x2_p": cips["X2_pct_ext_lag1"][1],
            "dec_y": dec_y, "dec_x2": dec_x2, "cips_sens": sens, "wald": (w, p_w2, gl_w),
            "vif_max": (v_max, vif[v_max])}


# --- 5) y 6) Modelos -------------------------------------------------------------------
def cov_driscoll_kraay(Xm: np.ndarray, e: np.ndarray, periodos: pd.PeriodIndex, banda: int,
                       gl_extra: int = 0) -> np.ndarray:
    """Matriz de covarianzas de Driscoll-Kraay (núcleo de Bartlett) que RESPETA EL CALENDARIO:
    los meses ausentes (p. ej., 2020-2021 excluidos) se incluyen con aporte cero, de modo que
    dic-2019 y ene-2022 no se tratan como meses consecutivos.
    Xm: regresores (ya transformados within si hay efectos fijos); e: residuos."""
    h = pd.DataFrame(Xm * e[:, None], index=periodos).groupby(level=0).sum()
    calendario = pd.period_range(h.index.min(), h.index.max(), freq="M")
    h = h.reindex(calendario, fill_value=0.0).values
    S = h.T @ h
    for j in range(1, banda + 1):
        G = h[j:].T @ h[:-j]
        S += (1 - j / (banda + 1)) * (G + G.T)
    XXi = np.linalg.inv(Xm.T @ Xm)
    n, k = Xm.shape
    return XXi @ S @ XXi * n / (n - k - gl_extra)      # misma corrección de g.l. que linearmodels


class Resultado:
    """Coeficientes de linearmodels + errores Driscoll-Kraay con calendario."""
    def __init__(self, base, cov, nombres):
        self.params = base.params
        self.std_errors = pd.Series(np.sqrt(np.diag(cov)), index=nombres)
        # Distribución t con g.l. residuales (n - k - N), igual que linearmodels
        gl = base.df_resid
        tstat = self.params / self.std_errors
        self.pvalues = pd.Series(2 * stats.t.sf(np.abs(tstat), gl), index=nombres)
        c = stats.t.ppf(0.975, gl)
        self._ci = pd.DataFrame({"lower": self.params - c * self.std_errors,
                                 "upper": self.params + c * self.std_errors})
        self.nobs, self.entity_info = base.nobs, base.entity_info
        self.rsquared_within, self.rsquared = base.rsquared_within, base.rsquared

    def conf_int(self):
        return self._ci


def estimar(d: pd.DataFrame, xs: list, efectos=True, cov="kernel", banda=ANCHO_BANDA, entidad="unidad"):
    p = d.set_index([entidad, "fecha"])
    if not efectos:
        mod = PooledOLS(p["Y_rentab"], sm.add_constant(p[xs]))
        return mod.fit(cov_type="kernel", kernel="bartlett", bandwidth=banda) if cov == "kernel" \
            else mod.fit(cov_type=cov)
    base = PanelOLS(p["Y_rentab"], p[xs], entity_effects=True).fit()
    if cov != "kernel":
        return PanelOLS(p["Y_rentab"], p[xs], entity_effects=True).fit(cov_type=cov)
    Xw = (d[xs] - d.groupby(entidad)[xs].transform("mean")).values      # transformación within
    e = base.resids.loc[p.index].values
    V = cov_driscoll_kraay(Xw, e, pd.PeriodIndex(d["periodo"], freq="M"), banda,
                           gl_extra=d[entidad].nunique())
    return Resultado(base, V, xs)


def validar_dk(df: pd.DataFrame) -> None:
    """Control: sin saltos de tiempo, el DK propio debe coincidir con el de linearmodels."""
    p = df.set_index(["unidad", "fecha"])
    ref = PanelOLS(p["Y_rentab"], p[VARS_X], entity_effects=True).fit(
        cov_type="kernel", kernel="bartlett", bandwidth=ANCHO_BANDA)
    propio = estimar(df, VARS_X)
    dif = float(np.max(np.abs(ref.std_errors.values - propio.std_errors.values) / ref.std_errors.values))
    dif_p = float(np.max(np.abs(ref.pvalues.values - propio.pvalues.values)))
    assert dif < 1e-6 and dif_p < 1e-9, f"El DK propio no coincide con linearmodels (EE {dif:.2e}, p {dif_p:.2e})"
    log(f"Control DK: el estimador propio reproduce a linearmodels en la muestra completa (dif. {dif:.1e})")


def wald_efectos_fijos(df: pd.DataFrame):
    """Wald robusto (DK). H0: los efectos fijos de todas las unidades son iguales
    (en MCO con dummies, todas las dummies = 0 respecto de la unidad base)."""
    dum = pd.get_dummies(df["unidad"], drop_first=True, dtype=float)
    Xm = np.column_stack([np.ones(len(df)), df[VARS_X].values, dum.values])
    yv = df["Y_rentab"].values
    b, *_ = np.linalg.lstsq(Xm, yv, rcond=None)
    V = cov_driscoll_kraay(Xm, yv - Xm @ b, pd.PeriodIndex(df["periodo"], freq="M"), ANCHO_BANDA)
    idx = np.arange(1 + len(VARS_X), Xm.shape[1])
    bd, Vd = b[idx], V[np.ix_(idx, idx)]
    w = float(bd @ np.linalg.solve(Vd, bd))
    return w, 1 - stats.chi2.cdf(w, len(idx)), len(idx)


def celda(res, v):
    if v not in res.params.index:
        return "—", "", np.nan, np.nan, np.nan, np.nan
    b, se, p = res.params[v], res.std_errors[v], res.pvalues[v]
    ci = res.conf_int().loc[v]
    return f"{b:.4f}{estrellas(p)}", f"({se:.4f})", b, p, ci["lower"], ci["upper"]


def tabla_principal(df: pd.DataFrame):
    modelos = {
        "(1) MCO agrupado (DK)": estimar(df, VARS_X, efectos=False),
        "(2) Efectos fijos (EE clásicos)": estimar(df, VARS_X, cov="unadjusted"),
        "(3) Efectos fijos (DK), principal": estimar(df, VARS_X),
    }
    filas = []
    for v in VARS_X + ["const"]:
        if v == "const" and "const" not in modelos["(1) MCO agrupado (DK)"].params.index:
            continue
        fila_b, fila_se = [ETIQ.get(v, "Constante")], [""]
        for res in modelos.values():
            c = celda(res, v)
            fila_b.append(c[0]); fila_se.append(c[1])
        filas += [fila_b, fila_se]
    filas.append(["Observaciones"] + [f"{int(r.nobs)}" for r in modelos.values()])
    filas.append(["Unidades AFP-fondo"] + [f"{int(r.entity_info['total'])}" for r in modelos.values()])
    filas.append(["R² (within para EF)"] + [sin_cero(r.rsquared if i == 0 else r.rsquared_within, 3)
                                             for i, r in enumerate(modelos.values())])
    filas.append(["Efectos fijos AFP-fondo", "No", "Sí", "Sí"])
    dk = f"Driscoll-Kraay (ancho de banda {ANCHO_BANDA})"
    filas.append(["Errores estándar", dk, "Clásicos", dk])
    t = pd.DataFrame(filas, columns=["Variable"] + list(modelos.keys()))
    guardar_tabla(t, "tabla4_modelo_principal", alinear="lrrr")
    return modelos["(3) Efectos fijos (DK), principal"]


def robustez(df: pd.DataFrame, principal):
    especs = []      # (nombre, resultado, N, ancho de banda DK)
    especs.append((ESP_PRINCIPAL, principal, len(df), ANCHO_BANDA))
    sin_covid = df[(df["periodo"] < COVID[0]) | (df["periodo"] > COVID[1])]
    especs.append((ESP_COVID, estimar(sin_covid, VARS_X), len(sin_covid), ANCHO_BANDA))
    for f in [1, 2, 3]:
        g = df[df["fondo"] == f]
        especs.append((f"Solo {NOMBRE_FONDO[f]}", estimar(g, VARS_X, entidad="afp"), len(g), ANCHO_BANDA))

    # Sin Horizonte: N calculado y comprobado (no se escribe a mano)
    es_hor = df["afp"] == AFP_SALIDA
    sin_hor = df[~es_hor]
    assert es_hor.any() and len(sin_hor) == len(df) - int(es_hor.sum())
    assert sin_hor["unidad"].nunique() == df["unidad"].nunique() - df.loc[es_hor, "unidad"].nunique()
    log(f"Robustez {ESP_SIN_HOR}: N = {len(sin_hor)} ({int(es_hor.sum())} filas de {AFP_SALIDA} fuera; "
        f"{sin_hor['unidad'].nunique()} unidades)")
    especs.append((ESP_SIN_HOR, estimar(sin_hor, VARS_X), len(sin_hor), ANCHO_BANDA))

    comp = df[df["afp"].isin(AFP_COMPLETAS)]
    assert comp.groupby("unidad").size().nunique() == 1, "El subpanel de 3 AFP debe estar balanceado"
    especs.append((ESP_BAL, estimar(comp, VARS_X), len(comp), ANCHO_BANDA))

    # 4 AFP vigentes desde INICIO_4AFP. Se filtra la base completa: sus rezagos de X2 vienen del 03,
    # calculados antes de cualquier recorte, y NO se recalculan dentro de la muestra recortada
    # (así el primer mes no pierde su X2 rezagado).
    vig = df[df["afp"].isin(AFP_VIGENTES) & (df["periodo"] >= INICIO_4AFP)]
    n_unid_esp = len(AFP_VIGENTES) * 3
    n_meses_esp = len(pd.period_range(INICIO_4AFP, PERIODO_FIN, freq="M"))
    meses_unidad = vig.groupby("unidad")["periodo"].nunique()
    assert vig["unidad"].nunique() == n_unid_esp, \
        f"{ESP_4AFP}: {vig['unidad'].nunique()} unidades, se esperaban {n_unid_esp}"
    assert (meses_unidad == n_meses_esp).all(), \
        f"{ESP_4AFP}: unidades sin los {n_meses_esp} meses: {meses_unidad[meses_unidad != n_meses_esp].to_dict()}"
    assert len(vig) == n_unid_esp * n_meses_esp, \
        f"{ESP_4AFP}: {len(vig)} filas, se esperaban {n_unid_esp * n_meses_esp}"
    assert not vig[["Y_rentab"] + VARS_X].isna().any().any(), f"{ESP_4AFP}: hay valores vacíos"
    log(f"Robustez {ESP_4AFP}: {vig['unidad'].nunique()} unidades x {n_meses_esp} meses = {len(vig)} filas "
        f"({mes_es(vig['periodo'].min())} a {mes_es(vig['periodo'].max())}); X1 toma "
        f"{vig['X1_limite'].nunique()} valores distintos")
    especs.append((ESP_4AFP, estimar(vig, VARS_X), len(vig), ANCHO_BANDA))

    # Sin los meses cuyo X2(t-1) proviene de los meses con discrepancia > 0.5 p.p. frente al BCRP.
    # Solo se excluyen filas: la base y sus rezagos no se recalculan. El DK respeta el hueco del calendario.
    for m in MESES_AFECTADOS_X2:
        assert (df["periodo"] == m).any(), f"{m} no está en la base"
    sin_disc = df[~df["periodo"].isin(MESES_AFECTADOS_X2)]
    log(f"Robustez {ESP_DISC}: N = {len(sin_disc)} ({len(df) - len(sin_disc)} filas fuera; X2(t−1) "
        f"de {', '.join(mes_es(m) for m in MESES_DISCREPANCIA_X2)})")
    especs.append((ESP_DISC, estimar(sin_disc, VARS_X), len(sin_disc), ANCHO_BANDA))

    # Sensibilidad a las fechas de vigencia aproximadas: X1 recalculado desde el crudo suponiendo
    # que esas circulares rigen desde el mes siguiente a su emisión (la base no se modifica)
    d = df.copy()
    d["X1_limite"], meses_cambian = x1_vigencia_desplazada(df)
    log(f"Robustez {ESP_FECHAS}: X1 cambia en {len(meses_cambian)} meses ({', '.join(mes_es(m) for m in meses_cambian)})")
    especs.append((ESP_FECHAS, estimar(d, VARS_X), len(d), ANCHO_BANDA))

    sub1 = df[df["periodo"] < CORTE_LIMITE_FIJO]
    especs.append((ESP_SUB1, estimar(sub1, VARS_X), len(sub1), ANCHO_BANDA))
    sub2 = df[df["periodo"] >= CORTE_LIMITE_FIJO]
    xs2 = [v for v in VARS_X if v != "X1_limite"]
    especs.append((ESP_SUB2, estimar(sub2, xs2), len(sub2), ANCHO_BANDA))
    # Rezagos de 2 y 3 meses: vienen de la base procesada, construidos ANTES de las exclusiones
    for k in [2, 3]:
        d = df.copy(); d["X2_pct_ext_lag1"] = df[f"X2_pct_ext_lag{k}"]; d = d.dropna(subset=["X2_pct_ext_lag1"])
        especs.append((f"X2 con rezago de {k} meses", estimar(d, VARS_X), len(d), ANCHO_BANDA))
    d = df.copy()
    d["X2_pct_ext_lag1"] = df["X2_pct_ext_lag1"] - df["X2_pct_ext_lag2"]     # ΔX2(t-1) = X2(t-1) - X2(t-2)
    d = d.dropna(subset=["X2_pct_ext_lag1"])
    especs.append((ESP_DX2, estimar(d, VARS_X), len(d), ANCHO_BANDA))
    for b in ANCHOS_SENSIBILIDAD:
        especs.append((f"Ancho de banda DK = {b}", estimar(df, VARS_X, banda=b), len(df), b))

    filas, coefs = [], []
    for nombre, res, n, banda in especs:
        fila = [nombre, n, banda]
        for v in VARS_X:
            c = celda(res, v)
            fila.append(f"{c[0]} {c[1]}".strip())
            coefs.append([nombre, n, banda, v, c[2], c[3], c[4], c[5]])
        filas.append(fila)
    t = pd.DataFrame(filas, columns=["Especificación", "N", "Ancho de banda DK"] + [ETIQ_CORTA[v] for v in VARS_X])
    t["X2(t−k)"] = t.pop("X2(t−1)")
    t = t[["Especificación", "N", "Ancho de banda DK", "X1", "X2(t−k)", "X3", "C1", "C2"]]
    guardar_tabla(t, "tabla5_robustez", alinear="lrrrrrrr")

    # Tabla 5a (cuerpo): selección de filas ya calculadas; todas usan el ancho de banda principal
    faltan = set(SELECCION_5A) - set(t["Especificación"])
    assert not faltan, f"Especificaciones no encontradas para la tabla 5a: {faltan}"
    t5a = t.set_index("Especificación").loc[SELECCION_5A].reset_index()
    assert (t5a["Ancho de banda DK"] == ANCHO_BANDA).all()
    guardar_tabla(t5a[["Especificación", "N", "X1", "X2(t−k)", "X3"]], "tabla5a_robustez_seleccion",
                  alinear="lrrrr")
    return pd.DataFrame(coefs, columns=["especificacion", "n", "banda", "variable", "coef", "p",
                                        "ic_inf", "ic_sup"])


def robustez_tramos_x1(df: pd.DataFrame) -> None:
    """X1 por tramos (régimen regulatorio) en lugar del nivel continuo. Base: 24-30 %."""
    d = df.copy()
    d["X1_30_40"] = ((d["X1_limite"] > 30) & (d["X1_limite"] <= 40)).astype(float)
    d["X1_40_50"] = ((d["X1_limite"] > 40) & (d["X1_limite"] < 50)).astype(float)
    d["X1_50"] = (d["X1_limite"] == 50).astype(float)
    xs = ["X1_30_40", "X1_40_50", "X1_50"] + VARS_X[1:]
    res = estimar(d, xs)
    nombres = {"X1_30_40": "Límite >30 % y ≤40 %", "X1_40_50": "Límite >40 % y <50 %", "X1_50": "Límite = 50 %"}
    filas = [[nombres.get(v, ETIQ.get(v, v))] + list(celda(res, v)[:2]) for v in xs]
    filas.append(["Observaciones", f"{int(res.nobs)}", ""])
    t = pd.DataFrame(filas, columns=["Variable", "Coeficiente", f"EE (DK, ancho de banda {ANCHO_BANDA})"])
    guardar_tabla(t, "tabla6_robustez_x1_por_tramos", alinear="lrr")


def figura_coeficientes(coefs: pd.DataFrame) -> None:
    """Coeficientes e IC 95 % de X1, X2 y X3 en todas las especificaciones."""
    vars_fig = ["X1_limite", "X2_pct_ext_lag1", "X3_var_tc"]
    especs = list(dict.fromkeys(coefs["especificacion"]))
    fig, ejes = plt.subplots(1, 3, figsize=(7.2, 5.4), sharey=True)
    for ax, v in zip(ejes, vars_fig):
        sub = coefs[coefs["variable"] == v].set_index("especificacion").reindex(especs)
        for k, (nombre, f) in enumerate(sub.iterrows()):
            if pd.isna(f["coef"]):
                ax.text(0, k, "no estimable", ha="center", va="center", fontsize=7, color=TINTA_3,
                        bbox=dict(boxstyle="round,pad=0.2", fc=SUPERFICIE, ec="none"), zorder=6)
                continue
            principal = k == 0
            col = COLOR_FONDO[1] if principal else TINTA_2
            ax.plot([f["ic_inf"], f["ic_sup"]], [k, k], color=col, lw=2 if principal else 1.4)
            ax.plot(f["coef"], k, "o", ms=6 if principal else 5, color=col,
                    markeredgecolor=SUPERFICIE, markeredgewidth=1.5, zorder=5)
        ax.axvline(0, color=TINTA_3, lw=0.9)
        titulo = {"X1_limite": "X1: Límite operativo", "X2_pct_ext_lag1": "X2: % exterior (t−k)",
                  "X3_var_tc": "X3: Var. tipo de cambio"}[v]
        ax.set_title(titulo, loc="left", fontsize=8.5)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel("Coeficiente (IC 95 %)")
    ejes[0].set_yticks(range(len(especs)), especs, fontsize=7.5)
    ejes[0].invert_yaxis()
    fig.tight_layout()
    guardar_figura(fig, "figura7_coeficientes_robustez")


# --- 7) Tablas de anexo ---------------------------------------------------------------
def estado_vigencia(tipo: str) -> str:
    tipo = str(tipo).strip().lower()
    if tipo.startswith("cronograma"):
        return "Explícita en la circular (cronograma)"
    if "aproximada" in tipo:
        return "Aproximada: fecha de emisión de la circular"
    raise ValueError(f"tipo_vigencia no previsto en el crudo de X1: {tipo}")


def x1_mensual(c: pd.DataFrame) -> pd.Series:
    """Regla del 03: en cada mes rige el último registro con fecha de vigencia <= fin de mes."""
    c = c.sort_values("fecha_vigencia", kind="stable")
    meses = pd.period_range(PERIODO_INICIO, PERIODO_FIN, freq="M")
    cal = pd.DataFrame({"periodo": meses, "fecha_cierre": meses.to_timestamp(how="end").normalize()})
    asign = pd.merge_asof(cal, c[["fecha_vigencia", "porcentaje"]], left_on="fecha_cierre",
                          right_on="fecha_vigencia", direction="backward")
    return asign.assign(periodo=asign["periodo"].astype(str)).set_index("periodo")["porcentaje"]


def x1_vigencia_desplazada(df: pd.DataFrame):
    """X1 alternativo para la sensibilidad de fechas. SOLO los registros con fecha de vigencia
    aproximada (fecha de emisión) pasan al primer día del mes siguiente; las vigencias explícitas
    de los cronogramas no cambian. El crudo se lee y no se modifica; la base tampoco.
    Devuelve la serie alineada con df y la lista de meses en que X1 cambia."""
    crudo = pd.read_csv(ARCHIVO_X1_CRUDO, dtype=str, encoding="utf-8-sig")     # solo lectura
    c = crudo.copy()
    c["fecha_vigencia"] = pd.to_datetime(c["fecha_vigencia"])
    c["porcentaje"] = pd.to_numeric(c["porcentaje"])
    base = df.drop_duplicates("periodo").set_index("periodo")["X1_limite"].sort_index()

    # 1) Sin desplazar, el crudo debe reproducir exactamente el X1 de la base
    assert np.allclose(x1_mensual(c).reindex(base.index).values, base.values), \
        "El crudo de X1 sin desplazar no reproduce el X1 de la base"

    # 2) Desplazar solo las vigencias aproximadas
    aprox = c["tipo_vigencia"].map(estado_vigencia).str.startswith("Aproximada")
    assert aprox.any(), "No hay registros con fecha de vigencia aproximada"
    alt = c.copy()
    alt.loc[aprox, "fecha_vigencia"] = (alt.loc[aprox, "fecha_vigencia"].dt.to_period("M") + 1).dt.to_timestamp()
    assert alt.loc[~aprox, "fecha_vigencia"].equals(c.loc[~aprox, "fecha_vigencia"]), \
        "Se modificó una vigencia explícita"
    assert (alt.loc[aprox, "fecha_vigencia"].dt.day == 1).all(), "Una vigencia desplazada no cae en día 1"
    assert (alt.loc[aprox, "fecha_vigencia"] > c.loc[aprox, "fecha_vigencia"]).all()

    serie = x1_mensual(alt)
    cambian = [p for p in base.index if not np.isclose(serie[p], base[p])]
    assert cambian, "La sensibilidad de fechas no cambia ningún mes"
    log(f"Sensibilidad de fechas de X1: {int(aprox.sum())} registros aproximados desplazados al día 1 del "
        f"mes siguiente; {int((~aprox).sum())} vigencias explícitas sin cambio; crudo y base sin modificar")
    return df["periodo"].map(serie).values, cambian


def tabla_cronologia_limite(df: pd.DataFrame) -> None:
    """Tabla A1: un registro por FECHA DE VIGENCIA (una circular puede fijar varios cambios).
    Lee el crudo de X1 sin modificarlo, aplica la misma regla del 03 (registro vigente al cierre
    de cada mes) y comprueba que reproduce el X1 de la base."""
    crudo = pd.read_csv(ARCHIVO_X1_CRUDO, dtype=str, encoding="utf-8-sig")
    c = crudo.copy()
    c["fecha_vigencia"] = pd.to_datetime(c["fecha_vigencia"])
    c["porcentaje"] = pd.to_numeric(c["porcentaje"])
    c = c.sort_values("fecha_vigencia", kind="stable").reset_index(drop=True)
    c["registro"] = np.arange(len(c))

    meses = pd.period_range(PERIODO_INICIO, PERIODO_FIN, freq="M")
    cal = pd.DataFrame({"periodo": meses, "fecha_cierre": meses.to_timestamp(how="end").normalize()})
    asign = pd.merge_asof(cal, c[["fecha_vigencia", "porcentaje", "registro"]],
                          left_on="fecha_cierre", right_on="fecha_vigencia", direction="backward")
    asign["periodo"] = asign["periodo"].astype(str)
    base = df.drop_duplicates("periodo").set_index("periodo")["X1_limite"].sort_index()
    reconstruido = asign.set_index("periodo")["porcentaje"].reindex(base.index)
    assert np.allclose(reconstruido.values, base.values), "El crudo de X1 no reproduce el X1 de la base"
    rige = asign.groupby("registro")["periodo"].agg(["min", "max"])

    # Enlace oficial de cada circular, tomado del crudo de circulares (solo lectura)
    circ = pd.read_csv(ARCHIVO_CIRCULARES, dtype=str, encoding="utf-8-sig")
    por_circ = circ.groupby("circular")["url_oficial_bcrp"].unique()
    assert (por_circ.str.len() == 1).all(), "Una circular tiene más de un enlace oficial"
    enlace = por_circ.str[0].to_dict()
    assert set(c["circular"]) <= set(enlace), "Falta el enlace oficial de alguna circular"
    assert all(u.startswith("https://www.bcrp.gob.pe/") for u in enlace.values()), "Enlace fuera del portal del BCRP"
    for col in ("fecha_circular", "sha256_pdf"):     # el crudo de circulares coincide con el de X1
        a = c.set_index("circular")[col].groupby(level=0).first()
        b = circ.set_index("circular")[col].groupby(level=0).first()
        assert a.equals(b.reindex(a.index)), f"El crudo de circulares no coincide con el de X1 en {col}"

    filas = []
    for r in c.itertuples():
        if r.registro in rige.index:
            ini, fin = rige.loc[r.registro, "min"], rige.loc[r.registro, "max"]
            periodo_rige = mes_es(ini) if ini == fin else f"{mes_es(ini)} a {mes_es(fin)}"
        else:
            periodo_rige = ("Antes de la muestra" if r.fecha_vigencia < cal["fecha_cierre"].iloc[0]
                            else "No rige al cierre de ningún mes")
        filas.append([r.registro + 1, f"N.° {r.circular}-BCRP", r.fecha_circular,
                      r.fecha_vigencia.strftime("%Y-%m-%d"), f"{r.porcentaje:g}", periodo_rige,
                      estado_vigencia(r.tipo_vigencia), "BCRP (copia del Internet Archive)",
                      str(r.sha256_pdf)[:12], enlace[r.circular]])
    t = pd.DataFrame(filas, columns=["N.º", "Circular", "Fecha de emisión", "Vigencia usada", "Límite (%)",
                                     "Rige al cierre de", "Estado de la fecha de vigencia", "Fuente",
                                     "SHA-256 del PDF (inicio)", "Enlace oficial (BCRP)"])
    log(f"Cronología de X1: {len(t)} registros de vigencia de {c['circular'].nunique()} circulares; "
        f"reproduce el X1 de la base en los {len(base)} meses")
    # En el .tex, el número de circular enlaza a su dirección oficial (requiere \usepackage{hyperref})
    tex = t.drop(columns="Enlace oficial (BCRP)").copy()
    tex["Circular"] = [r"\href{" + u + "}{" + n + "}" for u, n in zip(t["Enlace oficial (BCRP)"], t["Circular"])]
    log(f"Cronología de X1: enlace oficial verificado para las {len(enlace)} circulares")
    guardar_tabla(t, "tablaA1_cronologia_limite", alinear="rllllllll", tex=tex, sin_escapar=("Circular",))


SIMBOLO = {"Y_rentab": "Y", "X1_limite": "X1", "X2_pct_ext": "X2(t)", "X2_pct_ext_lag1": "X2(t−1)",
           "X2_pct_ext_lag2": "X2(t−2)", "X2_pct_ext_lag3": "X2(t−3)", "X3_var_tc": "X3",
           "C1_rent_acwi": "C1", "C2_rent_igbvl": "C2"}


def tabla_operacionalizacion() -> None:
    """Tabla A2: operacionalización generada desde el diccionario (sin las llaves del panel)."""
    d = pd.read_csv(ARCHIVO_DICC, dtype=str, encoding="utf-8-sig").fillna("")
    d = d[d["rol"] != "Llave"]
    faltan = set(["Y_rentab"] + VARS_X) - set(d["variable"])
    assert not faltan, f"Variables del modelo ausentes en el diccionario: {faltan}"
    assert set(d["variable"]) <= set(SIMBOLO), f"Variable sin símbolo: {set(d['variable']) - set(SIMBOLO)}"
    t = pd.DataFrame({"Símbolo": d["variable"].map(SIMBOLO), "Variable en la base": d["variable"],
                      "Rol": d["rol"], "Definición": d["definicion"], "Indicador (fórmula)": d["formula"],
                      "Unidad": d["unidad"], "Frecuencia": d["frecuencia"], "Fuente": d["fuente"],
                      "Vía": d["via"]})
    guardar_tabla(t, "tablaA2_operacionalizacion", alinear="lllllllll")


def tabla_cobertura(df: pd.DataFrame) -> None:
    """Tabla A3: cobertura por AFP-fondo desde la base y el registro de exclusiones."""
    excl = pd.read_csv(ARCHIVO_EXCL, dtype=str, encoding="utf-8-sig")
    excl["fondo"] = excl["fondo"].astype(int)
    unidades = set(zip(df["afp"], df["fondo"]))
    assert set(zip(excl["afp"], excl["fondo"])) <= unidades, "Exclusión de una unidad que no está en la base"
    n_meses = len(pd.period_range(PERIODO_INICIO, PERIODO_FIN, freq="M"))
    filas = []
    for (afp, fondo), g in df.groupby(["afp", "fondo"], sort=False):
        per = pd.PeriodIndex(g["periodo"], freq="M")
        assert len(per) == (per.max() - per.min()).n + 1, f"{afp} F{fondo}: meses faltantes en su cobertura"
        e = excl[(excl["afp"] == afp) & (excl["fondo"] == fondo)].sort_values("periodo")
        detalle = "; ".join(f"{mes_es(r.periodo)}: {r.motivo.split(':')[0]}" for r in e.itertuples())
        balanceado = afp in AFP_COMPLETAS
        if balanceado:
            assert len(g) == n_meses, f"{afp} F{fondo} no cubre los {n_meses} meses"
        filas.append([afp, fondo, mes_es(per.min()), mes_es(per.max()), len(g), len(e), detalle or "—",
                      "Sí" if balanceado else "No"])
    t = pd.DataFrame(filas, columns=["AFP", "Fondo", "Primer mes", "Último mes", "Observaciones",
                                     "Filas no incluidas", "Detalle de filas no incluidas", "Panel balanceado"])
    assert t["Observaciones"].sum() == len(df) == N_ESPERADO
    n10a = int(excl["paso"].str.startswith("Paso 10a").sum())
    n10b = int(excl["paso"].str.startswith("Paso 10b").sum())
    assert n10a + n10b == len(excl)
    bal = t[t["Panel balanceado"] == "Sí"]
    per_df = pd.PeriodIndex(df["periodo"], freq="M")
    totales = pd.DataFrame([
        ["Total panel principal", "", mes_es(per_df.min()), mes_es(per_df.max()), int(t["Observaciones"].sum()),
         len(excl), f"{n10a} sin mes previo (paso 10a) y {n10b} exclusiones (paso 10b)", ""],
        ["Subtotal panel balanceado", "", mes_es(per_df.min()), mes_es(per_df.max()),
         int(bal["Observaciones"].sum()), int(bal["Filas no incluidas"].sum()), ", ".join(AFP_COMPLETAS), "Sí"],
    ], columns=t.columns)
    t = pd.concat([t, totales], ignore_index=True)
    log(f"Cobertura: {len(df)} observaciones en {len(filas)} unidades; balanceado = {int(bal['Observaciones'].sum())}")
    guardar_tabla(t, "tablaA3_cobertura_panel", alinear="lrllrrll")


# Rol de cada variable en el artículo. El código comprueba que sea coherente con el rol del
# diccionario; ninguna variable explicativa se presenta como exógena.
ROL_METODOS = {
    "Y_rentab": ("Dependiente", "Dependiente"),
    "X1_limite": ("Explicativa principal", "Explicativa de interés"),
    "X2_pct_ext_lag1": ("Explicativa", "Explicativa, potencialmente endógena"),
    "X3_var_tc": ("Explicativa", "Explicativa"),
    "C1_rent_acwi": ("Control", "Control"),
    "C2_rent_igbvl": ("Control", "Control"),
}


def tabla_variables_metodos() -> None:
    """Tabla resumida para Métodos (Variable, Rol, Definición), generada desde el diccionario
    (la misma fuente de la tabla A2 de operacionalización)."""
    d = pd.read_csv(ARCHIVO_DICC, dtype=str, encoding="utf-8-sig").fillna("").set_index("variable")
    filas = []
    for v in ["Y_rentab"] + VARS_X:
        rol_dicc, rol_art = ROL_METODOS[v]
        assert d.loc[v, "rol"] == rol_dicc, f"{v}: rol en el diccionario = {d.loc[v, 'rol']}, se esperaba {rol_dicc}"
        filas.append([ETIQ[v], rol_art, d.loc[v, "definicion"]])
    t = pd.DataFrame(filas, columns=["Variable", "Rol", "Definición"])
    guardar_tabla(t, "tabla_metodos_variables", alinear="lll")


def tabla_datos_codigo() -> None:
    """Tabla del anexo: repositorio, código, endpoints, ventana, fechas, base y SHA-256 (calculado)."""
    base = pd.read_csv(ARCHIVO_DATOS)
    sha = hashlib.sha256(ARCHIVO_DATOS.read_bytes()).hexdigest()
    filas = [
        ["Repositorio", REPOSITORIO],
        ["Código", "codigo/01_extraccion_api.py, 02_scraping_web.py, 03_limpieza_datos.py y 04_analisis.py, "
                   "ejecutados en ese orden"],
        ["Entorno", f"Python {platform.python_version()}; versiones de las librerías en requirements.txt"],
        ["X3 (API BCRPData)", f"{API_BCRP}PN01216PM/json/2009-12/2025-12"],
        ["C2 (API BCRPData)", f"{API_BCRP}PD38026MD/json/2009-12-01/2025-12-31"],
        ["C1 (yfinance)", 'yf.download("ACWI", start="2009-12-01", end="2026-01-01", interval="1d", '
                          'auto_adjust=True)'],
        ["Y y X2, 2015-2025 (SBS)", "https://intranet2.sbs.gob.pe/estadistica/financiera/{AÑO}/{Mes}/"
                                    "FP-1359-{mm}{AÑO}.XLS y FP-1356-{mm}{AÑO}.XLS"],
        ["Y y X2, 2009-2014 (SBS)", "https://intranet2.sbs.gob.pe/estadistica/spp/{AÑO}/{Mes}/FP-1231-{mm}{AÑO}.ZIP"],
        ["X1 (Internet Archive)", "Índice https://web.archive.org/cdx/search/cdx y descarga desde "
                                  "https://web.archive.org/web/{marca}id_/{URL oficial}"],
        ["Contraste de X2 (API BCRPData)", f"{API_BCRP}PN01198MM/json/2009-12/2025-12"],
        ["Ventana y fecha de corte", f"FECHA_INICIO = {FECHA_INICIO}; FECHA_CORTE = {FECHA_CORTE} "
                                     f"({mes_es(pd.Period(FECHA_INICIO[:7], freq='M'))} solo como mes base)"],
        ["Fechas de extracción", f"API y SBS: {FECHA_EXTRACCION_API_SBS}; circulares y PN01198MM: "
                                 f"{FECHA_EXTRACCION_CIRCULARES}"],
        ["Base procesada", f"datos_procesados/{ARCHIVO_DATOS.name} ({len(base)} filas x {base.shape[1]} columnas)"],
        ["SHA-256 de la base", sha],
        ["Diccionario", "datos_procesados/diccionario_variables.csv (también .xlsx y .md)"],
        ["Copias de las circulares", f"datos_crudos/datos_crudos_bcrp_circulares_{CODIGO}.csv (URL oficial, URL "
                                     "de la copia, fecha de captura y SHA-256 de cada PDF)"],
        ["Verificaciones", "docs/verificacion/ y datos_procesados/registro_exclusiones.csv"],
        ["Semilla", f"{SEMILLA} (CIPS con {CIPS_REPLICAS} réplicas; desplazamiento visual de puntos de X1)"],
    ]
    log(f"SHA-256 de la base procesada: {sha}")
    guardar_tabla(pd.DataFrame(filas, columns=["Elemento", "Detalle"]), "anexo_datos_codigo", alinear="ll")


# Correspondencia entre el artículo y salidas/. Si cambia la numeración del artículo, se edita aquí.
CORRESPONDENCIA = [
    ("Tabla 1", "Variables del modelo", "tabla_metodos_variables"),
    ("Figura 1", "Límite operativo y % en el exterior por tipo de fondo", "figura1_limite_vs_exterior.png"),
    ("Figura 2", "Índice sintético de rentabilidad acumulada", "figura2_rentabilidad_acumulada.png"),
    ("Tabla 2", "Estadísticos descriptivos", "tabla1_descriptivos"),
    ("Figura 3", "Distribución de la rentabilidad por tipo de fondo", "figura3_distribucion_rentabilidad.png"),
    ("Figura 4", "Rentabilidad frente a cada variable explicativa", "figura5_dispersion_Y_vs_explicativas.png"),
    ("Tabla 3", "Pruebas de diagnóstico", "tabla3a_diagnosticos_resumen"),
    ("Tabla 4", "Modelo principal y especificaciones de referencia", "tabla4_modelo_principal"),
    ("Figura 5", "Coeficientes de las especificaciones de robustez", "figura7_coeficientes_robustez.png"),
    ("Tabla A1", "Datos, código y verificación", "anexo_datos_codigo"),
    ("Tabla A2", "Operacionalización de las variables", "tablaA2_operacionalizacion"),
    ("Tabla A3", "Cronología del límite operativo", "tablaA1_cronologia_limite"),
    ("Tabla A4", "Correspondencia entre el artículo y los archivos", "anexo_correspondencia_archivos"),
    ("Citada en el texto", "Matriz de correlaciones", "tabla2_correlaciones"),
    ("Citada en el texto", "Prueba CIPS con distintos rezagos", "tabla3b_cips_sensibilidad_rezagos"),
    ("Citada en el texto", "Todas las especificaciones de robustez", "tabla5_robustez"),
    ("Citada en el texto", "Límite por tramos", "tabla6_robustez_x1_por_tramos"),
    ("Solo repositorio", "Descriptivos por fondo", "tabla1b_descriptivos_por_fondo"),
    ("Solo repositorio", "Correlaciones por fondo", "tabla2b_correlaciones_por_fondo"),
    ("Solo repositorio", "Diagnósticos completos", "tabla3_diagnosticos"),
    ("Solo repositorio", "Selección de robustez", "tabla5a_robustez_seleccion"),
    ("Solo repositorio", "Cobertura del panel", "tablaA3_cobertura_panel"),
    ("Solo repositorio", "Mapa de correlaciones", "figura4_mapa_correlaciones.png"),
    ("Solo repositorio", "Correlaciones por fondo (figura)", "figura6_correlacion_por_fondo.png"),
    ("Solo repositorio", "Resumen de resultados", "resumen_resultados.txt"),
]


def tabla_correspondencia() -> None:
    """Tabla del anexo que relaciona cada tabla y figura del artículo con su archivo.
    Comprueba que cada archivo exista (salvo esta misma tabla y el resumen, que se escriben después)."""
    filas = []
    for elemento, contenido, archivo in CORRESPONDENCIA:
        nombre = archivo if "." in archivo else f"{archivo}.csv y .tex"
        if archivo not in ("anexo_correspondencia_archivos", "resumen_resultados.txt"):
            ruta = DIR_SAL / (archivo if "." in archivo else f"{archivo}.csv")
            assert ruta.exists(), f"Falta {ruta.name} para la correspondencia"
        filas.append([elemento, contenido, nombre])
    guardar_tabla(pd.DataFrame(filas, columns=["Elemento del artículo", "Contenido", "Archivo en salidas/"]),
                  "anexo_correspondencia_archivos", alinear="lll")


# --- Proceso principal ---------------------------------------------------------------
def main() -> None:
    DIR_SAL.mkdir(parents=True, exist_ok=True)
    log("Inicio del análisis")
    df = cargar_panel()

    tabla_descriptivos(df)
    figura_limite_vs_exterior(df)
    indice_final = figura_rentabilidad_acumulada(df)
    figura_distribucion(df)
    correlaciones(df)
    figura_dispersion(df)
    figura_correlacion_por_fondo(df)

    validar_dk(df)
    diag = diagnosticos(df)
    principal = tabla_principal(df)
    coefs = robustez(df, principal)
    robustez_tramos_x1(df)
    figura_coeficientes(coefs)

    tabla_cronologia_limite(df)
    tabla_operacionalizacion()
    tabla_cobertura(df)
    tabla_variables_metodos()
    tabla_datos_codigo()
    tabla_correspondencia()

    # Resumen en texto para redactar los resultados (todas las cifras salen de lo calculado arriba)
    lineas = [f"RESUMEN DEL MODELO PRINCIPAL (EF + Driscoll-Kraay, ancho de banda {ANCHO_BANDA})",
              f"N = {int(principal.nobs)} | unidades = {int(principal.entity_info['total'])} | "
              f"R² within = {sin_cero(principal.rsquared_within, 3)}", ""]
    for v in VARS_X:
        b, se, p = principal.params[v], principal.std_errors[v], principal.pvalues[v]
        ci = principal.conf_int().loc[v]
        lineas.append(f"{ETIQ[v]:32s} b = {b: .4f}  EE = {se:.4f}  {p_txt(p):10s}  "
                      f"IC95 = [{ci['lower']:.4f}; {ci['upper']:.4f}]")
    w, p_wald, gl_w = diag["wald"]
    lineas += ["", f"CD de Pesaran: {p_txt(diag['cd_p'])} (|ρ| medio = {sin_cero(diag['rho_m'], 2)}) | "
                   f"Wooldridge: {p_txt(diag['wool_p'])} | ADF de X1: {p_txt(diag['adf_x1_p'])}",
               f"Wald robusto de efectos fijos: χ²({gl_w}) = {w:.2f}, {p_txt(p_wald)}",
               f"CIPS Y (rezagos por AIC): {p_txt(diag['cips_y_p'])} -> {diag['dec_y']}",
               f"CIPS X2(t−1) (rezagos por AIC): {p_txt(diag['cips_x2_p'])} -> {diag['dec_x2']}"]
    sens = diag["cips_sens"]
    fijos = sens[sens["rezagos"] != "aic"]
    rechaza = fijos.loc[fijos["p_x2"] < 0.05, "rezagos"].tolist()
    no_rechaza = fijos.loc[fijos["p_x2"] >= 0.05, "rezagos"].tolist()
    lineas.append(f"  Sensibilidad CIPS X2(t−1), rezagos fijos: rechaza H0 al 5 % con "
                  f"{', '.join(rechaza) or 'ninguno'}; no la rechaza con {', '.join(no_rechaza) or 'ninguno'}.")

    def fila_coef(esp, var):
        return coefs[(coefs["especificacion"] == esp) & (coefs["variable"] == var)].iloc[0]
    dx2 = fila_coef(ESP_DX2, "X2_pct_ext_lag1")
    p_x2 = principal.pvalues["X2_pct_ext_lag1"]
    misma = (p_x2 < 0.05) == (dx2["p"] < 0.05)
    lineas.append(f"Robustez con ΔX2(t−1): b = {dx2['coef']:.4f}, {p_txt(dx2['p'])}. "
                  f"¿Misma decisión al 5 % que X2(t−1) en el modelo principal ({p_txt(p_x2)})? "
                  f"{'Sí' if misma else 'No'}.")
    lineas.append("")
    for esp in [ESP_SIN_HOR, ESP_BAL, ESP_4AFP, ESP_DISC, ESP_FECHAS]:
        x1, x2 = fila_coef(esp, "X1_limite"), fila_coef(esp, "X2_pct_ext_lag1")
        lineas.append(f"{esp} (N = {int(x1['n'])}): X1 b = {x1['coef']:.4f}, {p_txt(x1['p'])} | "
                      f"X2(t−1) b = {x2['coef']:.4f}, {p_txt(x2['p'])}")
    lineas.append(f"Índice sintético a dic-2025 (dic-2009 = 100): "
                  + ", ".join(f"Fondo {f} = {v:.1f}" for f, v in indice_final.items()))
    lineas += ["", "DATOS PARA LAS NOTAS DE TABLAS Y FIGURAS",
               f"Asteriscos: {NOTA_ASTERISCOS}",
               f"Errores estándar: Driscoll-Kraay, núcleo de Bartlett, ancho de banda {ANCHO_BANDA} "
               f"(sensibilidad: {', '.join(map(str, ANCHOS_SENSIBILIDAD))})",
               f"CIPS: subpanel balanceado de {len(AFP_COMPLETAS) * 3} AFP-fondo x "
               f"{len(pd.period_range(PERIODO_INICIO, PERIODO_FIN, freq='M'))} meses; rezagos 0-{CIPS_PMAX} "
               f"(AIC); {CIPS_REPLICAS} réplicas Monte Carlo; semilla {SEMILLA}",
               f"Exclusión de sensibilidad X2: {', '.join(mes_es(m) for m in MESES_AFECTADOS_X2)} "
               f"(X2 rezagado de {', '.join(mes_es(m) for m in MESES_DISCREPANCIA_X2)})",
               f"Correlaciones: {NOTA_CORR}"]
    (DIR_SAL / "resumen_resultados.txt").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    for l in lineas:
        log(l)
    log("Fin del análisis")


if __name__ == "__main__":
    main()
