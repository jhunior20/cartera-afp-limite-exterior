# Autor: Isai Jhunior Laymito Tacza
# Código de matrícula: 2024200505K
# Tema N.º 75: Cartera de las AFP y el límite de inversión en el exterior
# Fecha de extracción: 2026-11-19

# =============================================================================
# 03_limpieza_datos.py
# Convierte los 6 archivos crudos (cada uno con su frecuencia y formato) en un
# panel mensual AFP x fondo x mes, enero 2010 - diciembre 2025.
# Criterio único de frecuencia: ÚLTIMO dato disponible de cada mes (cierre).
# Los archivos crudos NO se modifican: solo se leen.
# =============================================================================

import hashlib
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

# --- Parámetros congelados ----------------------------------------------------
CODIGO = "2024200505K"
FECHA_INICIO = "2009-12-01"     # dic-2009 = mes base (solo para calcular ene-2010)
FECHA_CORTE = "2025-12-31"
PERIODO_INICIO = "2010-01"      # primer mes de la muestra final
PERIODO_FIN = "2025-12"         # último mes de la muestra final
FONDOS = [1, 2, 3]              # se excluye el Fondo 0
DECIMALES_BASE = 10             # redondeo de la base procesada (SHA-256 estable entre sistemas)

# Orden de presentación de las AFP en la base procesada:
# primero las que operan todo el periodo (2010-2025), luego las que tienen
# historia parcial, en orden cronológico: Horizonte (sale en 2013) y
# Habitat (entra en 2013). El orden no cambia ningún valor.
ORDEN_AFP = ["Integra", "Prima", "Profuturo", "Horizonte", "Habitat"]

# Valores esperados (control de calidad: el script se detiene si no coinciden)
N_ESPERADO = 2303
EXCLUSIONES_ESPERADAS = 7
CAMBIOS_X1_ESPERADOS = 30
MAX_UNIDADES_MES = 13
NO_NULOS_LAG2 = 2288           # X2 rezagado 2 meses disponible (robustez)
NO_NULOS_LAG3 = 2273           # X2 rezagado 3 meses disponible (robustez)
SIN_MES_PREVIO_ESPERADAS = 3   # primer mes de Habitat (F1, F2, F3): sin valor cuota previo

# --- Rutas relativas -----------------------------------------------------------
try:
    RAIZ = Path(__file__).resolve().parent.parent
except NameError:                       # Spyder / ejecución interactiva
    RAIZ = Path.cwd().parent if Path.cwd().name == "codigo" else Path.cwd()
DIR_CRUDOS = RAIZ / "datos_crudos"
DIR_PROC = RAIZ / "datos_procesados"
ARCHIVO_LOG = RAIZ / "log_ejecucion.txt"

CRUDOS = {
    "Y":  DIR_CRUDOS / f"datos_crudos_web_Y_valor_cuota_{CODIGO}.csv",
    "X1": DIR_CRUDOS / f"datos_crudos_web_X1_limite_operativo_{CODIGO}.csv",
    "X2": DIR_CRUDOS / f"datos_crudos_web_X2_cartera_exterior_{CODIGO}.csv",
    "X3": DIR_CRUDOS / f"datos_crudos_api_X3_tipo_cambio_{CODIGO}.csv",
    "C1": DIR_CRUDOS / f"datos_crudos_api_C1_acwi_{CODIGO}.csv",
    "C2": DIR_CRUDOS / f"datos_crudos_api_C2_igbvl_{CODIGO}.csv",
}
SALIDA_CSV = DIR_PROC / f"datos_procesados_{CODIGO}.csv"
SALIDA_XLSX = DIR_PROC / f"datos_procesados_{CODIGO}.xlsx"   # misma base en Excel; el CSV es la oficial
SALIDA_DICC = DIR_PROC / "diccionario_variables.csv"
SALIDA_DICC_XLSX = DIR_PROC / "diccionario_variables.xlsx"
SALIDA_DICC_MD = DIR_PROC / "diccionario_variables.md"
SALIDA_EXCL = DIR_PROC / "registro_exclusiones.csv"

MESES_ES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7,
            "ago": 8, "sep": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12}


