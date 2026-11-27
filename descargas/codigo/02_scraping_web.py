# Autor: Isai Jhunior Laymito Tacza
# Código de matrícula: 2024200505K
# Tema N.º 75: Cartera de las AFP y el límite de inversión en el exterior
# Fecha de extracción: 2026-11-19
"""
PARTE 2 — Descarga programática de portales institucionales (solo datos crudos).
Cuenta como vía "scraping" según el numeral 2.4.3 de la consigna: el script pide
cada archivo a su URL oficial, lo guarda intacto en /datos_crudos y lo lee con código.

Variables que obtiene este script:
    Y  : valor cuota diario por AFP y tipo de fondo  (SBS: FP-1359 2015-2025 y FP-1231 2009-2014)
    X2 : cartera administrada por instrumento         (SBS: FP-1356 2015-2025 y FP-1231 2009-2014)
    X1 : límite operativo de inversión en el exterior (circulares del BCRP en PDF, vía
         copias en Internet Archive: sustitución autorizada por el docente)

Al final arma el consolidado datos_crudos_2024200505K con las 6 variables
(lee además los CSV que dejó 01_extraccion_api.py).

Este script NO limpia ni transforma los datos. La limpieza es tarea de 03_limpieza_datos.py.

Ejecución (desde la raíz del proyecto, DESPUÉS de 01_extraccion_api.py):
    python codigo/02_scraping_web.py
"""

# =============================================================================
# 1. LIBRERÍAS
# =============================================================================
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.robotparser
import warnings
import zipfile
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlencode, urlparse

import numpy as np
import pandas as pd
import pdfplumber
import requests
from dotenv import load_dotenv
from lxml import html as lxml_html

# pandas 3 avisa que el motor xlrd quedará obsoleto; se sigue usando porque es el
# lector del formato .xls binario (Excel 97-2003) que publica la SBS.
warnings.filterwarnings("ignore", message="The xlrd engine is deprecated")

# =============================================================================
# 2. PARÁMETROS CONGELADOS DE LA CONSULTA
# =============================================================================
FECHA_INICIO = "2009-12-01"   # dic-2009 = mes base del estudio
FECHA_CORTE = "2025-12-31"    # último día incluido en la extracción
MATRICULA = "2024200505K"

# Si el archivo original ya está en /datos_crudos, no se vuelve a pedir al portal
REUSAR_DESCARGAS = True

# La SBS cambió la forma de publicar: hasta dic-2014 el boletín mensual completo
# viene en un ZIP (cuadro FP-1231); desde ene-2015 cada cuadro es un XLS suelto.
FIN_ETAPA_ZIP = "2014-12"
INICIO_ETAPA_XLS = "2015-01"

# Nombres de mes que usa la SBS en sus carpetas (ojo: "Setiembre", no "Septiembre")
MESES_SBS = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
             "Agosto", "Setiembre", "Octubre", "Noviembre", "Diciembre"]
# Abreviatura del mes en el nombre del archivo: SON 2 LETRAS (con "01" la SBS da 404)
ABREV_SBS = ["en", "fe", "ma", "ab", "my", "jn", "jl", "ag", "se", "oc", "no", "di"]

URL_SBS_XLS = "https://intranet2.sbs.gob.pe/estadistica/financiera/{anio}/{mes}/{cuadro}-{mm}{anio}.XLS"
URL_SBS_ZIP = "https://intranet2.sbs.gob.pe/estadistica/spp/{anio}/{mes}/FP-1231-{mm}{anio}.ZIP"

# Circulares del BCRP que modificaron el límite operativo de inversión en el exterior
URL_CIRCULAR = ("https://www.bcrp.gob.pe/docs/Transparencia/Normas-Legales/Circulares/"
                "{anio}/circular-{nnn}-{anio}-bcrp.pdf")
CIRCULARES = ["025-2009", "004-2010", "015-2010", "019-2010", "030-2010", "003-2013",
              "008-2013", "015-2013", "045-2013", "032-2014", "015-2017", "023-2017",
              "003-2018", "012-2018", "017-2018", "027-2018"]

# Texto que identifica la fila de encabezado de las hojas de la SBS
PATRON_AFP = re.compile(r"Habitat|Integra|Prima|Profuturo|Horizonte")
CONCEPTO_EXTERIOR = "II. INVERSIONES EN EL EXTERIOR"

# Reglas de cortesía con los servidores (numeral 2.4.8 de la consigna)
PAUSA_SEGUNDOS = 1.5
TIMEOUT_SEGUNDOS = 60
MAX_REINTENTOS = 3

# =============================================================================
# 3. RUTAS RELATIVAS DEL PROYECTO
# =============================================================================
try:
    RAIZ = Path(__file__).resolve().parent.parent
except NameError:                       # Spyder / consola interactiva
    RAIZ = Path.cwd()
    if RAIZ.name == "codigo":
        RAIZ = RAIZ.parent

DIR_CRUDOS = RAIZ / "datos_crudos"
DIR_SBS = DIR_CRUDOS / "sbs"
DIR_FP1359 = DIR_SBS / "fp1359"
DIR_FP1356 = DIR_SBS / "fp1356"
DIR_FP1231 = DIR_SBS / "fp1231"
DIR_FP1231_EXTRAIDO = DIR_FP1231 / "extraido"
DIR_CIRCULARES = DIR_CRUDOS / "bcrp_circulares"
ARCHIVO_LOG = RAIZ / "log_ejecucion.txt"
ARCHIVO_INCIDENCIAS = RAIZ / "incidencias_fuente.md"

for carpeta in (DIR_CRUDOS, DIR_FP1359, DIR_FP1356, DIR_FP1231_EXTRAIDO, DIR_CIRCULARES):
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

