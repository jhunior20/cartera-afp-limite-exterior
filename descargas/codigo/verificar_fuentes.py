# Autor: Isai Jhunior Laymito Tacza
# Código de matrícula: 2024200505K
# Tema N.º 75: Cartera de las AFP y el límite de inversión en el exterior
# Fecha de extracción: 2026-11-19

# =============================================================================
# verificar_fuentes.py  (script auxiliar de verificación, no forma parte de 01-04)
#
# A. Integridad de las circulares de X1 obtenidas de Internet Archive:
#    compara la huella SHA-1 (base 32) de cada PDF guardado en datos_crudos/ con
#    la huella ("digest") que el índice CDX registra para TODAS las capturas de
#    la misma URL oficial del BCRP. Si coinciden, el PDF usado es idéntico byte a
#    byte al que el archivo capturó en esas fechas. También recalcula el SHA-256
#    y lo compara con el registrado por 02_scraping_web.py.
#
# B. Contraste de X2 con una fuente independiente:
#    % de la cartera del sistema invertido en el exterior, calculado con los
#    montos crudos de la SBS (suma de las AFP, fondos 0 a 3), frente a la serie
#    del BCRP PN01198MM (BCRPData API).
#
# Solo LEE datos_crudos/; escribe en docs/verificacion/ y añade al log.
# =============================================================================

import base64
import datetime as dt
import hashlib
import json
import os
import time
import urllib.robotparser
from pathlib import Path
from urllib.parse import urlencode, urlparse

import pandas as pd
import requests
from dotenv import load_dotenv

# --- Parámetros congelados -----------------------------------------------------
MATRICULA = "2024200505K"
PERIODO_INICIO = "2009-12"
PERIODO_FIN = "2025-12"
SERIE_BCRP = "PN01198MM"
TOLERANCIA_PP = 0.01            # diferencia admitida (puntos porcentuales) para "coincide"
PAUSA_SEGUNDOS = 1.5
TIMEOUT_SEGUNDOS = 60
MAX_REINTENTOS = 3

# --- Rutas relativas -------------------------------------------------------------
try:
    RAIZ = Path(__file__).resolve().parents[2]
except NameError:                       # Spyder / consola interactiva
    RAIZ = Path.cwd()
    if RAIZ.name == "verificacion":
        RAIZ = RAIZ.parent.parent
    elif RAIZ.name == "docs":
        RAIZ = RAIZ.parent
DIR_CRUDOS = RAIZ / "datos_crudos"
DIR_CIRCULARES = DIR_CRUDOS / "bcrp_circulares"
DIR_SALIDA = RAIZ / "docs" / "verificacion"
ARCHIVO_LOG = RAIZ / "log_ejecucion.txt"

CRUDO_CIRCULARES = DIR_CRUDOS / f"datos_crudos_bcrp_circulares_{MATRICULA}.csv"
CRUDO_X2 = DIR_CRUDOS / f"datos_crudos_web_X2_cartera_exterior_{MATRICULA}.csv"
SALIDA_HASH = DIR_SALIDA / "verificacion_hash_circulares_wayback.csv"
SALIDA_X2 = DIR_SALIDA / f"verificacion_X2_sistema_vs_BCRP_{SERIE_BCRP}.csv"
SALIDA_JSON = DIR_SALIDA / f"bcrp_api_{SERIE_BCRP}_{PERIODO_INICIO}_{PERIODO_FIN}.json"

URL_CDX = "https://web.archive.org/cdx/search/cdx"
URL_API = ("https://estadisticas.bcrp.gob.pe/estadisticas/series/api/"
           f"{SERIE_BCRP}/json/{PERIODO_INICIO}/{PERIODO_FIN}")

load_dotenv(RAIZ / ".env")
_contacto = os.getenv("USER_AGENT_CONTACTO", "").strip()
USER_AGENT = (f"UNCP-FinanzasI-{MATRICULA}/1.0 (uso academico; {_contacto})"
              if _contacto else f"UNCP-FinanzasI-{MATRICULA}/1.0 (uso academico)")
SESION = requests.Session()
SESION.headers.update({"User-Agent": USER_AGENT})

MESES_BCRP = {"Ene": 1, "Feb": 2, "Mar": 3, "Abr": 4, "May": 5, "Jun": 6, "Jul": 7,
              "Ago": 8, "Sep": 9, "Set": 9, "Oct": 10, "Nov": 11, "Dic": 12}


