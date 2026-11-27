# Autor: Isai Jhunior Laymito Tacza
# Código de matrícula: 2024200505K
# Tema N.º 75: Cartera de las AFP y el límite de inversión en el exterior
# Fecha de extracción: 2026-11-05
"""
PARTE 1 — Extracción por API (solo datos crudos).

Variables que descarga este script:
    X3 : tipo de cambio fin de periodo, interbancario promedio (BCRPData, PN01216PM, mensual)
    C1 : precio de cierre ajustado del ETF ACWI (Yahoo Finance vía yfinance, diaria)
    C2 : Índice General Bursátil de la BVL (BCRPData, PD38026MD, diaria)

Este script NO limpia ni transforma los datos: guarda lo que entrega cada fuente.
La limpieza se hace en 03_limpieza_datos.py.

Ejecución (desde la raíz del proyecto):
    python codigo/01_extraccion_api.py
"""

# =============================================================================
# 1. LIBRERÍAS
# =============================================================================
import json
import os
import sys
import time
import urllib.robotparser
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import requests
import yfinance as yf
from dotenv import load_dotenv

# =============================================================================
# 2. PARÁMETROS CONGELADOS DE LA CONSULTA (no usar fechas dinámicas tipo "hoy")
# =============================================================================
FECHA_INICIO = "2009-12-01"   # dic-2009 = mes base del estudio
FECHA_CORTE = "2025-12-31"    # último día incluido en la extracción
MATRICULA = "2024200505K"

# Series del BCRP: una consulta por serie (si se piden juntas, la API las
# reordena y no se puede saber cuál columna es cuál).
SERIES_BCRP = {
    "X3": {
        "codigo": "PN01216PM",
        "frecuencia": "mensual",
        "etiqueta": "tipo_cambio",
        "descripcion": "Tipo de cambio fin de periodo, interbancario promedio (S/ por US$)",
    },
    "C2": {
        "codigo": "PD38026MD",
        "frecuencia": "diaria",
        "etiqueta": "igbvl",
        "descripcion": "Índice General Bursátil de la Bolsa de Valores de Lima (índice)",
    },
}
URL_API_BCRP = "https://estadisticas.bcrp.gob.pe/estadisticas/series/api/{codigo}/json/{inicio}/{fin}"

# Yahoo Finance
TICKER_C1 = "ACWI"

# Reglas de cortesía con los servidores (numeral 2.4.8 de la consigna)
PAUSA_SEGUNDOS = 1.5     # pausa mínima entre dos solicitudes
TIMEOUT_SEGUNDOS = 60    # tiempo máximo de espera por respuesta
MAX_REINTENTOS = 3       # reintentos SOLO ante error de red o HTTP 5xx

# =============================================================================
# 3. RUTAS RELATIVAS DEL PROYECTO (nunca C:\Users\...)
# =============================================================================
try:
    # Caso normal: el script está en <raíz>/codigo/
    RAIZ = Path(__file__).resolve().parent.parent
except NameError:
    # Caso Spyder / consola interactiva: __file__ no existe
    RAIZ = Path.cwd()
    if RAIZ.name == "codigo":
        RAIZ = RAIZ.parent

DIR_CRUDOS = RAIZ / "datos_crudos"
DIR_BCRP = DIR_CRUDOS / "bcrp_api"
DIR_YAHOO = DIR_CRUDOS / "yahoo"
ARCHIVO_LOG = RAIZ / "log_ejecucion.txt"
ARCHIVO_INCIDENCIAS = RAIZ / "incidencias_fuente.md"

for carpeta in (DIR_CRUDOS, DIR_BCRP, DIR_YAHOO):
    carpeta.mkdir(parents=True, exist_ok=True)

# =============================================================================
# 4. USER-AGENT IDENTIFICABLE (con contacto opcional desde .env)
# =============================================================================
load_dotenv(RAIZ / ".env")
_contacto = os.getenv("USER_AGENT_CONTACTO", "").strip()
USER_AGENT = (
    f"UNCP-FinanzasI-{MATRICULA}/1.0 (uso academico; {_contacto})"
    if _contacto
    else f"UNCP-FinanzasI-{MATRICULA}/1.0 (uso academico)"
)
SESION = requests.Session()
SESION.headers.update({"User-Agent": USER_AGENT})

NOMBRE_SCRIPT = "01_extraccion_api"