NOMBRE_SCRIPT = "02_scraping_web"


# =============================================================================
# 5. FUNCIONES DE APOYO: log, incidencias, pausas, robots.txt y descargas
# =============================================================================
def rel(ruta: Path) -> str:
    """Ruta relativa a la raíz del proyecto, para el log."""
    return ruta.relative_to(RAIZ).as_posix()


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


def texto_visible(contenido: bytes, limite: int = 600) -> str:
    """Texto que vería una persona en una página HTML (sin bloques <style> ni <script>)."""
    try:
        documento = lxml_html.fromstring(contenido)
        for nodo in documento.xpath("//script|//style"):
            nodo.drop_tree()
        texto = documento.text_content()
    except Exception:
        texto = contenido.decode("utf-8", errors="replace")
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto[:limite]


def es_html(contenido: bytes) -> bool:
    """True si los bytes empiezan como una página HTML (y no como el archivo esperado)."""
    return contenido.lstrip(b"\xef\xbb\xbf \t\r\n")[:1] == b"<"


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
    GET con timeout. Reintenta hasta MAX_REINTENTOS veces solo ante error de red
    o HTTP 5xx; un 404 (u otro 4xx) se devuelve de inmediato, sin reintentar.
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


def crear_lector_robots(dominio: str) -> urllib.robotparser.RobotFileParser:
    """
    Descarga el robots.txt de un dominio (ej. https://www.bcrp.gob.pe) y lo deja listo
    para consultar con urllib.robotparser. Si responde 404, o lo que llega no es
    text/plain, se interpreta como "sin restricciones".
    """
    url_robots = dominio + "/robots.txt"
    r = solicitar(url_robots)
    lector = urllib.robotparser.RobotFileParser()
    tipo = (r.headers.get("Content-Type", "") if r is not None else "")
    if r is not None and r.status_code == 200 and "text/plain" in tipo.lower():
        lector.parse(r.text.splitlines())
        registrar(f"robots.txt {url_robots} | HTTP 200 | reglas leídas")
    else:
        lector.parse([])
        estado = r.status_code if r is not None else "sin respuesta"
        registrar(f"robots.txt {url_robots} | HTTP {estado} ({tipo or 's/tipo'}) | sin restricciones")
    return lector


def robots_permite(url: str) -> bool:
    """¿El robots.txt del dominio permite pedir esta URL? (se lee una sola vez por dominio)."""
    partes = urlparse(url)
    dominio = f"{partes.scheme}://{partes.netloc}"
    if dominio not in _robots_cache:
        _robots_cache[dominio] = crear_lector_robots(dominio)
    return _robots_cache[dominio].can_fetch(USER_AGENT, url)


def guardar_csv_xlsx(df_csv: pd.DataFrame, nombre_base: str, hojas: dict, leeme: dict) -> None:
    """
    Guarda el crudo como .csv y .xlsx (mismo nombre) en datos_crudos/.
    hojas = {nombre_hoja: DataFrame}; se agrega siempre una hoja LEEME.
    Si el archivo está abierto en Excel (PermissionError) se registra y no se detiene.
    """
    ruta_csv = DIR_CRUDOS / f"{nombre_base}.csv"
    ruta_xlsx = DIR_CRUDOS / f"{nombre_base}.xlsx"
    try:
        df_csv.to_csv(ruta_csv, index=False, encoding="utf-8-sig")
        registrar(f"guardado {rel(ruta_csv)} | {len(df_csv)} filas")
    except PermissionError:
        registrar(f"NO se pudo guardar {ruta_csv.name}: está abierto en otro programa (PermissionError)")
    try:
        hoja_leeme = pd.DataFrame({"campo": list(leeme.keys()),
                                   "detalle": [str(v) for v in leeme.values()]})
        with pd.ExcelWriter(ruta_xlsx, engine="openpyxl") as escritor:
            for nombre_hoja, df in hojas.items():
                df.to_excel(escritor, sheet_name=nombre_hoja, index=False)
            hoja_leeme.to_excel(escritor, sheet_name="LEEME", index=False)
        registrar(f"guardado {rel(ruta_xlsx)} | hojas: {', '.join(hojas)}")
    except PermissionError:
        registrar(f"NO se pudo guardar {ruta_xlsx.name}: está abierto en Excel (PermissionError)")


def descargar_archivo(url: str, destino: Path, fuente: str):
    """
    Descarga un archivo y lo guarda INTACTO en `destino`. Devuelve sus bytes o None.
    - Si REUSAR_DESCARGAS y el archivo ya existe, no se pide de nuevo al portal.
    - Si el portal responde una página HTML en vez del archivo, se registra la
      incidencia y NO se guarda (no se intenta evadir ninguna protección).
    """
    if REUSAR_DESCARGAS and destino.exists() and destino.stat().st_size > 0:
        registrar(f"REUSO {rel(destino)} | ya existe, no se solicita al portal | "
                  f"{destino.stat().st_size} bytes")
        return destino.read_bytes()

    if not robots_permite(url):
        registrar_incidencia(fuente, url, "-", "robots.txt prohíbe la ruta", "No se solicitó el archivo")
        return None

    r = solicitar(url)
    if r is None:
        registrar(f"GET {url} | sin respuesta tras {MAX_REINTENTOS} reintentos")
        return None
    if r.status_code != 200:
        registrar(f"GET {url} | HTTP {r.status_code} | no descargado")
        return None
    if es_html(r.content):
        registrar(f"GET {url} | HTTP {r.status_code} | llegó HTML en vez del archivo")
        registrar_incidencia(fuente, url, r.status_code,
                             f"Página HTML en lugar del archivo. Texto visible: «{texto_visible(r.content)}»",
                             "No se guardó el archivo. Avisar al docente (numeral 2.4.3).")
        return None

    destino.write_bytes(r.content)
    registrar(f"GET {url} | HTTP {r.status_code} | {len(r.content)} bytes | {rel(destino)}")
    return r.content