# --- Utilidades ------------------------------------------------------------------
def log(mensaje: str) -> None:
    """Escribe en pantalla y en log_ejecucion.txt con fecha y hora."""
    linea = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} | 03_limpieza | {mensaje}"
    print(linea)
    with open(ARCHIVO_LOG, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


def leer_crudo(clave: str) -> pd.DataFrame:
    """Lee un CSV crudo como texto (sin alterar el archivo original)."""
    ruta = CRUDOS[clave]
    df = pd.read_csv(ruta, dtype=str, encoding="utf-8-sig")
    log(f"Leído {ruta.name}: {len(df)} filas")
    return df


def periodo_bcrp_mensual(texto: str) -> pd.Period:
    """'Dic.2009' -> Period('2009-12')."""
    mes, anio = texto.split(".")
    return pd.Period(year=int(anio), month=MESES_ES[mes[:3].lower()], freq="M")


def fecha_bcrp_diaria(texto: str) -> pd.Timestamp:
    """'01.Set.15' -> Timestamp('2015-09-01')."""
    dia, mes, anio = texto.split(".")
    return pd.Timestamp(year=2000 + int(anio), month=MESES_ES[mes[:3].lower()], day=int(dia))


def limpiar_afp(nombres: pd.Series) -> pd.Series:
    """Quita notas al pie de la SBS: 'Horizonte (6)' -> 'Horizonte', 'Habitat 2/' -> 'Habitat'."""
    return (nombres.astype(str).str.strip()
                   .str.replace(r"\s*\(\d+\)$", "", regex=True)
                   .str.replace(r"\s*\d+/$", "", regex=True)
                   .str.strip())


def es_total(nombres: pd.Series) -> pd.Series:
    """Filas agregadas del sistema ('TOTAL', 'Total SPP'): solo sirven para validar."""
    return nombres.astype(str).str.strip().str.upper().str.startswith("TOTAL")


def variacion_log_cierre(serie: pd.Series) -> pd.Series:
    """Variación % logarítmica entre cierres de meses consecutivos."""
    serie = serie.sort_index()
    previo = serie.shift(1)
    consecutivo = (serie.index.to_series() - 1) == serie.index.to_series().shift(1)
    return pd.Series(np.where(consecutivo, 100 * np.log(serie / previo), np.nan),
                     index=serie.index)


# --- PASO 3: Y (valor cuota diario -> rentabilidad mensual) -------------------------
def construir_y(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df["fecha"] = pd.to_datetime(df["fecha"])
    df["valor_cuota"] = pd.to_numeric(df["valor_cuota"], errors="coerce")
    df["fondo"] = pd.to_numeric(df["fondo"], errors="coerce").astype("Int64")
    df["afp"] = limpiar_afp(df["afp"])
    df = df[df["fondo"].isin(FONDOS) & ~es_total(df["afp"])]
    df["periodo"] = df["fecha"].dt.to_period("M")

    # Último día con dato en el sistema (cualquier AFP) en cada mes
    ultimo_dia_sistema = df.groupby("periodo")["fecha"].max().rename("ultimo_dia_sistema")

    # Cierre de mes de cada AFP-fondo: último valor cuota mayor que 0
    validos = df[df["valor_cuota"] > 0].sort_values("fecha")
    cierre = (validos.groupby(["afp", "fondo", "periodo"])
              .agg(fecha_cierre=("fecha", "last"), vc_cierre=("valor_cuota", "last"))
              .reset_index()
              .merge(ultimo_dia_sistema, left_on="periodo", right_index=True))

    # Mes incompleto: el último VC válido de la AFP es anterior al último día del sistema
    cierre["mes_incompleto"] = cierre["fecha_cierre"] < cierre["ultimo_dia_sistema"]

    # Rentabilidad mensual (solo entre meses consecutivos)
    partes = []
    for (afp, fondo), g in cierre.groupby(["afp", "fondo"]):
        g = g.set_index("periodo").sort_index()
        g["Y_rentab"] = variacion_log_cierre(g["vc_cierre"])
        partes.append(g.reset_index())
    y = pd.concat(partes, ignore_index=True)
    log(f"Y: {len(y)} cierres mensuales AFP-fondo; meses incompletos detectados: "
        f"{y['mes_incompleto'].sum()}")
    return y[["afp", "fondo", "periodo", "vc_cierre", "fecha_cierre", "mes_incompleto", "Y_rentab"]]


# --- PASO 4: X2 (cartera -> % en el exterior, recalculado con montos) ----------------
def construir_x2(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df["concepto"] = df["concepto"].str.strip()
    df = df[df["concepto"].isin(["II. INVERSIONES EN EL EXTERIOR", "TOTAL"])]
    df = df[~es_total(df["afp"])]
    df["afp"] = limpiar_afp(df["afp"])
    df["fondo"] = pd.to_numeric(df["fondo"], errors="coerce").astype("Int64")
    df = df[df["fondo"].isin(FONDOS)]
    df["monto"] = pd.to_numeric(df["monto"], errors="coerce")
    df["periodo"] = pd.PeriodIndex(df["periodo"], freq="M")

    w = (df.pivot_table(index=["afp", "fondo", "periodo"], columns="concepto",
                        values="monto", aggfunc="first")
           .rename(columns={"II. INVERSIONES EN EL EXTERIOR": "exterior", "TOTAL": "total"})
           .reset_index())
    # Si el fondo no tenía cartera (total = 0), el % NO es 0: queda indefinido (vacío)
    w["X2_pct_ext"] = np.where(w["total"] > 0, 100 * w["exterior"] / w["total"], np.nan)
    w["sin_cartera"] = ~(w["total"] > 0)

    # Rezagos de 1, 2 y 3 meses calendario, construidos con TODOS los meses disponibles
    # (incluido dic-2009 y meses que luego se excluyen), ANTES de seleccionar la muestra.
    # Se unen por periodo, no por posición, para no saltar meses.
    for k in (1, 2, 3):
        rez = w[["afp", "fondo", "periodo", "X2_pct_ext", "sin_cartera"]].copy()
        rez["periodo"] = rez["periodo"] + k
        rez = rez.rename(columns={"X2_pct_ext": f"X2_pct_ext_lag{k}", "sin_cartera": f"sin_cartera_lag{k}"})
        w = w.merge(rez, on=["afp", "fondo", "periodo"], how="left")
    log(f"X2: {len(w)} filas AFP-fondo-mes; meses sin cartera (total = 0): {w['sin_cartera'].sum()}")
    return w[["afp", "fondo", "periodo", "X2_pct_ext", "X2_pct_ext_lag1", "X2_pct_ext_lag2",
              "X2_pct_ext_lag3", "sin_cartera", "sin_cartera_lag1"]]


# --- PASO 5: X1 (fechas de vigencia -> límite vigente al cierre de mes) -------------
def construir_x1(raw: pd.DataFrame, meses: pd.PeriodIndex) -> pd.DataFrame:
    circ = raw.copy()
    circ["fecha_vigencia"] = pd.to_datetime(circ["fecha_vigencia"])
    circ["porcentaje"] = pd.to_numeric(circ["porcentaje"])
    circ = circ.sort_values("fecha_vigencia")
    cal = pd.DataFrame({"periodo": meses,
                        "fecha_cierre": meses.to_timestamp(how="end").normalize()})
    x1 = pd.merge_asof(cal, circ[["fecha_vigencia", "porcentaje", "circular"]],
                       left_on="fecha_cierre", right_on="fecha_vigencia", direction="backward")
    x1 = x1.rename(columns={"porcentaje": "X1_limite"})
    log(f"X1: {len(x1)} meses construidos desde {len(circ)} registros de vigencia")
    return x1[["periodo", "X1_limite"]]


# --- PASOS 6-8: X3, C1, C2 (series comunes) -----------------------------------------
def construir_x3(raw: pd.DataFrame) -> pd.Series:
    s = pd.Series(pd.to_numeric(raw["valor"], errors="coerce").values,
                  index=pd.PeriodIndex([periodo_bcrp_mensual(p) for p in raw["periodo"]], freq="M"))
    return variacion_log_cierre(s).rename("X3_var_tc")


def construir_c1(raw: pd.DataFrame) -> pd.Series:
    df = pd.DataFrame({"fecha": pd.to_datetime(raw["Date"]),
                       "valor": pd.to_numeric(raw["Close"], errors="coerce")}).dropna()
    df["periodo"] = df["fecha"].dt.to_period("M")
    cierre = df.sort_values("fecha").groupby("periodo")["valor"].last()
    return variacion_log_cierre(cierre).rename("C1_rent_acwi")


def construir_c2(raw: pd.DataFrame) -> pd.Series:
    df = raw[raw["valor"].str.strip() != "n.d."].copy()          # se saltan los feriados
    df["fecha"] = df["periodo"].map(fecha_bcrp_diaria)
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    df["periodo_m"] = df["fecha"].dt.to_period("M")
    cierre = df.sort_values("fecha").groupby("periodo_m")["valor"].last()
    return variacion_log_cierre(cierre).rename("C2_rent_igbvl")


# --- Diccionario de variables -------------------------------------------------------
def diccionario() -> pd.DataFrame:
    filas = [
        ("periodo", "Llave", "Mes de referencia (cierre)", "AAAA-MM", "—", "Mensual", "—", "—"),
        ("afp", "Llave", "Administradora privada de fondos de pensiones", "—", "—", "Mensual", "SBS", "Web"),
        ("fondo", "Llave", "Tipo de fondo (1, 2, 3)", "—", "—", "Mensual", "SBS", "Web"),
        ("Y_rentab", "Dependiente", "Rentabilidad logarítmica mensual nominal del valor cuota en soles",
         "100*ln(VC_t/VC_t-1), VC del último día con dato del mes", "%", "Mensual (desde diaria)",
         "SBS FP-1359 (2015-2025) y FP-1231 (2009-2014)", "Web"),
        ("X1_limite", "Explicativa principal", "Límite operativo de inversión en el exterior vigente al cierre del mes",
         "Último registro con fecha de vigencia <= fin de mes", "%", "Mensual (desde fechas de vigencia)",
         "Circulares BCRP 025-2009 a 027-2018 (copias del Internet Archive)", "Web"),
        ("X2_pct_ext", "Descriptiva (no entra al modelo)", "% de la cartera invertido en el exterior (mismo mes)",
         "100*Inversiones en el exterior/Total cartera; vacío si total = 0", "%", "Mensual",
         "SBS FP-1356 (2015-2025) y FP-1231 (2009-2014)", "Web"),
        ("X2_pct_ext_lag1", "Explicativa", "% de la cartera invertido en el exterior, rezagado un mes",
         "X2_pct_ext del mes t-1", "%", "Mensual", "SBS FP-1356 y FP-1231", "Web"),
        ("X2_pct_ext_lag2", "Robustez (no entra al modelo principal)", "% en el exterior rezagado dos meses",
         "X2_pct_ext del mes t-2 (construido antes de las exclusiones); vacío si no existe", "%", "Mensual",
         "SBS FP-1356 y FP-1231", "Web"),
        ("X2_pct_ext_lag3", "Robustez (no entra al modelo principal)", "% en el exterior rezagado tres meses",
         "X2_pct_ext del mes t-3 (construido antes de las exclusiones); vacío si no existe", "%", "Mensual",
         "SBS FP-1356 y FP-1231", "Web"),
        ("X3_var_tc", "Explicativa", "Variación mensual del tipo de cambio S/ por US$",
         "100*ln(TC_t/TC_t-1), TC fin de periodo", "%", "Mensual", "BCRP PN01216PM", "API"),
        ("C1_rent_acwi", "Control", "Rendimiento mensual de la bolsa mundial (ACWI, en US$)",
         "100*ln(P_t/P_t-1), cierre ajustado del último día hábil", "%", "Mensual (desde diaria)",
         "Yahoo Finance ACWI", "API"),
        ("C2_rent_igbvl", "Control", "Rendimiento mensual del Índice General BVL",
         "100*ln(I_t/I_t-1), último dato válido del mes", "%", "Mensual (desde diaria)",
         "BCRP PD38026MD", "API"),
    ]
    return pd.DataFrame(filas, columns=["variable", "rol", "definicion", "formula", "unidad",
                                        "frecuencia", "fuente", "via"])


# --- Copia en Excel (mismos valores que el CSV, redondeados a DECIMALES_BASE) ------------
def guardar_excel(panel: pd.DataFrame) -> None:
    """datos_procesados_<código>.xlsx: una sola hoja, formato normal, encabezado en negrita."""
    wb = Workbook()
    ws = wb.active
    ws.title = "datos_procesados"
    ws.append(list(panel.columns))
    for fila in panel.itertuples(index=False):
        ws.append([None if (isinstance(v, float) and np.isnan(v)) else v for v in fila])
    for j, columna in enumerate(panel.columns, start=1):
        ws.cell(row=1, column=j).font = Font(bold=True)
        ws.column_dimensions[get_column_letter(j)].width = max(12, len(columna) + 2)
    ws.freeze_panes = "A2"
    try:
        wb.save(SALIDA_XLSX)
        log(f"Guardado {SALIDA_XLSX.name}: {len(panel)} filas x {panel.shape[1]} columnas")
    except PermissionError:
        log(f"AVISO: no se pudo guardar {SALIDA_XLSX.name} (¿está abierto en Excel?). "
            "Ciérrelo y vuelva a ejecutar; el CSV sí se guardó.")


# --- Proceso principal ----------------------------------------------------------------
def main() -> None:
    DIR_PROC.mkdir(parents=True, exist_ok=True)
    log("Inicio de la limpieza")

    meses = pd.period_range(PERIODO_INICIO, PERIODO_FIN, freq="M")

    y = construir_y(leer_crudo("Y"))
    x2 = construir_x2(leer_crudo("X2"))
    x1 = construir_x1(leer_crudo("X1"), meses)
    comunes = pd.concat([construir_x3(leer_crudo("X3")),
                         construir_c1(leer_crudo("C1")),
                         construir_c2(leer_crudo("C2"))], axis=1)
    comunes.index.name = "periodo"
    comunes = comunes.reset_index()

    # PASO 9: unir (Y y X2 por AFP-fondo-mes; X1, X3, C1, C2 por mes)
    panel = (y.merge(x2, on=["afp", "fondo", "periodo"], how="left")
               .merge(x1, on="periodo", how="left")
               .merge(comunes, on="periodo", how="left"))

    # PASO 10: muestra 2010-01 a 2025-12 (dic-2009 solo fue mes base)
    panel = panel[(panel["periodo"] >= meses[0]) & (panel["periodo"] <= meses[-1])].copy()
    # Paso 10a: sin mes previo con valor cuota -> la rentabilidad no se puede calcular
    sin_previo = panel[panel["Y_rentab"].isna()].assign(
        paso="Paso 10a (cálculo de Y)",
        motivo="Primer mes de operación: sin valor cuota del mes anterior (rentabilidad no calculable)")
    panel = panel[panel["Y_rentab"].notna()]

    # Reglas de exclusión documentadas
    motivo = pd.Series("", index=panel.index)
    motivo[panel["mes_incompleto"]] = "Mes incompleto: último valor cuota válido antes del cierre del sistema"
    motivo[(motivo == "") & panel["sin_cartera"].fillna(False)] = \
        "Fondo sin cartera en el mes (total = 0): rentabilidad no definida"
    motivo[(motivo == "") & (panel["sin_cartera_lag1"].fillna(False) | panel["X2_pct_ext_lag1"].isna())] = \
        "Fondo sin cartera en el mes anterior (total = 0): X2 rezagado no definido"
    excluidas = panel[motivo != ""].assign(paso="Paso 10b (reglas de exclusión)", motivo=motivo[motivo != ""])
    panel = panel[motivo == ""]

    columnas = ["periodo", "afp", "fondo", "Y_rentab", "X1_limite", "X2_pct_ext",
                "X2_pct_ext_lag1", "X2_pct_ext_lag2", "X2_pct_ext_lag3",
                "X3_var_tc", "C1_rent_acwi", "C2_rent_igbvl"]
    assert set(panel["afp"]) <= set(ORDEN_AFP), f"AFP no prevista: {set(panel['afp']) - set(ORDEN_AFP)}"
    panel["afp"] = pd.Categorical(panel["afp"], categories=ORDEN_AFP, ordered=True)
    panel = panel[columnas].sort_values(["afp", "fondo", "periodo"]).reset_index(drop=True)
    panel["afp"] = panel["afp"].astype(str)
    panel["periodo"] = panel["periodo"].astype(str)
    panel["fondo"] = panel["fondo"].astype(int)

    # PASO 11: validaciones (el script se detiene si alguna falla)
    modelo = ["Y_rentab", "X1_limite", "X2_pct_ext_lag1", "X3_var_tc", "C1_rent_acwi", "C2_rent_igbvl"]
    assert len(panel) == N_ESPERADO, f"N = {len(panel)}, se esperaba {N_ESPERADO}"
    assert len(excluidas) == EXCLUSIONES_ESPERADAS, f"Excluidas = {len(excluidas)}, se esperaba {EXCLUSIONES_ESPERADAS}"
    assert not panel.duplicated(["periodo", "afp", "fondo"]).any(), "Hay duplicados"
    assert panel[modelo].notna().all().all(), "Hay vacíos en variables del modelo"
    assert panel["X1_limite"].between(24, 50).all(), "X1 fuera de rango"
    assert panel["X2_pct_ext_lag1"].between(0, 100).all(), "X2 fuera de rango"
    serie_x1 = panel.drop_duplicates("periodo").set_index("periodo")["X1_limite"].sort_index()
    cambios_x1 = int((serie_x1.diff().fillna(0) != 0).sum())
    assert cambios_x1 == CAMBIOS_X1_ESPERADOS, f"Cambios de X1 = {cambios_x1}"
    max_unid = int(panel.groupby("periodo").size().max())
    assert max_unid == MAX_UNIDADES_MES, f"Máximo de unidades por mes = {max_unid}"
    assert len(sin_previo) == SIN_MES_PREVIO_ESPERADAS, f"Sin mes previo = {len(sin_previo)}, se esperaba {SIN_MES_PREVIO_ESPERADAS}"
    n_l2, n_l3 = int(panel["X2_pct_ext_lag2"].notna().sum()), int(panel["X2_pct_ext_lag3"].notna().sum())
    assert n_l2 == NO_NULOS_LAG2, f"X2 lag2 disponible = {n_l2}, se esperaba {NO_NULOS_LAG2}"
    assert n_l3 == NO_NULOS_LAG3, f"X2 lag3 disponible = {n_l3}, se esperaba {NO_NULOS_LAG3}"
    log(f"Validaciones OK: N={len(panel)}, sin mes previo={len(sin_previo)}, excluidas={len(excluidas)}, "
        f"cambios X1={cambios_x1}, máx. unidades/mes={max_unid}, X2 lag2={n_l2}, lag3={n_l3}")

    # PASO 12: guardar salidas (CSV y Excel de la base en la misma corrida)
    # Las variables numéricas se redondean a DECIMALES_BASE decimales: cada sistema calcula los
    # logaritmos con diferencias en el último dígito (del orden de 1e-15), que cambiarían el
    # SHA-256 sin cambiar ningún resultado. Con el redondeo y los saltos de línea LF, el
    # SHA-256 coincide en Windows, Linux y GitHub. Los crudos no se tocan: solo se leen.
    flotantes = panel.select_dtypes("float").columns
    antes = panel[flotantes].copy()
    panel[flotantes] = panel[flotantes].round(DECIMALES_BASE)
    assert ((panel[flotantes] - antes).abs().max().max() <= 0.6 * 10 ** -DECIMALES_BASE), "Redondeo inesperado"
    assert panel[flotantes].isna().equals(antes.isna()), "El redondeo cambió valores vacíos"
    panel.to_csv(SALIDA_CSV, index=False, encoding="utf-8", lineterminator="\n")
    guardar_excel(panel)
    registro = pd.concat([sin_previo, excluidas], ignore_index=True)
    (registro.assign(periodo=registro["periodo"].astype(str))
             [["periodo", "afp", "fondo", "paso", "motivo"]]
             .to_csv(SALIDA_EXCL, index=False, encoding="utf-8"))
    dicc = diccionario()
    dicc.to_csv(SALIDA_DICC, index=False, encoding="utf-8")
    dicc.to_excel(SALIDA_DICC_XLSX, index=False)
    md = ["| " + " | ".join(dicc.columns) + " |", "|" + "---|" * dicc.shape[1]]
    md += ["| " + " | ".join(str(v).replace("|", "/") for v in fila) + " |" for fila in dicc.values]
    SALIDA_DICC_MD.write_text("# Diccionario de variables\n\n" + "\n".join(md) + "\n", encoding="utf-8")
    sha = hashlib.sha256(SALIDA_CSV.read_bytes()).hexdigest()
    log(f"Guardado {SALIDA_CSV.name}: {len(panel)} filas x {panel.shape[1]} columnas")
    log(f"SHA-256 {SALIDA_CSV.name}: {sha}")
    log("Fin de la limpieza")


if __name__ == "__main__":
    main()