# =============================================================================
# 5. FUNCIONES DE APOYO: log, incidencias, pausas, robots.txt y descargas
# =============================================================================
def registrar(mensaje: str) -> None:
    """Escribe una línea con fecha y hora en consola y en log_ejecucion.txt (modo append)."""
    linea = f"{datetime.now():%Y-%m-%d %H:%M:%S} | {NOMBRE_SCRIPT} | {mensaje}"
    print(linea, flush=True)
    with open(ARCHIVO_LOG, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


def registrar_incidencia(fuente: str, url: str, http, detalle: str, accion: str) -> None:
    """Agrega una entrada a incidencias_fuente.md (bloqueos o respuestas inesperadas)."""
    nuevo = not ARCHIVO_INCIDENCIAS.exists()
    with open(ARCHIVO_INCIDENCIAS, "a", encoding="utf-8") as f:
        if nuevo:
            f.write("# Registro de incidencias de fuente\n\n"
                    "Bloqueos técnicos o respuestas inesperadas detectadas por los scripts "
                    "de extracción (numeral 2.4.3 de la consigna).\n\n")
        f.write(f"## {datetime.now():%Y-%m-%d %H:%M:%S} — {fuente}\n\n"
                f"- Script: {NOMBRE_SCRIPT}\n"
                f"- URL: {url}\n"
                f"- Código HTTP: {http}\n"
                f"- Detalle: {detalle}\n"
                f"- Acción tomada: {accion}\n\n")
    registrar(f"INCIDENCIA registrada en incidencias_fuente.md: {fuente} | {url}")


_ultima_solicitud = 0.0


def esperar_turno() -> None:
    """Garantiza al menos PAUSA_SEGUNDOS entre dos solicitudes a cualquier servidor."""
    global _ultima_solicitud
    transcurrido = time.monotonic() - _ultima_solicitud
    if transcurrido < PAUSA_SEGUNDOS:
        time.sleep(PAUSA_SEGUNDOS - transcurrido)
    _ultima_solicitud = time.monotonic()


def solicitar(url: str):
    """
    GET con timeout. Reintenta hasta MAX_REINTENTOS veces solo si hay error de red
    o un HTTP 5xx. Un 404 (u otro 4xx) se devuelve de inmediato, sin reintentar.
    Devuelve el objeto Response o None si la red falló en todos los intentos.
    """
    respuesta = None
    for intento in range(1, MAX_REINTENTOS + 2):     # 1 intento + 3 reintentos
        esperar_turno()
        try:
            respuesta = SESION.get(url, timeout=TIMEOUT_SEGUNDOS)
        except (requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError) as error:
            registrar(f"GET {url} | error de red (intento {intento}): {type(error).__name__}")
            respuesta = None
            continue
        if respuesta.status_code >= 500:
            registrar(f"GET {url} | HTTP {respuesta.status_code} (intento {intento}), se reintenta")
            continue
        return respuesta
    return respuesta


_robots_cache = {}


def robots_permite(url: str) -> bool:
    """
    Revisa el robots.txt del dominio con urllib.robotparser.
    Si responde 404 o no es text/plain, se interpreta como "sin restricciones".
    """
    partes = urlparse(url)
    dominio = f"{partes.scheme}://{partes.netloc}"
    if dominio not in _robots_cache:
        url_robots = dominio + "/robots.txt"
        r = solicitar(url_robots)
        lector = urllib.robotparser.RobotFileParser()
        tipo = (r.headers.get("Content-Type", "") if r is not None else "")
        if r is not None and r.status_code == 200 and "text/plain" in tipo.lower():
            lector.parse(r.text.splitlines())
            registrar(f"robots.txt {url_robots} | HTTP 200 | reglas leídas")
        else:
            lector.parse([])          # sin reglas = todo permitido
            estado = r.status_code if r is not None else "sin respuesta"
            registrar(f"robots.txt {url_robots} | HTTP {estado} ({tipo or 's/tipo'}) | sin restricciones")
        _robots_cache[dominio] = lector
    return _robots_cache[dominio].can_fetch(USER_AGENT, url)


def guardar_csv_xlsx(df: pd.DataFrame, nombre_base: str, hoja: str, leeme: dict) -> None:
    """
    Guarda el mismo DataFrame como .csv y .xlsx en datos_crudos/.
    El Excel lleva la hoja de datos y una hoja LEEME (campo | detalle).
    Si el archivo está abierto en Excel (PermissionError) se registra y no se detiene.
    """
    ruta_csv = DIR_CRUDOS / f"{nombre_base}.csv"
    ruta_xlsx = DIR_CRUDOS / f"{nombre_base}.xlsx"
    try:
        df.to_csv(ruta_csv, index=False, encoding="utf-8-sig")
        registrar(f"guardado {ruta_csv.relative_to(RAIZ)} | {len(df)} filas")
    except PermissionError:
        registrar(f"NO se pudo guardar {ruta_csv.name}: está abierto en otro programa (PermissionError)")
    try:
        hoja_leeme = pd.DataFrame({"campo": list(leeme.keys()),
                                   "detalle": [str(v) for v in leeme.values()]})
        with pd.ExcelWriter(ruta_xlsx, engine="openpyxl") as escritor:
            df.to_excel(escritor, sheet_name=hoja, index=False)
            hoja_leeme.to_excel(escritor, sheet_name="LEEME", index=False)
        registrar(f"guardado {ruta_xlsx.relative_to(RAIZ)} | {len(df)} filas")
    except PermissionError:
        registrar(f"NO se pudo guardar {ruta_xlsx.name}: está abierto en Excel (PermissionError)")


# =============================================================================
# 6. BCRPData: descarga de X3 y C2
# =============================================================================
def periodo_consulta(frecuencia: str):
    """Arma el tramo inicio/fin que exige la API según la frecuencia de la serie."""
    if frecuencia == "mensual":
        return FECHA_INICIO[:7], FECHA_CORTE[:7]          # 2009-12 / 2025-12
    return FECHA_INICIO, FECHA_CORTE                      # 2009-12-01 / 2025-12-31


def decodificar(contenido: bytes) -> str:
    """La codificación del BCRP varía según la serie: se prueba utf-8 y luego latin-1."""
    try:
        return contenido.decode("utf-8")
    except UnicodeDecodeError:
        return contenido.decode("latin-1")


def extraer_serie_bcrp(variable: str, info: dict):
    """Descarga una serie del BCRP, guarda el JSON original y devuelve el crudo tabular."""
    inicio, fin = periodo_consulta(info["frecuencia"])
    url = URL_API_BCRP.format(codigo=info["codigo"], inicio=inicio, fin=fin)

    if not robots_permite(url):
        registrar_incidencia("BCRPData", url, "-", "robots.txt prohíbe la ruta",
                             "No se solicitó la serie")
        return None

    r = solicitar(url)
    if r is None:
        registrar(f"GET {url} | sin respuesta tras {MAX_REINTENTOS} reintentos")
        return None

    # 6.1 Guardar los bytes tal como llegan (evidencia primaria, no se editan)
    ruta_json = DIR_BCRP / f"{info['codigo']}_{inicio}_{fin}.json"
    ruta_json.write_bytes(r.content)

    # 6.2 Interpretar el JSON (si llega HTML u otra cosa, es una incidencia)
    try:
        datos = json.loads(decodificar(r.content))
        periodos = datos["periods"]
        nombre_serie = datos["config"]["series"][0]["name"]
    except (ValueError, KeyError, IndexError):
        registrar(f"GET {url} | HTTP {r.status_code} | respuesta no es el JSON esperado")
        registrar_incidencia("BCRPData", url, r.status_code,
                             "La respuesta no tiene la estructura JSON esperada",
                             "Se guardó la respuesta original en datos_crudos/bcrp_api/")
        return None

    # 6.3 Pasar a tabla: una fila por periodo; los "n.d." se dejan tal cual
    filas = [{
        "variable_modelo": variable,
        "codigo_serie": info["codigo"],
        "nombre_serie": nombre_serie,
        "periodo": p["name"],
        "valor": p["values"][0] if p.get("values") else None,
    } for p in periodos]
    crudo = pd.DataFrame(filas, columns=["variable_modelo", "codigo_serie",
                                         "nombre_serie", "periodo", "valor"])
    n_nd = int((crudo["valor"] == "n.d.").sum())
    registrar(f"GET {url} | HTTP {r.status_code} | {len(crudo)} filas ({n_nd} 'n.d.') | "
              f"{len(r.content)} bytes")

    # 6.4 Guardar el crudo de la variable (.csv + .xlsx)
    nombre_base = f"datos_crudos_api_{variable}_{info['etiqueta']}_{MATRICULA}"
    leeme = {
        "variable_modelo": variable,
        "descripcion": info["descripcion"],
        "fuente": f"BCRPData — serie {info['codigo']} ({nombre_serie})",
        "endpoint": url,
        "frecuencia": info["frecuencia"],
        "periodo": f"{inicio} a {fin}",
        "filas": len(crudo),
        "valores_nd": n_nd,
        "archivo_original": str(ruta_json.relative_to(RAIZ)),
    }
    guardar_csv_xlsx(crudo, nombre_base, variable, leeme)
    return crudo


# =============================================================================
# 7. YAHOO FINANCE: descarga de C1 (ETF ACWI)
# =============================================================================
def extraer_acwi():
    """Descarga ACWI diario con yfinance, guarda el CSV original y el crudo de C1."""
    # end es EXCLUSIVO en yfinance: se suma un día para incluir FECHA_CORTE
    fin_exclusivo = (datetime.strptime(FECHA_CORTE, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    descripcion = (f'yf.download("{TICKER_C1}", start="{FECHA_INICIO}", end="{fin_exclusivo}", '
                   f'interval="1d", auto_adjust=True)')

    datos = pd.DataFrame()
    for intento in range(1, MAX_REINTENTOS + 2):
        esperar_turno()
        try:
            datos = yf.download(TICKER_C1, start=FECHA_INICIO, end=fin_exclusivo,
                                interval="1d", auto_adjust=True, progress=False,
                                multi_level_index=False)
        except Exception as error:            # yfinance envuelve errores de red propios
            registrar(f"{descripcion} | error (intento {intento}): {type(error).__name__}: {error}")
            datos = pd.DataFrame()
        if not datos.empty:
            break
        registrar(f"{descripcion} | sin filas (intento {intento})")

    if datos.empty:
        registrar_incidencia("Yahoo Finance", descripcion, "-",
                             "yfinance no devolvió filas tras los reintentos",
                             "No se generó el crudo de C1")
        return None

    # 7.1 CSV original tal como lo entrega yfinance (índice = fecha)
    ruta_original = DIR_YAHOO / f"{TICKER_C1}_yfinance_{FECHA_INICIO}_{FECHA_CORTE}.csv"
    datos.to_csv(ruta_original)
    registrar(f"{descripcion} | HTTP 200 | {len(datos)} filas | {ruta_original.relative_to(RAIZ)}")

    # 7.2 Crudo de la variable: se pasa la fecha a columna y se agrega variable_modelo
    crudo = datos.reset_index()
    crudo.insert(0, "variable_modelo", "C1")

    leeme = {
        "variable_modelo": "C1",
        "descripcion": "Precio de cierre ajustado del ETF iShares MSCI ACWI (USD); columna Close",
        "fuente": f"Yahoo Finance vía yfinance {yf.__version__} — ticker {TICKER_C1}",
        "consulta": descripcion,
        "frecuencia": "diaria (días de negociación en EE. UU.)",
        "periodo": f"{FECHA_INICIO} a {FECHA_CORTE}",
        "filas": len(crudo),
        "nota": "auto_adjust=True: precios ajustados por dividendos y splits",
        "archivo_original": str(ruta_original.relative_to(RAIZ)),
    }
    guardar_csv_xlsx(crudo, f"datos_crudos_api_C1_acwi_{MATRICULA}", "C1", leeme)
    return crudo


# =============================================================================
# 8. PROGRAMA PRINCIPAL
# =============================================================================
def main() -> None:
    registrar("=" * 70)
    registrar(f"INICIO | FECHA_INICIO={FECHA_INICIO} | FECHA_CORTE={FECHA_CORTE} | "
              f"Python {sys.version.split()[0]} | User-Agent: {USER_AGENT}")

    resumen = {}
    for variable, info in SERIES_BCRP.items():
        crudo = extraer_serie_bcrp(variable, info)
        resumen[variable] = 0 if crudo is None else len(crudo)

    crudo_c1 = extraer_acwi()
    resumen["C1"] = 0 if crudo_c1 is None else len(crudo_c1)

    registrar("RESUMEN | " + " | ".join(f"{k} = {v} filas" for k, v in resumen.items()))
    registrar("FIN")


if __name__ == "__main__":
    main()