# =============================================================================
# 6. LECTURA DE LOS LIBROS DE LA SBS
# =============================================================================
def detectar_formato(contenido: bytes) -> str:
    """Formato real del libro según sus primeros bytes (la extensión .XLS a veces miente)."""
    if contenido[:4] == b"\xd0\xcf\x11\xe0":
        return "xlrd"          # Excel 97-2003 (.xls binario)
    if contenido[:2] == b"PK":
        return "openpyxl"      # Excel 2007+ (.xlsx, que es un ZIP por dentro)
    if es_html(contenido):
        return "html"
    return "desconocido"


def abrir_libro(contenido: bytes, origen: str):
    """Abre el libro con el motor que corresponde a su formato real."""
    formato = detectar_formato(contenido)
    if formato not in ("xlrd", "openpyxl"):
        registrar(f"LECTURA {origen} | formato {formato}: no es un libro de Excel, se omite")
        return None, formato
    try:
        # Se pasa como BytesIO para que openpyxl no rechace la extensión .XLS
        return pd.ExcelFile(io.BytesIO(contenido), engine=formato), formato
    except Exception as error:
        registrar(f"LECTURA {origen} | no se pudo abrir ({type(error).__name__}: {error})")
        return None, formato


def buscar_hoja(libro: pd.ExcelFile, nombre: str):
    """Busca la hoja POR NOMBRE ignorando espacios sobrantes (el orden cambia según el año)."""
    for hoja in libro.sheet_names:
        if hoja.strip() == nombre:
            return hoja
    return None


def vacio(valor) -> bool:
    """True para celdas vacías: None, NaN, NaT o texto en blanco."""
    if valor is None:
        return True
    if isinstance(valor, str):
        return valor.strip() == ""
    try:
        return bool(pd.isna(valor))
    except (TypeError, ValueError):
        return False


def es_cifra(valor) -> bool:
    """True si la celda contiene un número (no texto, no vacío, no booleano)."""
    if isinstance(valor, (bool, np.bool_)):
        return False
    return isinstance(valor, (int, float, np.integer, np.floating)) and not pd.isna(valor)


def es_texto(valor) -> bool:
    return isinstance(valor, str) and valor.strip() != ""


def fila_encabezado(df: pd.DataFrame):
    """Primera fila (entre las 15 primeras) que contiene el nombre de alguna AFP."""
    for r in range(min(15, len(df))):
        for valor in df.iloc[r]:
            if isinstance(valor, str) and PATRON_AFP.search(valor):
                return r
    return None


def a_fecha(valor):
    """Convierte la columna 0 a fecha: datetime de Excel o número de serie (30000-60000)."""
    if vacio(valor):
        return None
    if isinstance(valor, (datetime, date)):
        return pd.Timestamp(valor).normalize()
    if es_cifra(valor) and 30000 <= float(valor) <= 60000:
        return pd.Timestamp("1899-12-30") + pd.Timedelta(days=int(round(float(valor))))
    return None


def leer_valor_cuota(libro: pd.ExcelFile, origen: str) -> list:
    """
    Hojas VC-Diario-Fondo0..3: una fila por día y una columna por AFP.
    Devuelve una fila por (fecha, AFP, fondo) con el valor cuota tal cual.
    """
    filas = []
    for fondo in range(4):
        hoja = buscar_hoja(libro, f"VC-Diario-Fondo{fondo}")
        if hoja is None:
            if fondo > 0:                     # el Fondo 0 recién aparece en 2016
                registrar(f"LECTURA {origen} | falta la hoja VC-Diario-Fondo{fondo}")
            continue
        df = pd.read_excel(libro, sheet_name=hoja, header=None)
        h = fila_encabezado(df)
        if h is None:
            registrar(f"LECTURA {origen} | hoja {hoja.strip()}: no se halló la fila de encabezado")
            continue
        # Columnas de AFP = celdas de texto del encabezado a partir de la columna 1
        afps = {c: df.iat[h, c] for c in range(1, df.shape[1]) if es_texto(df.iat[h, c])}
        for r in range(h + 1, len(df)):
            fecha = a_fecha(df.iat[r, 0])
            if fecha is None:                 # filas en blanco o notas al pie
                continue
            for c, afp in afps.items():
                valor = df.iat[r, c]
                if vacio(valor):
                    continue
                filas.append({"variable_modelo": "Y", "fecha": fecha, "afp": afp,
                              "fondo": fondo, "valor_cuota": valor, "archivo_origen": origen})
    return filas