# --- Utilidades ------------------------------------------------------------------
def log(mensaje: str) -> None:
    linea = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} | verificacion | {mensaje}"
    print(linea)
    with open(ARCHIVO_LOG, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


_ultima_solicitud = 0.0


def esperar_turno() -> None:
    global _ultima_solicitud
    transcurrido = time.monotonic() - _ultima_solicitud
    if transcurrido < PAUSA_SEGUNDOS:
        time.sleep(PAUSA_SEGUNDOS - transcurrido)
    _ultima_solicitud = time.monotonic()


def solicitar(url: str):
    """GET con timeout; reintenta solo ante error de red o HTTP 5xx."""
    respuesta = None
    for intento in range(1, MAX_REINTENTOS + 2):
        esperar_turno()
        try:
            respuesta = SESION.get(url, timeout=TIMEOUT_SEGUNDOS)
        except (requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError) as error:
            log(f"GET {url} | error de red (intento {intento}): {type(error).__name__}")
            respuesta = None
            continue
        if respuesta.status_code >= 500:
            log(f"GET {url} | HTTP {respuesta.status_code} (intento {intento}), se reintenta")
            continue
        return respuesta
    return respuesta


_robots_cache = {}


def robots_permite(url: str) -> bool:
    partes = urlparse(url)
    dominio = f"{partes.scheme}://{partes.netloc}"
    if dominio not in _robots_cache:
        url_robots = dominio + "/robots.txt"
        r = solicitar(url_robots)
        lector = urllib.robotparser.RobotFileParser()
        tipo = r.headers.get("Content-Type", "") if r is not None else ""
        if r is not None and r.status_code == 200 and "text/plain" in tipo.lower():
            lector.parse(r.text.splitlines())
            log(f"robots.txt {url_robots} | HTTP 200 | reglas leídas")
        else:
            lector.parse([])
            estado = r.status_code if r is not None else "sin respuesta"
            log(f"robots.txt {url_robots} | HTTP {estado} ({tipo or 's/tipo'}) | sin restricciones")
        _robots_cache[dominio] = lector
    return _robots_cache[dominio].can_fetch(USER_AGENT, url)


def huellas(ruta: Path) -> tuple:
    """(SHA-256 hex, SHA-1 en base 32): el CDX de Internet Archive usa la segunda."""
    datos = ruta.read_bytes()
    return (hashlib.sha256(datos).hexdigest(),
            base64.b32encode(hashlib.sha1(datos).digest()).decode("ascii"))


# --- A. Circulares: PDF local frente a todas las capturas de Internet Archive -----
def verificar_circulares() -> pd.DataFrame:
    circ = (pd.read_csv(CRUDO_CIRCULARES, dtype=str, encoding="utf-8-sig")
              .drop_duplicates("circular"))
    filas = []
    for _, c in circ.iterrows():
        sha256_local, sha1_local = huellas(DIR_CIRCULARES / c["archivo_pdf"])
        url = URL_CDX + "?" + urlencode({"url": c["url_oficial_bcrp"], "output": "json",
                                         "fl": "timestamp,statuscode,mimetype,digest"})
        if not robots_permite(url):
            log(f"{c['circular']}: robots.txt no permite consultar el CDX, se omite")
            continue
        r = solicitar(url)
        if r is None or r.status_code != 200:
            log(f"{c['circular']}: CDX sin respuesta válida "
                f"(HTTP {r.status_code if r is not None else 'sin respuesta'})")
            continue
        tabla = r.json()
        cap = pd.DataFrame(tabla[1:], columns=tabla[0]) if len(tabla) > 1 else \
            pd.DataFrame(columns=["timestamp", "statuscode", "mimetype", "digest"])
        # Capturas del PDF: respuestas 200 en PDF y "revisitas" (el archivo vio el mismo contenido)
        pdf = cap[(cap["mimetype"] == "application/pdf") | (cap["mimetype"] == "warc/revisit")]
        iguales = pdf[pdf["digest"] == sha1_local]
        usada = cap.loc[cap["timestamp"] == c["fecha_copia_archive"], "digest"]
        coincide_usada = bool((usada == sha1_local).any())
        sha_ok = sha256_local == c["sha256_pdf"]

        if not sha_ok or not coincide_usada:
            resultado = "REVISAR"
        elif len(iguales) == len(pdf):
            resultado = "OK: todas las capturas del PDF son idénticas al archivo usado"
        else:
            resultado = (f"OK: la copia usada es idéntica; {len(pdf) - len(iguales)} "
                         "captura(s) con otro contenido")
        filas.append({
            "circular": c["circular"],
            "archivo_pdf": c["archivo_pdf"],
            "url_oficial_bcrp": c["url_oficial_bcrp"],
            "sha256_local": sha256_local,
            "sha256_registrado_02": c["sha256_pdf"],
            "sha256_coincide": sha_ok,
            "sha1_base32_local": sha1_local,
            "copia_usada": c["fecha_copia_archive"],
            "copia_usada_coincide_cdx": coincide_usada,
            "capturas_totales": len(cap),
            "capturas_pdf": len(pdf),
            "capturas_pdf_identicas": len(iguales),
            "huellas_distintas_pdf": pdf["digest"].nunique(),
            "primera_captura_identica": iguales["timestamp"].min() if len(iguales) else "",
            "ultima_captura_identica": iguales["timestamp"].max() if len(iguales) else "",
            "resultado": resultado,
        })
        log(f"{c['circular']}: {len(iguales)}/{len(pdf)} capturas idénticas "
            f"({filas[-1]['primera_captura_identica']} a {filas[-1]['ultima_captura_identica']}) | {resultado}")
    df = pd.DataFrame(filas)
    df.to_csv(SALIDA_HASH, index=False, encoding="utf-8-sig")
    log(f"Guardado {SALIDA_HASH.name}: {len(df)} circulares, "
        f"{(df['resultado'].str.startswith('OK')).sum()} OK")
    return df


# --- B. X2: % exterior del sistema (SBS) frente a BCRP PN01198MM ------------------
def serie_bcrp() -> pd.Series:
    if not robots_permite(URL_API):
        raise SystemExit("robots.txt no permite consultar la API del BCRP")
    r = solicitar(URL_API)
    if r is None or r.status_code != 200:
        raise SystemExit(f"API BCRP sin respuesta válida: {URL_API}")
    SALIDA_JSON.write_bytes(r.content)            # respuesta original, sin modificar
    try:
        texto = r.content.decode("utf-8")
    except UnicodeDecodeError:
        texto = r.content.decode("latin-1")
    datos = json.loads(texto)
    log(f"GET {URL_API} | HTTP 200 | {len(datos['periods'])} meses | "
        f"{datos['config']['series'][0]['name']}")
    valores = {}
    for p in datos["periods"]:
        mes, anio = p["name"].split(".")
        valor = p["values"][0]
        valores[f"{anio}-{MESES_BCRP[mes]:02d}"] = float(valor) if valor != "n.d." else float("nan")
    return pd.Series(valores, name="pct_ext_bcrp")


def verificar_x2() -> pd.DataFrame:
    raw = pd.read_csv(CRUDO_X2, dtype=str, encoding="utf-8-sig")
    raw["concepto"] = raw["concepto"].str.strip()
    raw = raw[raw["concepto"].isin(["II. INVERSIONES EN EL EXTERIOR", "TOTAL"])]
    raw = raw[~raw["afp"].str.strip().str.upper().str.startswith("TOTAL")]   # solo AFP individuales
    raw["monto"] = pd.to_numeric(raw["monto"], errors="coerce")
    sistema = (raw.pivot_table(index="periodo", columns="concepto", values="monto", aggfunc="sum")
                  .rename(columns={"II. INVERSIONES EN EL EXTERIOR": "monto_exterior_sbs",
                                   "TOTAL": "monto_total_sbs"}))
    sistema["pct_ext_sbs"] = 100 * sistema["monto_exterior_sbs"] / sistema["monto_total_sbs"]

    df = sistema.join(serie_bcrp(), how="outer")
    df["diferencia_pp"] = df["pct_ext_sbs"] - df["pct_ext_bcrp"]
    df["resultado"] = df["diferencia_pp"].abs().le(TOLERANCIA_PP).map(
        {True: "coincide", False: "difiere"})
    df.loc[df["diferencia_pp"].isna(), "resultado"] = "falta dato"
    df = df.reset_index().rename(columns={"index": "periodo"})
    df.to_csv(SALIDA_X2, index=False, encoding="utf-8-sig")

    n = len(df)
    ok = (df["resultado"] == "coincide").sum()
    log(f"Guardado {SALIDA_X2.name}: {n} meses; coinciden (|dif| <= {TOLERANCIA_PP} pp): {ok}; "
        f"difieren: {(df['resultado'] == 'difiere').sum()}; "
        f"máx. |dif| = {df['diferencia_pp'].abs().max():.4f} pp")
    return df


def main() -> None:
    DIR_SALIDA.mkdir(parents=True, exist_ok=True)
    log(f"Inicio | User-Agent: {USER_AGENT}")
    verificar_circulares()
    verificar_x2()
    log("Fin")


if __name__ == "__main__":
    main()