def leer_cartera(libro: pd.ExcelFile, periodo: str, origen: str) -> list:
    """
    Hojas Fondo0xIntru..Fondo3xIntru: cartera por instrumento.
    Cada AFP ocupa dos columnas (Monto | %). El concepto es jerárquico según la
    columna donde está el texto y se une con " > ".
    """
    filas = []
    for fondo in range(4):
        hoja = buscar_hoja(libro, f"Fondo{fondo}xIntru")
        if hoja is None:
            if fondo > 0:
                registrar(f"LECTURA {origen} | falta la hoja Fondo{fondo}xIntru")
            continue
        df = pd.read_excel(libro, sheet_name=hoja, header=None)
        h = fila_encabezado(df)
        if h is None:
            registrar(f"LECTURA {origen} | hoja {hoja.strip()}: no se halló la fila de encabezado")
            continue
        n_col = df.shape[1]
        # Primera columna de AFP; las columnas anteriores son las de texto (conceptos)
        c0 = next(c for c in range(n_col)
                  if isinstance(df.iat[h, c], str) and PATRON_AFP.search(df.iat[h, c]))
        afps = {c: df.iat[h, c] for c in range(c0, n_col) if es_texto(df.iat[h, c])}

        ruta = {}                             # {columna: texto} = rama actual del árbol
        for r in range(h + 2, len(df)):       # h+1 es la fila "Monto | %"
            # a) Actualizar la rama: el texto en la columna c reemplaza ese nivel
            #    y borra los niveles más profundos.
            tiene_concepto = False
            for c in range(c0):
                if es_texto(df.iat[r, c]):
                    tiene_concepto = True
                    ruta = {k: t for k, t in ruta.items() if k < c}
                    ruta[c] = df.iat[r, c].strip()
            # b) Fila sin concepto propio (celdas numéricas sueltas): no se le puede
            #    asignar un instrumento, así que se omite en vez de heredar uno ajeno.
            if not tiene_concepto:
                continue
            # c) "Omitir las filas sin cifras": se descarta la fila solo si NINGUNA AFP
            #    tiene cifras; si alguna tiene, entran todas (las vacías quedan en blanco).
            pares = {c: (df.iat[r, c], df.iat[r, c + 1] if c + 1 < n_col else None) for c in afps}
            if not any(es_cifra(m) or es_cifra(p) for m, p in pares.values()):
                continue
            concepto = " > ".join(ruta[k] for k in sorted(ruta))
            for c, afp in afps.items():
                monto, pct = pares[c]
                filas.append({"variable_modelo": "X2", "periodo": periodo, "afp": afp,
                              "fondo": fondo, "concepto": concepto,
                              "monto": None if vacio(monto) else monto,
                              "porcentaje": None if vacio(pct) else pct,
                              "archivo_origen": origen})
    return filas


# =============================================================================
# 7. DESCARGA Y LECTURA DE LA SBS (2A: XLS 2015-2025 · 2B: ZIP 2009-2014)
# =============================================================================
def extraer_zip_seguro(ruta_zip: Path, carpeta: Path) -> list:
    """Descomprime el ZIP verificando que ningún miembro se salga de `carpeta`."""
    carpeta.mkdir(parents=True, exist_ok=True)
    base = carpeta.resolve()
    extraidos = []
    try:
        with zipfile.ZipFile(ruta_zip) as z:
            for miembro in z.infolist():
                if miembro.is_dir():
                    continue
                destino = (carpeta / miembro.filename).resolve()
                if not destino.is_relative_to(base):
                    registrar(f"ZIP {ruta_zip.name} | miembro omitido por ruta insegura: {miembro.filename}")
                    continue
                ya_existe = destino.exists() and destino.stat().st_size == miembro.file_size
                if not (REUSAR_DESCARGAS and ya_existe):
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(miembro) as origen, open(destino, "wb") as salida:
                        salida.write(origen.read())
                extraidos.append(destino)
    except zipfile.BadZipFile:
        registrar(f"ZIP {ruta_zip.name} | archivo ZIP dañado, no se pudo descomprimir")
    return extraidos


def meses(inicio: str, fin: str):
    """Lista de periodos mensuales (pd.Period) entre inicio y fin, inclusive."""
    return list(pd.period_range(inicio, fin, freq="M"))


def procesar_sbs():
    """Descarga los 325 archivos de la SBS y devuelve (filas_Y, filas_X2, control)."""
    filas_y, filas_x2 = [], []
    control = {"zip_ok": 0, "zip_total": 0, "xls_ok": 0, "xls_total": 0, "xlsx_disfrazados": []}

    # ---- 2B. Etapa ZIP: FP-1231 (boletín completo), dic-2009 a dic-2014 ----
    for p in meses(FECHA_INICIO[:7], FIN_ETAPA_ZIP):
        control["zip_total"] += 1
        mes, mm = MESES_SBS[p.month - 1], ABREV_SBS[p.month - 1]
        url = URL_SBS_ZIP.format(anio=p.year, mes=mes, mm=mm)
        ruta_zip = DIR_FP1231 / f"FP-1231-{mm}{p.year}.ZIP"
        if descargar_archivo(url, ruta_zip, "SBS — FP-1231 (ZIP)") is None:
            continue
        control["zip_ok"] += 1
        extraidos = extraer_zip_seguro(ruta_zip, DIR_FP1231_EXTRAIDO / ruta_zip.stem)
        libros = [x for x in extraidos if x.suffix.lower() in (".xls", ".xlsx")]
        if not libros:
            registrar(f"ZIP {ruta_zip.name} | no contiene ningún .xls")
            continue
        origen = f"{ruta_zip.name}/{libros[0].name}"
        libro, _ = abrir_libro(libros[0].read_bytes(), origen)
        if libro is None:
            continue
        y = leer_valor_cuota(libro, origen)
        x2 = leer_cartera(libro, str(p), origen)
        filas_y += y
        filas_x2 += x2
        registrar(f"LECTURA {origen} | Y: {len(y)} filas | X2: {len(x2)} filas")

    # ---- 2A. Etapa XLS: FP-1359 (valor cuota) y FP-1356 (cartera), ene-2015 a dic-2025 ----
    for p in meses(INICIO_ETAPA_XLS, FECHA_CORTE[:7]):
        mes, mm = MESES_SBS[p.month - 1], ABREV_SBS[p.month - 1]
        for cuadro, carpeta in (("FP-1359", DIR_FP1359), ("FP-1356", DIR_FP1356)):
            control["xls_total"] += 1
            url = URL_SBS_XLS.format(anio=p.year, mes=mes, cuadro=cuadro, mm=mm)
            ruta = carpeta / f"{cuadro}-{mm}{p.year}.XLS"
            contenido = descargar_archivo(url, ruta, f"SBS — {cuadro}")
            if contenido is None:
                continue
            control["xls_ok"] += 1
            libro, formato = abrir_libro(contenido, ruta.name)
            if libro is None:
                continue
            if formato == "openpyxl":
                control["xlsx_disfrazados"].append(f"{cuadro} {p}")
            if cuadro == "FP-1359":
                nuevas = leer_valor_cuota(libro, ruta.name)
                filas_y += nuevas
            else:
                nuevas = leer_cartera(libro, str(p), ruta.name)
                filas_x2 += nuevas
            registrar(f"LECTURA {ruta.name} | formato {formato} | {len(nuevas)} filas")

    return filas_y, filas_x2, control


# =============================================================================
# ===== PARTE 2C — BCRP: circulares del límite operativo (X1) =====
# El límite operativo de inversión en el exterior (literal d de los "Límites de
# inversión generales") NO existe como serie estadística: lo fija el BCRP mediante
# circulares en PDF. Cada circular deja sin efecto a la anterior, así que la serie
# X1 se construye descargando y leyendo esas circulares.
# Todos los porcentajes y fechas salen de LEER los PDF con código; la lista
# CIRCULARES solo indica qué documentos descargar.
# =============================================================================
MESES_NUM = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
             "julio": 7, "agosto": 8, "setiembre": 9, "septiembre": 9, "octubre": 10,
             "noviembre": 11, "diciembre": 12}

# Columnas del crudo de X1 (una fila por cada valor del límite que fija una circular)
COLUMNAS_X1 = ["circular", "fecha_circular", "deja_sin_efecto", "fecha_vigencia",
               "porcentaje", "tipo_vigencia", "archivo_pdf", "url", "url_oficial_bcrp",
               "fecha_copia_archive", "sha256_pdf"]

# Fuente de X1. El portal del BCRP bloquea las descargas automáticas (Incapsula), así que
# el docente autorizó la sustitución por las copias de los mismos PDF oficiales
# en Internet Archive (numeral 2.4.3; ver incidencias_fuente.md).
FUENTE_X1 = ("Internet Archive (web.archive.org): copia de los PDF oficiales de "
             "www.bcrp.gob.pe; sustitución autorizada por el docente (numeral 2.4.3)")
URL_CDX = "https://web.archive.org/cdx/search/cdx"          # índice de copias (API documentada)
URL_COPIA = "https://web.archive.org/web/{marca}id_/{original}"   # id_ = bytes originales

# Frase con la que las circulares describen el literal d
FRASE_LITERAL_D = "mayoritariamente se realice en el exterior"


def url_oficial(numero: str, anio: str) -> str:
    """URL oficial del PDF en el portal del BCRP (es la fuente que se cita; no se le pide nada)."""
    return URL_CIRCULAR.format(anio=anio, nnn=numero)


def sha256_de(contenido: bytes) -> str:
    """Huella SHA-256 del PDF: prueba de que el archivo guardado no se editó."""
    return hashlib.sha256(contenido).hexdigest()


def buscar_copia(oficial: str):
    """
    Consulta el índice CDX de Internet Archive y devuelve (marca_de_tiempo, url_original)
    de la copia MÁS ANTIGUA del PDF con HTTP 200 (la más cercana a su publicación).
    Devuelve None si no hay copia o la consulta falla.
    """
    consulta = URL_CDX + "?" + urlencode({
        "url": oficial, "output": "json", "fl": "timestamp,original",
        "filter": ["statuscode:200", "mimetype:application/pdf"], "limit": 1}, doseq=True)
    if not robots_permite(consulta):
        registrar(f"CDX {consulta} | robots.txt no lo permite")
        return None
    r = solicitar(consulta)
    if r is None or r.status_code != 200:
        registrar(f"CDX {oficial} | consulta fallida (HTTP {r.status_code if r is not None else 'sin respuesta'})")
        return None
    try:
        filas = json.loads(r.text)
    except ValueError:
        registrar(f"CDX {oficial} | la respuesta no es JSON")
        return None
    if len(filas) < 2:                      # la primera fila son los nombres de columna
        return None
    return filas[1][0], filas[1][1]


def descargar_pdf(numero: str, anio: str):
    """
    Obtiene el PDF de una circular y lo guarda INTACTO en datos_crudos/bcrp_circulares/.
    Fuente autorizada por el docente (numeral 2.4.3): copia del PDF oficial en Internet
    Archive, porque www.bcrp.gob.pe bloquea las descargas automáticas (incidencias_fuente.md).
    Devuelve un diccionario con: estado ("ok", "reuso", "sin_copia" o "error"), ruta,
    url_oficial, url (de descarga), marca (fecha de la copia) y sha256.
    """
    oficial = url_oficial(numero, anio)
    res = {"estado": "sin_copia", "ruta": None, "url_oficial": oficial,
           "url": None, "marca": None, "sha256": None}

    # a) ¿Qué copia hay? Se toma la más antigua (también para documentar la procedencia)
    copia = buscar_copia(oficial)
    if copia is None:
        registrar(f"Circular {numero}-{anio} | sin copia en Internet Archive")
        return res
    marca, original = copia
    # La URL oficial se toma de la ruta que registró Internet Archive, porque el nombre
    # real cambia según el año (2009-2010: "Circular-025-2009-BCRP.pdf"; desde 2013:
    # "circular-003-2013-bcrp.pdf"). Se normaliza a https y sin el puerto ":80".
    res["url_oficial"] = re.sub(r"^https?://([^/:]+)(?::\d+)?", r"https://\1", original)
    # "id_" pide los bytes originales tal como se archivaron (sin la barra de Wayback)
    res["marca"] = marca
    res["url"] = URL_COPIA.format(marca=marca, original=original)
    ruta = DIR_CIRCULARES / Path(original).name
    res["ruta"] = ruta

    # b) Reuso: si el PDF ya está guardado, no se vuelve a bajar
    if REUSAR_DESCARGAS and ruta.exists() and ruta.read_bytes()[:4] == b"%PDF":
        res["estado"], res["sha256"] = "reuso", sha256_de(ruta.read_bytes())
        registrar(f"REUSO {rel(ruta)} | ya existe, no se solicita de nuevo | "
                  f"copia del {marca} | sha256={res['sha256']}")
        return res

    # c) Descarga del PDF (ya incluye pausa, timeout y reintentos)
    r = solicitar(res["url"])
    if r is None or r.status_code != 200 or r.content[:4] != b"%PDF":
        estado = r.status_code if r is not None else "sin respuesta"
        registrar(f"GET {res['url']} | HTTP {estado} | no llegó un PDF")
        registrar_incidencia("Internet Archive — copia de circular BCRP", res["url"], estado,
                             "La respuesta no es un PDF", "No se guardó nada para esta circular")
        res["estado"], res["ruta"] = "error", None
        return res
    ruta.write_bytes(r.content)             # PDF original, sin tocar
    res["estado"], res["sha256"] = "ok", sha256_de(r.content)
    registrar(f"GET {res['url']} | HTTP 200 | {len(r.content)} bytes | {rel(ruta)} | "
              f"copia del {marca} | sha256={res['sha256']}")
    return res


def extraer_texto(ruta_pdf: Path) -> str:
    """Lee todas las páginas del PDF con pdfplumber y deja el texto en una sola línea."""
    with pdfplumber.open(ruta_pdf) as pdf:
        texto = " ".join((pagina.extract_text() or "") for pagina in pdf.pages)
    return " ".join(texto.split())


def parsear_circular(texto: str):
    """
    Lee el texto de una circular y devuelve (fecha_circular, deja_sin_efecto, filas).
    Cada fila es (fecha_vigencia, porcentaje, tipo_vigencia). Nada se escribe a mano:
    todo sale de expresiones regulares aplicadas al texto del PDF.
    """
    # 1) Fecha de la circular: "Lima, 26 de julio de 2018"
    m = re.search(r"Lima,\s*(\d{1,2})\s*[°º]?\s*de\s+([a-záéíóúñ]+)\s+(?:de|del)\s+(\d{4})",
                  texto, re.IGNORECASE)
    fecha_circ = None
    if m and m.group(2).lower() in MESES_NUM:
        fecha_circ = f"{m.group(3)}-{MESES_NUM[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"

    # 2) Circular que deja sin efecto (sirve para verificar la cadena de circulares)
    m = re.search(r"sin efecto la Circular\s*(?:No\.|N°|Nº)?\s*0*(\d+)\s*-\s*(\d{4})",
                  texto, re.IGNORECASE)
    anterior = f"{int(m.group(1)):03d}-{m.group(2)}" if m else None

    # 3) Ubicar el literal d. La frase del literal sale primero en el considerando y
    #    después en el ítem "d." de la tabla de límites: se ancla en el ítem "d.".
    #    Si la circular no usa ese formato, se toma la ÚLTIMA aparición de la frase.
    ancla = re.search(r"\bd\.\s*Instrumentos emitidos por Gobiernos.{0,300}?" + FRASE_LITERAL_D,
                      texto, re.IGNORECASE)
    if ancla:
        inicio = ancla.end()
    else:
        j = texto.lower().rfind(FRASE_LITERAL_D)
        if j < 0:
            return fecha_circ, anterior, []
        inicio = j + len(FRASE_LITERAL_D)

    # La sección termina donde empieza el ítem siguiente (e., f.), el "II. Sublímite"
    # o el cierre de la circular
    seccion = texto[inicio:inicio + 1500]
    fin = re.search(r"\s(?:e\.|f\.)\s|II\.\s*Subl[ií]mite|La presente Circular", seccion)
    if fin:
        seccion = seccion[:fin.start()]

    # 4) Caso cronograma: "A partir del 15 de enero 37,0% ..." (varios escalones).
    #    A veces hay un encabezado de año ("2014"); si no hay, se usa el año de la circular.
    filas = []
    anio_actual = int(fecha_circ[:4]) if fecha_circ else None
    patron = (r"\b(20\d{2})\b"                                           # encabezado de año
              r"|A partir del?\s+(\d{1,2})\s*[°º]?\s*de\s+([a-záéíóúñ]+)"  # día y mes
              r"(?:\s+(?:de|del)\s+(20\d{2}))?"                          # año opcional
              r"[^\d%]{0,60}(\d{1,2}(?:,\d+)?)\s*%")                     # porcentaje
    for t in re.finditer(patron, seccion, re.IGNORECASE):
        if t.group(1):
            anio_actual = int(t.group(1))
            continue
        dia, mes, anio_explicito, pct = t.group(2), t.group(3).lower(), t.group(4), t.group(5)
        anio = int(anio_explicito) if anio_explicito else anio_actual
        if mes in MESES_NUM and anio is not None:
            filas.append((f"{anio}-{MESES_NUM[mes]:02d}-{int(dia):02d}",
                          float(pct.replace(",", ".")), "cronograma"))

    # 5) Caso porcentaje único: "... en el exterior 22%". Rige desde la circular.
    if not filas:
        u = re.match(r"\W{0,3}(\d{1,2}(?:,\d+)?)\s*%", seccion)
        if u and fecha_circ:
            filas.append((fecha_circ, float(u.group(1).replace(",", ".")),
                          "porcentaje único: vigencia aproximada = fecha de la circular"))
    return fecha_circ, anterior, filas


def extraer_x1() -> pd.DataFrame:
    """
    Proceso completo de X1: obtiene cada circular, la lee y arma el crudo.
    Guarda datos_crudos_bcrp_circulares_<matrícula>.csv (+ .xlsx) y devuelve la tabla.
    """
    DIR_CIRCULARES.mkdir(parents=True, exist_ok=True)
    registros, estados = [], {}

    for circular in CIRCULARES:
        numero, anio = circular.split("-")
        d = descargar_pdf(numero, anio)
        estados[circular] = d["estado"]
        if d["ruta"] is None:
            continue
        fecha_circ, anterior, filas = parsear_circular(extraer_texto(d["ruta"]))
        if not filas:
            registrar(f"{circular}: no se encontró el literal d en el texto del PDF")
            estados[circular] = "sin_literal_d"
            continue
        for fecha_vig, pct, tipo in filas:
            registros.append({"circular": circular, "fecha_circular": fecha_circ,
                              "deja_sin_efecto": anterior, "fecha_vigencia": fecha_vig,
                              "porcentaje": pct, "tipo_vigencia": tipo,
                              "archivo_pdf": d["ruta"].name, "url": d["url"],
                              "url_oficial_bcrp": d["url_oficial"],
                              "fecha_copia_archive": d["marca"], "sha256_pdf": d["sha256"]})
        registrar(f"{circular}: {len(filas)} valor(es) del límite extraído(s) "
                  f"(fecha circular {fecha_circ}, deja sin efecto {anterior})")

    df = pd.DataFrame(registros, columns=COLUMNAS_X1)
    guardar_csv_xlsx(df, f"datos_crudos_bcrp_circulares_{MATRICULA}", {"X1_circulares": df}, {
        "variable_modelo": "X1",
        "descripcion": "Límite operativo de inversión en el exterior (literal d), en %",
        "fuente": FUENTE_X1,
        "url_oficial": URL_CIRCULAR,
        "circulares_buscadas": ", ".join(CIRCULARES),
        "filas": len(df),
        "estado_por_circular": "; ".join(f"{c}={e}" for c, e in estados.items()),
    })

    # Verificación de la cadena: cada circular debe dejar sin efecto a la anterior
    for previa, actual in zip(CIRCULARES, CIRCULARES[1:]):
        dato = df.loc[df["circular"] == actual, "deja_sin_efecto"]
        if dato.empty:
            continue
        if dato.iloc[0] is None or pd.isna(dato.iloc[0]):
            registrar(f"AVISO cadena: {actual} no indica qué circular deja sin efecto")
        elif dato.iloc[0] != previa:
            registrar(f"AVISO cadena: {actual} deja sin efecto {dato.iloc[0]}, se esperaba {previa}")

    registrar("X1 | estado por circular: " + ", ".join(f"{c}={e}" for c, e in estados.items()))
    return df


# =============================================================================
# 9. CONSOLIDADO DE LAS 6 VARIABLES (bloques uno al costado del otro)
# =============================================================================
def leer_crudo_api(nombre: str, columnas: list) -> pd.DataFrame:
    """Lee un CSV crudo del script 01; si no existe, avisa y devuelve un bloque vacío."""
    ruta = DIR_CRUDOS / f"datos_crudos_api_{nombre}_{MATRICULA}.csv"
    if not ruta.exists():
        registrar(f"CONSOLIDADO | falta {ruta.name}: ejecute primero 01_extraccion_api.py")
        return pd.DataFrame(columns=columnas)
    return pd.read_csv(ruta, encoding="utf-8-sig")[columnas]


def bloque(df: pd.DataFrame, origen: list, destino: list) -> pd.DataFrame:
    """Toma las columnas `origen`, las renombra a `destino` y reinicia el índice desde 0."""
    salida = df[origen].copy()
    salida.columns = destino
    return salida.reset_index(drop=True)


def construir_consolidado(y: pd.DataFrame, x1: pd.DataFrame, x2: pd.DataFrame) -> None:
    x2_ext = x2[x2["concepto"] == CONCEPTO_EXTERIOR].copy()
    x2_ext["fondo"] = x2_ext["fondo"].astype("Int64")
    x3 = leer_crudo_api("X3_tipo_cambio", ["periodo", "valor"])
    c1 = leer_crudo_api("C1_acwi", ["Date", "Close"])
    c2 = leer_crudo_api("C2_igbvl", ["periodo", "valor"])

    bloques = [
        bloque(y, ["fecha", "afp", "fondo", "valor_cuota"],
               ["Y_fecha", "Y_afp", "Y_fondo", "Y_valor_cuota"]),
        bloque(x1, ["circular", "fecha_circular", "fecha_vigencia", "porcentaje"],
               ["X1_circular", "X1_fecha_circular", "X1_fecha_vigencia", "X1_limite_pct"]),
        bloque(x2_ext, ["periodo", "afp", "fondo", "porcentaje"],
               ["X2_periodo", "X2_afp", "X2_fondo", "X2_pct_exterior"]),
        bloque(x3, ["periodo", "valor"], ["X3_periodo", "X3_tipo_cambio"]),
        bloque(c1, ["Date", "Close"], ["C1_fecha", "C1_acwi_cierre"]),
        bloque(c2, ["periodo", "valor"], ["C2_fecha", "C2_igbvl"]),
    ]
    # Sin alinear fechas: cada bloque empieza en la fila 1; los más cortos quedan vacíos abajo
    consolidado = pd.concat(bloques, axis=1)
    leeme = {
        "contenido": "Las 6 variables en columnas, una al costado de otra, SIN alinear fechas",
        "Y": "Valor cuota diario por AFP y fondo (SBS FP-1359 / FP-1231)",
        "X1": "Límite operativo de inversión en el exterior (circulares BCRP)",
        "X2": f"% de la cartera en '{CONCEPTO_EXTERIOR}' por AFP y fondo (SBS FP-1356 / FP-1231)",
        "X3": "Tipo de cambio fin de periodo, interbancario promedio (BCRP PN01216PM)",
        "C1": "Cierre ajustado del ETF ACWI (Yahoo Finance)",
        "C2": "Índice General Bursátil BVL (BCRP PD38026MD)",
        "filas_por_bloque": ", ".join(f"{b.columns[0].split('_')[0]}={len(b)}" for b in bloques),
    }
    guardar_csv_xlsx(consolidado, f"datos_crudos_{MATRICULA}", {"6_variables": consolidado}, leeme)


# =============================================================================
# 10. PROGRAMA PRINCIPAL
# =============================================================================
def main() -> None:
    registrar("=" * 70)
    registrar(f"INICIO | FECHA_INICIO={FECHA_INICIO} | FECHA_CORTE={FECHA_CORTE} | "
              f"REUSAR_DESCARGAS={REUSAR_DESCARGAS} | Python {sys.version.split()[0]} | "
              f"User-Agent: {USER_AGENT}")

    # ---- SBS: Y y X2 ----
    filas_y, filas_x2, control = procesar_sbs()
    y = pd.DataFrame(filas_y, columns=["variable_modelo", "fecha", "afp", "fondo",
                                       "valor_cuota", "archivo_origen"])
    x2 = pd.DataFrame(filas_x2, columns=["variable_modelo", "periodo", "afp", "fondo", "concepto",
                                         "monto", "porcentaje", "archivo_origen"])
    x2_ext = x2[x2["concepto"] == CONCEPTO_EXTERIOR]

    guardar_csv_xlsx(y, f"datos_crudos_web_Y_valor_cuota_{MATRICULA}", {"Y": y}, {
        "variable_modelo": "Y",
        "descripcion": "Valor cuota diario por AFP y tipo de fondo (S/ por cuota), nombres de AFP tal cual",
        "fuente": "SBS — FP-1359 (2015-2025) y FP-1231 (2009-2014)",
        "url": URL_SBS_XLS.replace("{cuadro}", "FP-1359") + " · " + URL_SBS_ZIP,
        "frecuencia": "diaria",
        "periodo": f"{FECHA_INICIO} a {FECHA_CORTE}",
        "filas": len(y),
    })
    guardar_csv_xlsx(x2, f"datos_crudos_web_X2_cartera_exterior_{MATRICULA}",
                     {"X2_solo_exterior": x2_ext, "X2_cartera_completa": x2}, {
        "variable_modelo": "X2",
        "descripcion": "Cartera administrada por instrumento: monto (miles de S/) y % por AFP y fondo",
        "fuente": "SBS — FP-1356 (2015-2025) y FP-1231 (2009-2014)",
        "url": URL_SBS_XLS.replace("{cuadro}", "FP-1356") + " · " + URL_SBS_ZIP,
        "frecuencia": "mensual",
        "periodo": f"{FECHA_INICIO[:7]} a {FECHA_CORTE[:7]}",
        "filas_cartera_completa": len(x2),
        "filas_solo_exterior": len(x2_ext),
        "hoja_X2_solo_exterior": f"concepto == '{CONCEPTO_EXTERIOR}'",
    })

    # ---- BCRP: X1 (circulares en PDF; ver PARTE 2C) ----
    x1_detalle = extraer_x1()
    x1 = x1_detalle.assign(variable_modelo="X1")[
        ["variable_modelo", "circular", "fecha_circular", "fecha_vigencia", "porcentaje",
         "tipo_vigencia", "archivo_pdf", "sha256_pdf"]]
    guardar_csv_xlsx(x1, f"datos_crudos_web_X1_limite_operativo_{MATRICULA}", {"X1": x1}, {
        "variable_modelo": "X1",
        "descripcion": "Límite operativo de inversión en el exterior (literal d), en %",
        "fuente": FUENTE_X1,
        "url_oficial": URL_CIRCULAR,
        "circulares_buscadas": ", ".join(CIRCULARES),
        "filas": len(x1),
        "nota": "Si filas = 0, revisar incidencias_fuente.md (bloqueo del portal). "
                "Detalle completo en datos_crudos_bcrp_circulares_" + MATRICULA + ".csv",
    })

    # ---- Consolidado ----
    construir_consolidado(y, x1, x2)

    # ---- Resumen de control ----
    total_ok = control["zip_ok"] + control["xls_ok"]
    total = control["zip_total"] + control["xls_total"]
    registrar(f"RESUMEN | SBS {total_ok}/{total} archivos ({control['xls_ok']} XLS + "
              f"{control['zip_ok']} ZIP) | .XLS que en realidad son xlsx: "
              f"{len(control['xlsx_disfrazados'])} ({', '.join(control['xlsx_disfrazados'])})")
    registrar(f"RESUMEN | Y = {len(y)} filas | X2 = {len(x2)} filas ({len(x2_ext)} del exterior) | "
              f"X1 = {len(x1)} filas")
    registrar("FIN")


if __name__ == "__main__":
    main()
