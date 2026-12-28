#!/usr/bin/env python3
"""Bot de Coordenada 18.

Cada ronda:
  1. Lee los medios dominicanos (RSS) y escoge con Gemini las noticias más fuertes
     que aparezcan en al menos 2 medios y que no se hayan publicado ya.
  2. Lee los artículos y busca una foto limpia (sin logos ni marcas de agua de otros
     medios, sin texto encima, sin menores ni contenido gráfico).
  3. Redacta el título y el pie con las reglas editoriales y legales de Coordenada 18.
  4. Hace hasta dos reels con las noticias más fuertes: uno para RD (Instagram y TikTok) y otro para Facebook.
     Con video real si lo hay y, si no, con las fotos de la noticia, la voz de Emilio y subtítulos
     (reels_de_la_ronda). Con las siguientes arma las imágenes en la plantilla azul.
  5. Manda a Telegram la imagen y el reel (cada uno con el texto y sus botones) y el título.
  6. Si está configurado Meta, publica solo la imagen y el reel en Facebook e Instagram y avisa
     en Telegram con los enlaces (o el motivo si algo falla). Con APROBAR=true, en vez de publicar
     solo, manda botones para aprobar.

Variables de entorno:
  GEMINI_API_KEY    (obligatoria)
  TELEGRAM_TOKEN    (obligatoria)
  TELEGRAM_CHAT_ID  (opcional; si falta, la toma del último mensaje que le mandaste al bot)
  GEMINI_MODEL      (opcional; modelo de Gemini a usar primero)
  META_PAGE_TOKEN   (opcional; token de la página de Facebook para publicar con aprobación)
  META_PAGE_ID / META_IG_ID (opcionales; por defecto, Coordenada 18 Noticias y @coordenada18)
  SOLO_PUBLICAR     (opcional; "true" = solo publica lo aprobado, sin buscar noticias)
  REELS             (opcional; "no" = no hace reels)
  REELS_MAX_DIA     (opcional; reels al día entre las dos redes, 30 por defecto; REELS_CARRIL_MAX_DIA, en cada
                     una, 15 por defecto)
  REEL_MUESTRA      (opcional; "true" = arma un reel de muestra y lo manda solo a Telegram, sin publicar nada)
  IG_IMAGENES       (opcional; en Instagram las imágenes salen como HISTORIAS; "feed" = como publicación
                     normal; "no" = no se suben a Instagram, donde solo saldrían los reels)
  REEL_VIRAL_MIN    (opcional; potencial viral mínimo, de 1 a 10, para que una noticia salga en reel; 6 por defecto)
  Carriles: cada noticia es "dominicano" (Instagram y TikTok), "global" (Facebook) o "ambos". Cada ronda hace un
  reel de cada carril. Ver c18_olfato.py (criterios y ejemplos de lo que funciona).

Las noticias de los temas que mejor le funcionan a la cuenta (seguridad, Haití, gente indignada, famosos y
curiosidades) llegan a Telegram con enlaces para buscar un video del hecho en TikTok, X, YouTube y Facebook:
si hay uno bueno, se le manda el enlace al bot editor de reels.
"""
import argparse
import base64
import datetime as dt
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import unicodedata
from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus

import feedparser
import requests
import trafilatura
from PIL import Image

import c18_clip
import c18_reel
import c18_olfato
import c18_render
import c18_video

AQUI = os.path.dirname(os.path.abspath(__file__))
ESTADO = os.path.join(AQUI, "estado")
HISTORIAL = os.path.join(ESTADO, "publicadas.json")
CHAT_FILE = os.path.join(ESTADO, "chat_id.txt")
SALIDA = os.path.join(AQUI, "salida")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
RD = dt.timezone(dt.timedelta(hours=-4))  # República Dominicana, sin horario de verano

# Medios que se leen en cada ronda. Cada uno tiene una o varias direcciones: se usa la primera
# que funcione. Si un medio falla, se sigue con los demás (el registro dice cuáles respondieron).
FUENTES = [
    ("Diario Libre", ["https://www.diariolibre.com/rss/portada.xml"]),
    ("N Digital", ["https://n.com.do/feed/"]),
    ("El Nuevo Diario", ["https://elnuevodiario.com.do/feed/"]),
    ("Hoy", ["https://hoy.com.do/feed/", "html:https://hoy.com.do/"]),
    ("El Día", ["https://eldia.com.do/feed/"]),
    ("El Nacional", ["https://elnacional.com.do/feed/"]),
    ("Listín Diario", ["html:https://listindiario.com/"]),
    ("Noticias SIN", ["https://noticiassin.com/feed/"]),
    ("Acento", ["html:https://acento.com.do/ultimas-noticias.html"]),
    ("CDN", ["https://cdn.com.do/feed/"]),
    ("El Caribe", ["https://www.elcaribe.com.do/feed/", "html:https://www.elcaribe.com.do/"]),
    ("De Último Minuto", ["https://www.deultimominuto.net/feed/"]),
    ("Al Momento", ["https://almomento.net/feed/"]),
    ("Telenoticias", ["https://telenoticias.com.do/feed/", "html:https://telenoticias.com.do/"]),
    ("El Dinero", ["https://eldinero.com.do/feed/"]),
    ("Panorama", ["https://panorama.com.do/feed/"]),
    ("Remolacha", ["https://remolacha.net/feed/"]),
    # Farándula y espectáculos dominicanos (9/12/2026: en Instagram y TikTok salía casi solo lo institucional;
    # esto es lo que de verdad se comenta en RD). Mismo nombre de medio = cuenta como el mismo medio.
    # (10/12/2026: se quitaron las secciones de Listín, El Caribe, Hoy, El Nuevo Diario, N Digital y El Día:
    # sus direcciones ya no existen o bloquean al bot)
    ("Diario Libre", ["https://www.diariolibre.com/rss/revista/farandula.xml", "https://www.diariolibre.com/rss/revista.xml"]),
    ("CDN", ["https://cdn.com.do/temas/espectaculos/feed/", "https://cdn.com.do/category/entretenimiento/feed/"]),
    # Fuentes oficiales (las notas de prensa del Gobierno). Todas cuentan como un solo medio: "Presidencia".
    ("Presidencia", ["html:https://presidencia.gob.do/noticias"]),
    ("Presidencia", ["html:https://presidencia.gob.do/taxonomy/term/72"]),   # Turismo (MITUR)
    ("Presidencia", ["html:https://presidencia.gob.do/taxonomy/term/63"]),   # Industria y Comercio (MICM)
    ("Presidencia", ["html:https://presidencia.gob.do/institucion/mujer"]),  # Ministerio de la Mujer
]
# Las direcciones que empiezan con "html:" no son RSS: el bot lee la página y saca los titulares
# de los enlaces a noticias (lo mismo que haría RSSHub, pero sin servidor aparte).
# Haití, El Salvador y Bukele: lo que de verdad hace crecer la página de Facebook. Del 16/10 al 28/12/2026 ese
# tema fue 44 de los 146 reels de la página y trajo 4,575 de los 5,487 seguidores (104 por reel, contra 9 de
# los demás temas). Los medios dominicanos lo cubren poco y sin el video, así que se leen también estos, pero
# solo los titulares de ese tema (TEMA_FB), para no llenar la lista.
TEMA_FB = re.compile(r"\bhait|puerto principe|\bcarrefour\b|\bbukele\b|\bel salvador\b|\bsalvadoren", re.I)
FUENTES_FB = [
    ("Infobae El Salvador", ["html:https://www.infobae.com/el-salvador/"]),
    ("Infobae", ["html:https://www.infobae.com/america/america-latina/"]),
    ("El Mundo SV", ["https://diario.elmundo.sv/feed", "html:https://diario.elmundo.sv/"]),
    ("elsalvador.com", ["https://www.elsalvador.com/feed/", "html:https://www.elsalvador.com/noticias/internacional/"]),
]
# Google Noticias solo sirve para confirmar que otros medios también tienen la noticia.
GOOGLE_NEWS = "https://news.google.com/rss?hl=es-419&gl=DO&ceid=DO:es-419"
# Más confirmaciones de lo que se comenta en RD (virales y farándula)
GOOGLE_NEWS_RD = [
    "https://news.google.com/rss/search?q=Hait%C3%AD+(pandillas+OR+Bukele+OR+militares)+when:1d&hl=es-419&gl=DO&ceid=DO:es-419",
    "https://news.google.com/rss/search?q=viral+dominicano+when:1d&hl=es-419&gl=DO&ceid=DO:es-419",
    "https://news.google.com/rss/search?q=far%C3%A1ndula+dominicana+when:1d&hl=es-419&gl=DO&ceid=DO:es-419",
]
# Política e institucional en Instagram y TikTok: lo institucional nunca (va solo a la historia de Instagram)
# y la política, como mucho POLITICA_RD_24H en 24 horas (9/12/2026: casi todo lo que salía era de eso).
POLITICA_RD_24H = int(os.getenv("POLITICA_RD_24H", "") or 2)

# Modelos de Gemini, en orden. Si uno está saturado, se pasa al siguiente enseguida.
MODELOS_FLASH = ["gemini-flash-latest", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
MODELOS_LITE = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-latest", "gemini-3.6-flash"]

POR_MEDIO = 25          # titulares que se leen por medio
HORAS_VENTANA = 10      # solo noticias de las últimas X horas (si el medio trae hora)
DIAS_HISTORIAL = 7
# Reparto del tiempo de la ronda (GitHub la corta a los 48 minutos): primero los reels y después las imágenes
FIN_REELS = 30 * 60        # los reels tienen que terminar antes de esto
LIMITE_SEGUNDOS = 36 * 60  # después de esto no empieza otra noticia en imagen
# Reels (Remotion): solo con las noticias más fuertes, repartidos en el día. REELS=no los apaga.
REELS = os.getenv("REELS", "").strip().lower() not in ("no", "0", "false", "apagado")
# Taller de reels: el armado del video se hace en el repositorio público del bot editor (no gasta los
# minutos de este repositorio privado). Allá solo llega lo que se va a publicar: guion, pie y fotos.
TALLER_TOKEN = os.getenv("TALLER_TOKEN", "").strip()
TALLER_REPO = os.getenv("TALLER_REPO", "").strip() or "carlR3/coordenada18-editor"
# 28/12/2026: cada ronda hace hasta DOS reels, uno para RD (Instagram y TikTok) y otro para Facebook. Antes hacía
# uno solo y se turnaban el carril, así que Instagram tenía una oportunidad cada dos horas.
REELS_MAX_DIA = int(os.getenv("REELS_MAX_DIA", "") or 30)              # entre las dos redes
REELS_CARRIL_MAX_DIA = int(os.getenv("REELS_CARRIL_MAX_DIA", "") or 15)  # en cada red
REEL_MIN_ENTRE = int(os.getenv("REEL_MIN_ENTRE", "") or 30)            # minutos entre dos reels de la misma red
REEL_MUESTRA = os.getenv("REEL_MUESTRA", "").strip().lower() == "true"
# Imágenes en Instagram: encendidas (Carlos las quiere, 30/11/2026). IG_IMAGENES=no las apaga.
IG_IMAGENES = os.getenv("IG_IMAGENES", "").strip().lower() not in ("no", "0", "false", "apagado")
# Desde el 6/12/2026 las imágenes van a Instagram como HISTORIAS (la cuenta se ve activa sin llenar el feed de
# publicaciones flojas). IG_IMAGENES=feed las vuelve a poner en el feed; IG_IMAGENES=no las apaga.
IG_IMAGENES_FEED = os.getenv("IG_IMAGENES", "").strip().lower() == "feed"
# Las imágenes dominicanas que más dan de qué hablar (esta nota o más) van al FEED de Instagram, no a historias
IG_FEED_VIRAL_MIN = int(os.getenv("IG_FEED_VIRAL_MIN", "") or 7)
# Reels por carril (6/12/2026): "global" → Facebook (monetizar), "dominicano" → Instagram (influencia en RD),
# "ambos" → las dos. Solo sale reel si la noticia da de qué hablar.
REEL_VIRAL_MIN = int(os.getenv("REEL_VIRAL_MIN", "") or 6)
# Fotos distintas que hacen falta para el reel de fotos (se pueden repetir; una por lo menos del protagonista)
REEL_FOTOS_MIN = int(os.getenv("REEL_FOTOS_MIN", "") or 3)
# Noticias en las que cada reel busca video como máximo (cada intento gasta cupo de Gemini y tiempo)
REEL_INTENTOS = int(os.getenv("REEL_INTENTOS", "") or 5)
# Temas, según lo que les funcionó y les fracasó a los reels de la cuenta
TEMAS_BUENOS = {"seguridad", "haiti", "indignacion", "famosos", "curiosidad"}


def log(*a):
    print(*a, flush=True)


# Por qué se descartó cada noticia en la ronda (se manda en el aviso de Telegram si no sale ninguna)
MOTIVOS = {}
FALLIDOS = []  # medios que no respondieron en la ronda


def contar(motivo):
    MOTIVOS[motivo] = MOTIVOS.get(motivo, 0) + 1


# ----------------------------------------------------------------------------- utilidades

def limpiar_html(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def ahora_rd():
    return dt.datetime.now(RD)


def cargar_historial():
    try:
        with open(HISTORIAL, encoding="utf-8") as f:
            datos = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        datos = []
    limite = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=DIAS_HISTORIAL)
    return [d for d in datos if dt.datetime.fromisoformat(d["fecha"]) > limite]


def guardar_historial(datos):
    # el historial es público: las personas de la cuota se guardan como códigos (c1, c2…), no con su nombre
    linea = cargar_linea()
    for h in datos:
        if h.get("figuras"):
            h["figuras"] = [codigo_figura(linea, f) or f for f in h["figuras"]]
    os.makedirs(ESTADO, exist_ok=True)
    with open(HISTORIAL, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)


# ----------------------------------------------------------------------------- Gemini

class ErrorGemini(RuntimeError):
    pass


def _extraer_json(texto):
    texto = texto.strip()
    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto)
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        m = re.search(r"[\{\[].*[\}\]]", texto, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def como_objeto(d):
    """Gemini a veces devuelve [ {...} ] en vez de {...}: se toma el primer objeto."""
    if isinstance(d, list):
        d = next((x for x in d if isinstance(x, dict)), {})
    return d if isinstance(d, dict) else {}


def _modelos(rapido):
    preferido = os.getenv("GEMINI_MODEL", "").strip()
    lista = MODELOS_LITE if rapido else MODELOS_FLASH
    return ([preferido] if preferido else []) + [m for m in lista if m != preferido]


# Modelos «en pausa»: el que se queda pegado o se quedó sin cupo no se vuelve a probar por un rato.
# (28/12/2026: en 92 rondas hubo 157 esperas de 90 segundos a un modelo que no contestó, hasta 9 en la misma
# ronda; eso se comía los 25 minutos y GitHub cortaba la ronda con el reel a medio hacer.)
_PAUSA = {}                # modelo -> hora hasta la que descansa
ULTIMO_MODELO = [""]       # el que contestó la última vez
FIN_GEMINI = [None]        # hora límite para seguir insistiendo (la pone la etapa de los reels)


def _pausa_por_error(codigo, cuerpo):
    """Segundos que descansa un modelo según el error que dio."""
    if codigo == 429:
        if "PerDay" in cuerpo:  # se acabó el cupo gratis del día: no vale la pena insistir en esta ronda
            return 3 * 3600
        m = re.search(r'"retryDelay":\s*"(\d+)', cuerpo)
        return min(600, int(m.group(1)) + 1) if m else 60
    return 45  # saturado (503 y parecidos)


def gemini(prompt, sistema=None, imagen_jpg=None, temperatura=0.4, rapido=False, media=None, evitar=()):
    """Llama a Gemini y devuelve el JSON de la respuesta.

    rapido=True usa primero los modelos Lite (para tareas simples como revisar fotos).
    Si un modelo está saturado (503/429/500) o no contesta, se pasa al siguiente sin esperar y ese descansa
    un rato; después de probarlos todos, espera un poco y hace otra vuelta.
    evitar: modelos que ya contestaron mal esta misma pregunta (se dejan para lo último).
    """
    clave = os.environ["GEMINI_API_KEY"]
    partes = [{"text": prompt}]
    if imagen_jpg:
        partes.append({"inlineData": {"mimeType": "image/jpeg",
                                      "data": base64.b64encode(imagen_jpg).decode()}})
    for tipo, datos in ([media] if isinstance(media, tuple) else (media or [])):  # videos para el reel
        partes.append({"inlineData": {"mimeType": tipo, "data": base64.b64encode(datos).decode()}})
    cuerpo = {
        "contents": [{"role": "user", "parts": partes}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": temperatura},
    }
    if sistema:
        cuerpo["systemInstruction"] = {"parts": [{"text": sistema}]}
    ultimo = "se acabó el tiempo de la ronda para Gemini"
    descartados = set()  # modelos que no existen o no se pueden usar con esta clave
    tiempo = 45 if rapido and not media else 90

    def queda():
        return FIN_GEMINI[0] - time.time() if FIN_GEMINI[0] else 10 ** 6

    # Cuando Google está saturado (503 en todos los modelos) se vuelve a probar con esperas más largas
    # (15 s, 45 s y 90 s) antes de rendirse: así una saturación de un par de minutos no tumba la ronda.
    for vuelta, espera in enumerate((0, 15, 45, 90)):
        if queda() < espera + 10:
            break
        if espera:
            log(f"  Gemini: todos los modelos ocupados; se vuelve a probar en {espera} s")
            time.sleep(espera)
        todos = [m for m in _modelos(rapido) if m not in descartados]
        libres = [m for m in todos if _PAUSA.get(m, 0) <= time.time()]
        # si todos están descansando, se prueban empezando por el que menos descanso le queda
        orden = libres or sorted(todos, key=lambda m: _PAUSA.get(m, 0))
        for modelo in sorted(orden, key=lambda m: m in evitar):
            if queda() < 10:
                break
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
            try:
                r = requests.post(url, json=cuerpo, timeout=(10, min(tiempo, max(10, queda()))),
                                  headers={"x-goog-api-key": clave, "Content-Type": "application/json"})
            except requests.RequestException as e:
                ultimo = f"{modelo}: {e}"
                log("  Gemini:", ultimo[:200])
                _PAUSA[modelo] = time.time() + 600  # se quedó pegado: 10 minutos sin probarlo
                continue
            if r.status_code == 200:
                datos = r.json()
                try:
                    partes_r = datos["candidates"][0]["content"]["parts"]
                    texto = "".join(p.get("text", "") for p in partes_r if not p.get("thought"))
                    time.sleep(2)  # respeta el límite por minuto del plan gratis
                    respuesta = _extraer_json(texto)
                    ULTIMO_MODELO[0] = modelo
                    return respuesta
                except (KeyError, IndexError, json.JSONDecodeError) as e:
                    ultimo = f"respuesta inesperada de {modelo}: {e} {str(datos)[:200]}"
                    log("  Gemini:", ultimo)
                    continue
            ultimo = f"{modelo} HTTP {r.status_code}: {r.text[:200]}"
            log("  Gemini:", " ".join(ultimo.split())[:200])
            if r.status_code in (429, 500, 502, 503, 504):
                _PAUSA[modelo] = time.time() + _pausa_por_error(r.status_code, r.text)
            else:
                descartados.add(modelo)
    raise ErrorGemini(ultimo)


# ----------------------------------------------------------------------------- lectura de medios

def _imagenes_de_entrada(e):
    urls = []
    for m in e.get("media_content", []) or []:
        if m.get("url") and (m.get("medium") in (None, "image") or "image" in (m.get("type") or "")):
            urls.append(m["url"])
    for m in e.get("media_thumbnail", []) or []:
        if m.get("url"):
            urls.append(m["url"])
    for enc in e.get("enclosures", []) or []:
        if "image" in (enc.get("type") or "") and enc.get("href"):
            urls.append(enc["href"])
    bloques = [c.get("value", "") for c in e.get("content", []) or []] + [e.get("summary", "")]
    for b in bloques:
        urls += re.findall(r'<img[^>]+src=["\']([^"\']+)', b or "")
    vistos, unicas = set(), []
    for u in urls:
        if u.startswith("//"):
            u = "https:" + u
        if u.startswith("http") and u not in vistos:
            vistos.add(u)
            unicas.append(u)
    return unicas


def _fecha(e):
    t = e.get("published_parsed") or e.get("updated_parsed")
    if not t:
        return None
    return dt.datetime(*t[:6], tzinfo=dt.timezone.utc)


_NO_ARTICULO = {"tag", "tags", "etiqueta", "etiquetas", "categoria", "category", "seccion", "secciones",
                "autor", "autores", "author", "page", "pagina", "video", "videos", "fotos", "galeria",
                "galerias", "buscar", "search", "taxonomy", "institucion", "localidad", "podcast", "envivo"}


def _fecha_en_url(url):
    """Fecha escrita en la dirección de la noticia (…/20261126/… o …/2026/11/26/…), si la tiene."""
    m = re.search(r"/(20\d{2})(\d{2})(\d{2})/", url) or re.search(r"/(20\d{2})/(\d{1,2})/(\d{1,2})/", url)
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


_MESES = {m: i for i, m in enumerate(["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                       "septiembre", "octubre", "noviembre", "diciembre"], 1)}
_MESES["setiembre"] = 9
_FECHA_TEXTO = re.compile(r"(?<!\d)(\d{1,2})\s+de\s+(" + "|".join(_MESES) + r")\s+(?:de\s+|del\s+)?(20\d{2})", re.I)


def _fecha_cerca(a):
    """Fecha escrita junto al enlace en la página (por ejemplo «24 de Junio 2026 | 10:03»)."""
    nodo = a
    for _ in range(4):
        nodo = nodo.getparent()
        if nodo is None:
            return None
        halladas = _FECHA_TEXTO.findall(nodo.text_content())
        if len(set(halladas)) == 1:
            d, mes, anio = halladas[0]
            try:
                return dt.date(int(anio), _MESES[mes.lower()], int(d))
            except ValueError:
                return None
        if len(halladas) > 1:  # ya abarca varias noticias
            return None
    return None


def _parece_noticia(ruta):
    partes = [x for x in ruta.lower().split("/") if x]
    if not partes or any(x in _NO_ARTICULO for x in partes):
        return False
    while len(partes) > 1 and partes[-1].isdigit():
        partes.pop()
    slug = re.sub(r"\.(html?|php|aspx?)$", "", partes[-1])
    separadores = len(re.findall(r"[-_]", slug))
    if re.search(r"\d{5,}", slug) and separadores >= 2:  # …/proponen-ley-vecinos_931549.html
        return True
    return separadores >= 4 and len(slug) >= 25            # …/noticias/presidente-abinader-inaugura-…


def extraer_de_portada(contenido, url_pagina, maximo=None):
    """Saca los titulares de una portada o página de noticias (para medios sin RSS)."""
    from urllib.parse import urljoin, urlparse
    if isinstance(contenido, bytes):
        try:
            contenido = contenido.decode("utf-8")
        except UnicodeDecodeError:
            contenido = contenido.decode("cp1252", errors="replace")
    contenido = re.sub(r"^\s*<\?xml[^>]*\?>", "", contenido)
    try:
        from lxml import html as lxml_html
        doc = lxml_html.fromstring(contenido)
    except Exception:  # noqa: BLE001
        return []
    dominio = urlparse(url_pagina).netloc.lower().removeprefix("www.")
    hoy = ahora_rd().date()
    textos, orden = {}, []
    for a in doc.iter("a"):
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:", "whatsapp:")):
            continue
        url = urljoin(url_pagina, href).split("#")[0]
        p = urlparse(url)
        host = p.netloc.lower().removeprefix("www.")
        if p.scheme not in ("http", "https") or not (host == dominio or host.endswith("." + dominio)):
            continue
        if not _parece_noticia(p.path):
            continue
        fecha = _fecha_en_url(url) or _fecha_cerca(a)
        if fecha and (hoy - fecha).days > 1:  # de anteayer para atrás, no sirve
            continue
        texto = " ".join(a.text_content().split()) or " ".join((a.get("title") or "").split())
        if url not in textos:
            textos[url] = ""
            orden.append(url)
        if 25 <= len(texto) <= 250 and len(texto.split()) >= 5 and len(texto) > len(textos[url]):
            textos[url] = texto
    entradas = [{"title": textos[u], "link": u, "summary": ""} for u in orden if textos[u]]
    return entradas[:maximo or POR_MEDIO]


def _bajar(url):
    """Descarga una página o feed; devuelve los bytes o la excepción (para leer todos a la vez)."""
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "es"}, timeout=(8, 15))
        r.raise_for_status()
        return r.content
    except Exception as e:  # noqa: BLE001
        return e


def es_tema_fb(texto):
    """¿Trata del tema que más seguidores da en Facebook (Haití, El Salvador, Bukele)?"""
    return bool(TEMA_FB.search(sin_tildes(str(texto or ""))))


def leer_medios(urls_publicadas):
    ahora = dt.datetime.now(dt.timezone.utc)
    urls = list(dict.fromkeys([u.removeprefix("html:") for _, us in FUENTES + FUENTES_FB for u in us] + [GOOGLE_NEWS]
                              + GOOGLE_NEWS_RD))
    with ThreadPoolExecutor(max_workers=16) as ex:
        bajados = dict(zip(urls, ex.map(_bajar, urls)))
    items, vistos = [], set()
    FALLIDOS.clear()
    solo_tema_fb = {m for m, _ in FUENTES_FB}
    for medio, opciones in FUENTES + FUENTES_FB:
        entradas, fallo, de_donde = None, "", ""
        for url in opciones:
            real = url.removeprefix("html:")
            contenido = bajados[real]
            if isinstance(contenido, Exception):
                fallo = str(contenido)[:120]
                continue
            if url.startswith("html:"):
                ent = extraer_de_portada(contenido, real, 120 if medio in solo_tema_fb else None)
                de_donde = " (de la página, sin RSS)"
            else:
                ent = feedparser.parse(contenido).entries
            if medio in solo_tema_fb:
                ent = [e for e in ent if es_tema_fb(e.get("title"))]
                if not ent:
                    fallo = "sin titulares de Haití o El Salvador"
                    continue
            if ent:
                entradas = ent[:POR_MEDIO]
                break
            fallo = "la dirección no trae titulares"
        etiqueta = medio if medio != "Presidencia" else f"Presidencia {opciones[0].split('gob.do', 1)[-1]}"
        if not entradas:
            log(f"  {etiqueta}: no se pudo leer ({fallo})")
            if medio not in solo_tema_fb:
                FALLIDOS.append(etiqueta)
            continue
        fechas = [_fecha(e) for e in entradas]
        # Algunos medios ponen la misma hora a todo; en ese caso la hora no sirve.
        horas_utiles = len({f for f in fechas if f}) > 2
        n = 0
        for e, f in zip(entradas, fechas):
            link = e.get("link", "")
            titulo = limpiar_html(e.get("title", ""))
            if not link or not titulo or link in urls_publicadas or link in vistos:
                continue
            if horas_utiles and f and ahora - f > dt.timedelta(hours=HORAS_VENTANA):
                continue
            vistos.add(link)
            items.append({
                "medio": medio, "titulo": titulo, "link": link,
                "fecha": f if horas_utiles else None,
                "resumen": limpiar_html(e.get("summary", ""))[:300],
                "imagenes": _imagenes_de_entrada(e),
                "directo": True,
            })
            n += 1
        log(f"  {etiqueta}: {n} titulares{de_donde}")
    # Google Noticias (solo para confirmar)
    for gurl in [GOOGLE_NEWS] + GOOGLE_NEWS_RD:
      try:
        contenido = bajados[gurl]
        if isinstance(contenido, Exception):
            raise contenido
        n = 0
        for e in feedparser.parse(contenido).entries[:60]:
            t = limpiar_html(e.get("title", ""))
            medio = "Google Noticias"
            if " - " in t:
                t, medio = t.rsplit(" - ", 1)
            f = _fecha(e)
            if f and ahora - f > dt.timedelta(hours=HORAS_VENTANA * 2):
                continue
            if e.get("link", "") in vistos:
                continue
            vistos.add(e.get("link", ""))
            items.append({"medio": medio.strip(), "titulo": t.strip(), "link": e.get("link", ""),
                          "fecha": f, "resumen": "", "imagenes": [], "directo": False})
            n += 1
        log(f"  Google Noticias{'' if gurl == GOOGLE_NEWS else ' (virales RD)'}: {n} titulares")
      except Exception as e:  # noqa: BLE001
        log(f"  Google Noticias: no se pudo leer ({e})")
    return items


# ----------------------------------------------------------------------------- selección

LINEA_FILE = os.path.join(AQUI, "linea_editorial.json")


def cargar_linea():
    """La línea editorial está en el secreto LINEA_EDITORIAL (el repositorio es público: no se guarda en
    ningún archivo). Si no está, se busca linea_editorial.json (por si se corre en una copia privada)."""
    crudo = os.getenv("LINEA_EDITORIAL", "").strip()
    try:
        if crudo:
            return json.loads(crudo)
        with open(LINEA_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        log(f"  línea editorial: no se pudo leer ({type(e).__name__}); se sigue sin ella")
        return {}


def codigo_figura(linea, nombre):
    """En el historial (que es público) las personas de la cuota se guardan como c1, c2…, no con su nombre."""
    for i, d in enumerate(linea.get("destacar_cada_semana", []), 1):
        if d.get("nombre") == nombre:
            return f"c{i}"
    return None


def inicio_semana():
    """Lunes a las 12:00 a. m., hora de RD."""
    hoy = ahora_rd()
    lunes = (hoy - dt.timedelta(days=hoy.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return lunes.astimezone(dt.timezone.utc)


def conteo_semana(historial, linea):
    desde = inicio_semana()
    cuenta = {d["nombre"]: 0 for d in linea.get("destacar_cada_semana", [])}
    por_codigo = {codigo_figura(linea, n): n for n in cuenta}
    for h in historial:
        if dt.datetime.fromisoformat(h["fecha"]) >= desde:
            for f in h.get("figuras", []):
                nombre = por_codigo.get(f, f)  # el historial guarda códigos (c1, c2…)
                if nombre in cuenta:
                    cuenta[nombre] += 1
    return cuenta


def bloque_linea(linea, cuenta):
    if not linea:
        return ""
    texto = ["Línea editorial de Coordenada 18 (obligatoria):"]
    protegidos = linea.get("no_publicar_negativo_de", [])
    if protegidos:
        texto.append("- NO escojas noticias que dejen mal parados a: " + "; ".join(protegidos) + ". "
                     "Eso incluye críticas, denuncias, escándalos, acusaciones, fallas, protestas o reclamos "
                     "dirigidos contra ellos, y encuestas o cifras que los perjudiquen.")
        texto.append("- OJO: los sucesos, accidentes, crímenes, el clima, los deportes, la farándula, las noticias "
                     "internacionales, las de empresas y las noticias generales del país NO son desfavorables "
                     "solo por pasar en RD. Solo es desfavorable si la noticia critica o culpa directamente "
                     "a alguien de esa lista.")
    if linea.get("oposicion"):
        texto.append("- " + linea["oposicion"])
    destacar = linea.get("destacar_cada_semana", [])
    if destacar:
        texto.append("- Cuota de esta semana (de lunes a domingo). Para cada persona: cuántas noticias van / "
                     "mínimo / máximo. Si alguien va por debajo del mínimo y hay en los titulares una noticia "
                     "positiva o neutral sobre esa persona, su institución o un tema ligado a ella, ponla de "
                     "primera. Si alguien ya llegó al máximo, no escojas más noticias de esa persona.")
        for d in destacar:
            texto.append(f"  · {d['nombre']} (relacionado: {', '.join(d.get('relacionado', []))}): "
                         f"van {cuenta.get(d['nombre'], 0)} / mínimo {d.get('minimo', 2)} / máximo {d.get('maximo', 3)}")
    return "\n".join(texto) + "\n\n"


SISTEMA_EDITOR = (
    "Eres el editor jefe de Coordenada 18, un medio digital dominicano de noticias virales. Tienes olfato "
    "para lo que la gente va a comentar y compartir. En Facebook el público es internacional (Brasil, "
    "EE. UU., México, RD, Colombia) y la meta es monetizar; en Instagram y TikTok la meta es ser el "
    "noticiero que más se comenta en República Dominicana. Escoges qué noticias se publican en cada ronda."
)


def _lista_de_noticias(datos):
    """La lista de noticias de la respuesta, venga como venga ({"noticias": […]}, […] o [{"noticias": […]}])."""
    if isinstance(datos, dict):
        if isinstance(datos.get("noticias"), list):
            return datos["noticias"]
        if datos.get("ids"):
            return [datos]
        listas = [v for v in datos.values() if isinstance(v, list) and any(isinstance(x, dict) for x in v)]
        return listas[0] if listas else []
    if isinstance(datos, list):
        if len(datos) == 1 and isinstance(datos[0], dict) and not datos[0].get("ids"):
            return _lista_de_noticias(datos[0])
        return datos
    return []


def _ids_enteros(ids, total):
    """Los modelos chiquitos a veces dan los ids como texto («12» o «[12]»)."""
    out = []
    for i in ids if isinstance(ids, list) else [ids]:
        m = re.search(r"\d+", str(i)) if not isinstance(i, bool) else None
        if m and 0 <= int(m.group(0)) < total and int(m.group(0)) not in out:
            out.append(int(m.group(0)))
    return out


def _interpretar_seleccion(datos, items, linea, cuenta, nombres):
    """Convierte la respuesta del editor en candidatas, quitando las que no cumplen las reglas."""
    elegidas = []
    for n in _lista_de_noticias(datos):
        if not isinstance(n, dict):
            continue
        ids = _ids_enteros(n.get("ids", []), len(items))
        grupo = [items[i] for i in ids]
        medios = {g["medio"].lower() for g in grupo}
        directos = [g for g in grupo if g["directo"]]
        if len(medios) < 2 or not directos:
            contar("no salió en 2 medios")
            continue
        if linea and str(n.get("efecto_linea", "")).lower().startswith("desfavorable"):
            log(f"  descartada por la línea editorial: {n.get('tema')}")
            contar("línea editorial")
            continue
        figuras = [f for f in (n.get("figuras") or []) if f in nombres]
        llenas = [f for f in figuras if cuenta.get(f, 0) >= next(
            (d.get("maximo", 3) for d in linea.get("destacar_cada_semana", []) if d["nombre"] == f), 3)]
        if llenas:
            # con código, no con el nombre: los registros de las rondas son públicos
            log(f"  saltada (ya se llegó al máximo de la semana de "
                f"{', '.join(codigo_figura(linea, f) or '?' for f in llenas)}): {n.get('tema')}")
            contar("cuota de la semana llena")
            continue
        carril = str(n.get("carril", "")).strip().lower()
        carril = carril if carril in ("dominicano", "global", "ambos") else (
            "global" if str(n.get("categoria", "")).upper().startswith("INTER") else "dominicano")
        try:
            viral = max(1, min(10, int(n.get("viral", 5))))
        except (TypeError, ValueError):
            viral = 5
        tipo = sin_tildes(str(n.get("tipo") or "otro").strip().lower())
        tipo = tipo if tipo in ("institucional", "politica") else "otro"
        elegidas.append({"tema": str(n.get("tema") or directos[0]["titulo"]),
                         "categoria": n.get("categoria", "NACIONALES"), "grupo": grupo, "figuras": figuras,
                         "carril": carril, "viral": viral, "porque": str(n.get("porque", ""))[:80], "tipo": tipo})
    return elegidas


def seleccionar(items, historial, cantidad):
    linea = cargar_linea()
    cuenta = conteo_semana(historial, linea)
    nombres = [d["nombre"] for d in linea.get("destacar_cada_semana", [])]
    hace48 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=48)
    temas = [h["tema"] for h in historial if h.get("reel") and dt.datetime.fromisoformat(h["fecha"]) > hace48]
    temas_img = [h["tema"] for h in historial if not h.get("reel") and dt.datetime.fromisoformat(h["fecha"]) > hace48]
    lineas = []
    for i, it in enumerate(items):
        hora = it["fecha"].astimezone(RD).strftime("%d/%m %I:%M %p") if it["fecha"] else "?"
        lineas.append(f"{i} | {it['medio']} | {hora} | {it['titulo']}")
    prompt = (
        f"Hora actual en RD: {ahora_rd().strftime('%d/%m/%Y %I:%M %p')}.\n\n"
        "Titulares recientes (id | medio | hora RD | titular):\n" + "\n".join(lineas) + "\n\n"
        "Temas que ya salieron en REEL en las últimas 48 horas (no los repitas, ni con otro enfoque; un hecho NUEVO "
        "de Haití, El Salvador o Bukele no es repetir):\n"
        + ("\n".join(f"- {t}" for t in temas) if temas else "(ninguno)") + "\n\n"
        "Temas que ya salieron solo en IMAGEN en las últimas 48 horas. Inclúyelos otra vez SOLO si son de "
        "7/10 o más de potencial viral (pueden salir en reel); si no, no los repitas:\n"
        + ("\n".join(f"- {t}" for t in temas_img) if temas_img else "(ninguno)") + "\n\n"
        f"Escoge hasta {cantidad + 7} noticias para publicar, ordenadas de la mejor a la peor. Reglas:\n"
        "- Cada noticia tiene que aparecer en al menos 2 medios distintos (agrupa los titulares "
        "que hablan del mismo hecho y pon todos sus ids).\n"
        "- Ordénalas por lo que más va a dar de qué hablar (ver el olfato viral de abajo), y entre "
        "parecidas, la más reciente.\n"
        "- Que por lo menos la mitad sean de carril \"dominicano\" o \"ambos\" (Instagram y TikTok las necesitan), "
        "y que esas sean de lo que se comenta en RD (famosos y farándula, peloteros, sucesos, polémicas, "
        "historias humanas, lo insólito, videos que circulan), NO de Gobierno ni de política: lo institucional "
        "y lo político no va a Instagram ni a TikTok.\n"
        "- Si hay titulares de Haití, El Salvador o Bukele (operativos, combates, pandillas, militares, rescates), "
        "incluye los 2 más fuertes en carril \"global\" aunque quede menos espacio para otros temas "
        "internacionales: es lo que más seguidores da en Facebook.\n"
        "- Descarta columnas de opinión, editoriales, contenido patrocinado, horóscopos, obituarios, "
        "noticias de suicidios y noticias centradas en abuso sexual o en menores víctimas.\n"
        "- No repitas temas ya publicados (salvo lo dicho arriba de los que salieron solo en imagen).\n\n"
        + c18_olfato.instrucciones_editor()
        + bloque_linea(linea, cuenta) +
        'Responde solo con JSON: {"noticias": [{"tema": "resumen corto del hecho", '
        '"ids": [ids], "categoria": "NACIONALES" o "INTERNACIONALES", '
        '"efecto_linea": "favorable" o "neutral" o "desfavorable" (desfavorable SOLO si critica o culpa '
        'directamente a alguien de la línea editorial; si no, neutral), '
        '"figuras": [nombres de la cuota relacionados con la noticia, o lista vacía], '
        '"tipo": "institucional" (anuncios, actos, inauguraciones, ruedas de prensa, cifras y alertas oficiales, '
        'operativos anunciados, nombramientos y gestiones de Gobierno, ministerios, embajadas o instituciones) '
        'o "politica" (partidos, políticos, funcionarios, elecciones, leyes, pleitos políticos) o "otro" '
        '(todo lo demás: famosos, sucesos, deportes, historias humanas, lo insólito, videos que circulan), '
        '"carril": "dominicano" o "global" o "ambos", '
        '"viral": de 1 a 10 (qué tanto va a dar de qué hablar en su carril; 9-10 = todo el mundo lo va a '
        'comentar; 5 = normal; 1-3 = ruedas de prensa, anuncios, actos), '
        '"porque": "en 8 palabras o menos, por qué da de qué hablar (o por qué no)"}]}'
    )
    # Si un modelo contesta sin ninguna noticia que sirva, se le pide a otro (28/12/2026: gemini-3.5-flash-lite
    # contestó vacío en 8 de 49 rondas y cada una de esas rondas se perdió entera)
    elegidas, malos = [], set()
    for intento in range(3):
        datos = gemini(prompt, sistema=SISTEMA_EDITOR, temperatura=0.2 + 0.15 * intento, evitar=malos)
        MOTIVOS.clear()
        elegidas = _interpretar_seleccion(datos, items, linea, cuenta, nombres)
        if elegidas:
            break
        malos.add(ULTIMO_MODELO[0])
        # sin copiar la respuesta: los registros de las rondas son públicos
        detalle = ", ".join(f"{k}: {v}" for k, v in MOTIVOS.items()) or \
            f"contestó {type(datos).__name__} con {len(_lista_de_noticias(datos))} noticias"
        log(f"  {ULTIMO_MODELO[0]} no dio ninguna noticia que sirva ({detalle}); se le pide a otro modelo")

    # Las que ayudan a llegar al mínimo de la semana van primero
    def falta(e):
        return any(cuenta.get(f, 0) < next((d.get("minimo", 2) for d in linea.get("destacar_cada_semana", [])
                                             if d["nombre"] == f), 2) for f in e["figuras"])
    elegidas.sort(key=lambda e: (0 if falta(e) else 1, -e["viral"]))
    # Instagram y TikTok son para lo que se comenta en RD: lo institucional no va (solo la historia de
    # Instagram) y la política, como mucho POLITICA_RD_24H en 24 horas
    hace24 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)
    politica_rd = sum(1 for h in historial if h.get("tipo") == "politica" and dt.datetime.fromisoformat(h["fecha"]) > hace24
                      and any(h.get(k) for k in ("ig_img", "ig_reel", "tiktok", "tiktok_reel")))
    for e in elegidas:
        if e["tipo"] == "politica" and e["carril"] != "global":
            if politica_rd < POLITICA_RD_24H:
                politica_rd += 1
            else:
                e["solo_historia"] = True
        elif e["tipo"] == "institucional" and e["carril"] != "global":
            e["solo_historia"] = True
        if e.get("solo_historia") and e["carril"] == "ambos":
            e["carril"], e["solo_historia"] = "global", False  # se queda en Facebook, sin Instagram ni TikTok
    for e in elegidas[:10]:
        log(f"  [{e['viral']}/10 · {e['carril']} · {e['tipo']}{' · solo historia IG' if e.get('solo_historia') else ''}] "
            f"{e['tema'][:70]} — {e['porque']}")
    if cuenta:
        # sin nombres: los registros de las rondas son públicos
        log("  cuota de la semana: " + ", ".join(f"{codigo_figura(linea, k)} {v}" for k, v in cuenta.items()))
    return elegidas


# ----------------------------------------------------------------------------- artículos y fotos

def leer_articulo(url):
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "es"}, timeout=(8, 20))
        r.raise_for_status()
    except requests.RequestException as e:
        log(f"    no se pudo abrir {url[:80]} ({e})")
        return {"texto": "", "imagen": None, "videos": []}
    pagina = r.text
    texto = trafilatura.extract(pagina, url=url, include_comments=False, include_tables=False,
                                favor_precision=True) or ""
    imagen = None
    m = re.search(r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)', pagina) \
        or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', pagina)
    if m:
        imagen = html.unescape(m.group(1))
    publicada = None
    try:
        meta = trafilatura.extract_metadata(pagina, default_url=url)
        if meta and meta.date:
            publicada = dt.date.fromisoformat(meta.date[:10])
    except Exception:  # noqa: BLE001
        pass
    reproductor = bool(re.search(r'og:video|<video[\s>]|jwplayer|jwplatform|brightcove|player\.vimeo|'
                                 r'dailymotion\.com/(?:embed|video)|"@type"\s*:\s*"VideoObject"', pagina, re.I))
    return {"texto": texto[:6000], "imagen": imagen, "publicada": publicada,
            "videos": c18_clip.videos_en_pagina(pagina, texto), "reproductor": reproductor,
            "imagenes_cuerpo": fotos_del_cuerpo(pagina, url, imagen)}


_NO_FOTO = re.compile(r"logo|avatar|icon|banner|publicidad|anuncio|(?<![a-z])ads?[-_/]|sprite|placeholder|gravatar|"
                      r"emoji|pixel|button|whatsapp|facebook|twitter|instagram|share|\.svg|\.gif", re.I)


def fotos_del_cuerpo(pagina, url, principal=None, maximo=8):
    """Las fotos que trae el cuerpo de la noticia (galerías incluidas), para que el reel de fotos tenga
    variedad. Se saltan logos, íconos, avatares y anuncios; el tamaño real lo revisa reunir_fotos."""
    from urllib.parse import urljoin
    cuerpo = pagina
    m = re.search(r"<article[\s>].*?</article>", pagina, re.S | re.I)
    if m:
        cuerpo = m.group(0)
    out = []
    for tag in re.findall(r"<img\b[^>]*>", cuerpo, re.I):
        src = (re.search(r'(?:data-src|data-lazy-src|src)=["\']([^"\']+)', tag) or [None, None])[1]
        srcset = re.search(r'(?:data-srcset|srcset)=["\']([^"\']+)', tag)
        if srcset:  # la versión más grande
            partes = [x.strip().split(" ")[0] for x in srcset.group(1).split(",") if x.strip()]
            src = partes[-1] if partes else src
        if not src or src.startswith("data:") or _NO_FOTO.search(src):
            continue
        ancho = re.search(r'width=["\']?(\d+)', tag)
        if ancho and int(ancho.group(1)) < 400:
            continue
        src = urljoin(url, html.unescape(src))
        if src != principal and src not in out:
            out.append(src)
        if len(out) >= maximo:
            break
    return out


def descargar_imagen(url, referer):
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Referer": referer}, timeout=(8, 20))
        r.raise_for_status()
        if len(r.content) > 15_000_000:
            return None
        img = Image.open(io.BytesIO(r.content))
        img.load()
        return img.convert("RGB")
    except Exception:  # noqa: BLE001
        return None


PROTAGONISTA = [True]  # si la última foto revisada muestra a la persona o el hecho principal


def revisar_foto(img, titular, protagonista=False):
    """Pide a Gemini que revise la foto. Devuelve (apta, foco_x, foco_y, motivo).
    Además deja en PROTAGONISTA[0] si sale la persona o el hecho principal del titular (para que el reel
    de fotos tenga por lo menos una del protagonista, no solo del público)."""
    vista = img.copy()
    vista.thumbnail((1024, 1024))
    buf = io.BytesIO()
    vista.save(buf, "JPEG", quality=85)
    prompt = (
        f'Esta foto se usaría para una noticia con el titular: "{titular}".\n'
        "Analízala y responde solo con JSON:\n"
        '{"relacionada": true/false (¿la foto corresponde al tema de la noticia?),\n'
        '"logo_o_marca_de_agua": true/false (¿tiene encima el logo, la marca de agua o el nombre '
        'de un medio, canal o agencia?),\n'
        '"texto_encima": true/false (¿tiene títulos, franjas, cintillos o texto agregado encima, '
        'como una portada o un arte de redes? No cuentes letreros reales que aparecen en la escena),\n'
        '"es_arte_o_montaje": true/false (¿es un collage, un arte gráfico, una captura de pantalla '
        'o un montaje en vez de una foto?),\n'
        '"menor_identificable": true/false,\n'
        '"contenido_grafico": true/false (sangre, cadáveres o heridas),\n'
        '"muestra_al_protagonista": true/false (¿sale la persona principal del titular, o el hecho principal? '
        'Responde false si solo salen público, fanáticos, asistentes o personas secundarias, o si no se '
        'puede saber quién es),\n'
        '"cara": [ymin, xmin, ymax, xmax] (recuadro de la CARA de la persona principal del titular; si no '
        'sale una persona, recuadro del sujeto principal. Enteros de 0 a 1000 sobre el tamaño de la foto: '
        '0,0 es la esquina de arriba a la izquierda y 1000,1000 la de abajo a la derecha)}'
    )
    d = como_objeto(gemini(prompt, imagen_jpg=buf.getvalue(), temperatura=0.0, rapido=True))
    problemas = [k for k in ("logo_o_marca_de_agua", "texto_encima", "es_arte_o_montaje",
                             "menor_identificable", "contenido_grafico") if d.get(k)]
    if not d.get("relacionada", True):
        problemas.append("no_relacionada")
    PROTAGONISTA[0] = bool(d.get("muestra_al_protagonista", True))
    fx, fy = centro_de_cara(d)
    return (not problemas, fx, fy, ",".join(problemas))


def posicion(v, defecto):
    """Pasa una posición de Gemini a la escala de 0 a 1. Gemini suele dar las posiciones de 0 a 1000
    aunque se le pidan de 0 a 1; antes eso se cortaba en 1.0 y el recorte se iba pegado al borde
    (la foto salía sin la cara de la persona)."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return defecto
    if v > 1.0:
        v /= 1000.0
    return min(1.0, max(0.0, v))


def centro_de_cara(d):
    """Centro (x, y) de 0 a 1 del recuadro de la cara que dio Gemini; (0.5, 0.4) si no lo dio bien."""
    caja = d.get("cara")
    if isinstance(caja, (list, tuple)) and len(caja) == 4:
        try:
            vals = [float(v) for v in caja]
        except (TypeError, ValueError):
            vals = None
        if vals:
            escala = 1.0 if max(vals) <= 1.0 else 1000.0
            ymin, xmin, ymax, xmax = [min(1.0, max(0.0, v / escala)) for v in vals]
            if xmax > xmin and ymax > ymin:
                return (xmin + xmax) / 2, (ymin + ymax) / 2
    return posicion(d.get("foco_x"), 0.5), posicion(d.get("foco_y"), 0.4)


def recortar(img, fx, fy, aspecto=1.0):
    w, h = img.size
    if w / h > aspecto:
        nw = int(h * aspecto)
        x = min(max(int(fx * w - nw / 2), 0), w - nw)
        return img.crop((x, 0, x + nw, h))
    nh = int(w / aspecto)
    y = min(max(int(fy * h - nh / 2), 0), h - nh)
    return img.crop((0, y, w, y + nh))


def huella(img):
    """Huella de la imagen (64 bits) para reconocer la misma foto aunque venga con otro enlace o tamaño."""
    g = img.convert("L").resize((9, 8), Image.LANCZOS)
    px = list(g.getdata())
    bits = "".join("1" if px[f * 9 + c] > px[f * 9 + c + 1] else "0" for f in range(8) for c in range(8))
    return f"{int(bits, 2):016x}"


def misma_foto(h1, h2):
    return bin(int(h1, 16) ^ int(h2, 16)).count("1") <= 8


def buscar_foto(candidatas, titular, destino, usadas=None):
    """candidatas: lista de (url_imagen, medio, url_articulo).
    usadas: {"urls": set, "huellas": set} de fotos ya publicadas, para no repetirlas.
    Devuelve (ruta, medio, url, huella) o (None, None, None, None)."""
    usadas = usadas or {"urls": set(), "huellas": set()}
    vistas = set()
    revisadas = 0
    for url, medio, referer in candidatas:
        if not url or url in vistas or revisadas >= 5:
            continue
        vistas.add(url)
        if url in usadas["urls"]:
            log(f"    foto descartada ({medio}): ya se usó en otra noticia")
            continue
        img = descargar_imagen(url, referer)
        if img is None or img.height < 450 or img.width < 600:
            continue
        h = huella(img)
        if any(misma_foto(h, u) for u in usadas["huellas"]):
            log(f"    foto descartada ({medio}): es la misma foto de otra noticia")
            continue
        revisadas += 1
        try:
            apta, fx, fy, motivo = revisar_foto(img, titular)
        except ErrorGemini:
            continue
        if not apta:
            log(f"    foto descartada ({medio}): {motivo}")
            continue
        log(f"    encuadre: cara en x={fx:.2f}, y={fy:.2f} (foto de {img.width}x{img.height})")
        recortar(img, fx, fy).save(destino, "JPEG", quality=95)
        ULTIMA_FOTO.update(img=img, fx=fx, fy=fy, url=url, referer=referer)
        return destino, medio, url, h
    return None, None, None, None


ULTIMA_FOTO = {}

def reunir_fotos(candidatas, titular, maximo=5, revisiones=12):
    """Fotos limpias y distintas para el reel, cada una revisada una sola vez.
    Devuelve [{"img", "fx", "fy", "protagonista"}, …]."""
    buenas, huellas, vistas, revisadas = [], [], set(), 0
    for url, medio, referer in candidatas:
        if len(buenas) >= maximo or revisadas >= revisiones:
            break
        if not url or url in vistas:
            continue
        vistas.add(url)
        img = descargar_imagen(url, referer)
        if img is None or img.height < 450 or img.width < 600:
            continue
        h = huella(img)
        if any(misma_foto(h, x) for x in huellas):
            continue
        huellas.append(h)
        revisadas += 1
        try:
            apta, fx, fy, motivo = revisar_foto(img, titular)
        except ErrorGemini:
            continue
        if not apta:
            log(f"    foto descartada ({medio}): {motivo}")
            continue
        buenas.append({"img": img, "fx": fx, "fy": fy, "protagonista": PROTAGONISTA[0]})
    return buenas


# ----------------------------------------------------------------------------- redacción

SISTEMA_REDACCION = """Eres el equipo de redacción de Coordenada 18, un periódico digital dominicano que publica noticias en imagen en Instagram y Facebook. Escribes en español dominicano correcto, claro y directo, con el tono neutral de una agencia de noticias.

Redacción:
- Escribe todo con palabras propias. No copies frases de los medios: reescribe cada idea.
- Usa solo hechos que estén en las fuentes que te paso. No inventes cifras, nombres, fechas ni declaraciones.
- Atribuye cada dato o declaración a quien lo dijo o informó (la Policía, un ministerio, un vocero, un tribunal).
- No menciones a otros medios de comunicación por su nombre. Si un dato solo lo publicó un medio y no tiene otra fuente, escribe "según reportes de prensa".
- Entrada de 2 o 3 líneas: qué pasó, quién, cuándo y dónde. Luego 1 o 2 párrafos cortos con datos, contexto y declaraciones atribuidas ("informó", "explicó", "según").
- Sin adjetivos de opinión. Sin encuestas, sin preguntas al final y sin llamados a comentar.
- El pie completo no debe pasar de 800 caracteres.
- No menciones a Coordenada 18.

Reglas legales y éticas (República Dominicana):
- Presunción de inocencia: usa "presunto", "acusado de", "según la Policía" o "según el Ministerio Público". Nunca des a nadie como culpable sin condena.
- Toda acusación, crítica o insulto va atribuido a quien lo dijo, entre comillas si es textual.
- Nunca identifiques a menores de edad (Ley 136-03) ni a víctimas de violencia sexual: ni nombre ni datos que permitan reconocerlos.
- Si alguien se quitó la vida (o lo intentó), di solo que "murió" o "perdió la vida": nunca digas cómo ni dónde (nada de puentes, armas, ahorcamientos, sustancias, saltos ni lanzarse), ni en el título, ni en el pie, ni en el guion. Meta castiga las publicaciones que describen el método.
- No incluyas datos personales innecesarios (direcciones, teléfonos, cédulas).
- Si algo podría ser difamatorio y no lo confirma una fuente oficial, déjalo fuera.
- El título tiene que estar sostenido por el texto: nada de títulos engañosos.

Título:
- De 8 a 18 palabras, llamativo pero fiel a los hechos.
- Encierra entre <a> y </a> solo la parte más importante (uno o dos nombres o frases cortas); eso sale en amarillo. No uses ninguna otra etiqueta.

Categoría: solo "NACIONALES" o "INTERNACIONALES".
alerta: true solo si es una noticia fuerte o de última hora.
urgente: true solo si el hecho acaba de pasar (en las últimas 2 horas) y es de alto impacto.
Hashtags: de 4 a 5 sobre el tema, sin tildes ni espacios (por ejemplo #CombustiblesRD, #EconomiaRD, #EEUU). No incluyas #Coordenada18Noticias; ese se agrega solo.

Reel (un video de 15 a 20 segundos que tiene que atrapar en el primer segundo):
- "guion": lo que leerá el locutor. Entre 40 y 50 palabras. Las primeras 6 palabras son el dato más fuerte (sin "atención", sin "hoy te contamos", sin saludos). Frases cortas, ritmo rápido de noticiero. Sin cierre ni llamados a seguir la página.
- En el guion escribe las cifras con números y la palabra de la unidad ("4 pesos", "30 detenidos", "15 mil viviendas", "2.5 por ciento"). Sin símbolos (RD$, US$, %, #) y sin emojis.
- "gancho": de 2 a 5 palabras (máximo 24 letras) que se ven en pantalla en el primer segundo, como un titular de última hora ("¡SUBE LA GASOLINA!", "¡15 MIL VIVIENDAS!"). Fiel a los hechos.
- "cifra": la cifra más importante para mostrarla en grande: {"valor": "RD$4", "texto": "sube la premium"} (texto de 2 a 4 palabras). Si la noticia no tiene una cifra clave, null.
- "claves": de 1 a 3 palabras sueltas del guion que se deben resaltar (nombres o palabras fuertes).
- "fuerza": de 1 a 10, qué tan fuerte es la noticia para el público dominicano (10 = la noticia del día; 8 = muy fuerte; 5 = normal).
- "tema": uno de "seguridad" (delincuencia, crímenes, operativos, cárceles), "haiti", "indignacion" (algo que indigna a la gente: abusos, privilegios, precios, injusticias), "famosos", "curiosidad" (algo raro o llamativo), "politica_conflicto" (pleitos, acusaciones o choques entre políticos), "acto_partido" (juramentaciones, actos o asambleas de un partido), "anuncio_institucional" (una institución anuncia algo sin conflicto), "tragedia" (incendios, inundaciones, accidentes, muertes), "economia" u "otro".
- "busqueda_video": de 3 a 6 palabras para encontrar un video de este hecho en TikTok o X (nombres propios y lugar, sin fechas ni signos).
- Las mismas reglas legales de arriba.

Texto para grupos de Facebook ("grupos"):
- Un texto aparte para acompañar la publicación cuando se comparte en grupos de Facebook: entre 35 y 40 palabras exactas, en un solo párrafo.
- Cuenta la noticia con otras palabras: no repitas oraciones ni frases del pie ni del título (los grupos bloquean el texto repetido). Mismos hechos, otra redacción.
- Sin hashtags, sin emojis, sin enlaces, sin preguntas ni llamados a comentar, y sin mencionar a Coordenada 18.
- Las mismas reglas legales de arriba.

Responde solo con JSON con esta forma:
{"categoria": "...", "titulo": "...", "alerta": false, "urgente": false, "pie": "párrafo 1\\n\\npárrafo 2", "hashtags": ["#...", "#..."], "guion": "...", "gancho": "...", "cifra": {"valor": "...", "texto": "..."}, "claves": ["..."], "fuerza": 7, "tema": "...", "busqueda_video": "...", "grupos": "..."}"""


def limpiar_marcas(t, titulo=True):
    """Deja solo las marcas <a>…</a> (lo que sale en amarillo), bien abiertas y cerradas.
    Gemini a veces escribe un enlace de verdad, como «Imponen <a href='prisión preventiva'> a dos hombres»
    (con la frase dentro del enlace y sin cerrarlo); eso salía tal cual en la imagen y en el texto."""
    t = html.unescape(str(t or ""))
    # <a href="…">frase</a> → <a>frase</a>
    t = re.sub(r"<\s*a\b[^>]*>((?:(?!<\s*a\b).)*?)<\s*/\s*a\s*>", r"<a>\1</a>", t, flags=re.I | re.S)
    # <a href='frase'> sin cerrar → <a>frase</a>
    t = re.sub(r"<\s*a\s[^>]*?=\s*[\"']([^\"']*)[\"'][^>]*>", r"<a>\1</a>", t, flags=re.I)
    out, abierta = [], False
    for p in re.split(r"(</?a>)", t, flags=re.I):
        if p.lower() == "<a>":
            if not abierta:
                out.append("<a>")
                abierta = True
        elif p.lower() == "</a>":
            if abierta:
                out.append("</a>")
                abierta = False
        else:
            p = re.sub(r"<[^>]*>", "", p)  # cualquier otra etiqueta
            out.append(p.replace("<", "").replace(">", "") if titulo else p)
    if abierta:
        out.append("</a>")
    t = re.sub(r"<a>(\s*)</a>", r"\1", "".join(out))
    return " ".join(t.split()) if titulo else t


def sin_marcas(t):
    """Texto sin ninguna marca ni etiqueta (para el pie y lo que se copia)."""
    return re.sub(r"</?a>", "", limpiar_marcas(t, titulo=False), flags=re.I)


def redactar(noticia, articulos):
    fuentes = []
    for a in articulos:
        fuentes.append(f"### {a['medio']}: {a['titulo']}\n{a['texto'] or a['resumen']}")
    otros = [g for g in noticia["grupo"] if g["link"] not in {a["link"] for a in articulos}]
    if otros:
        fuentes.append("### Otros titulares sobre el mismo hecho:\n" +
                       "\n".join(f"- {g['medio']}: {g['titulo']}" for g in otros))
    prompt = (f"Hora actual en RD: {ahora_rd().strftime('%d/%m/%Y %I:%M %p')}.\n"
              f"Categoría sugerida: {noticia['categoria']}.\n\nFuentes:\n\n" + "\n\n".join(fuentes))
    d = como_objeto(gemini(prompt, sistema=SISTEMA_REDACCION, temperatura=0.5))

    categoria = str(d.get("categoria", noticia["categoria"])).upper()
    if categoria not in ("NACIONALES", "INTERNACIONALES"):
        categoria = "NACIONALES"
    titulo = limpiar_marcas(d.get("titulo", ""))
    if "<a>" not in titulo.lower():
        palabras = titulo.split()
        titulo = "<a>" + " ".join(palabras[:3]) + "</a> " + " ".join(palabras[3:])
    pie = str(d.get("pie", "")).strip()
    pie = "\n".join(l for l in pie.splitlines() if "ENCUESTA" not in l.upper() and not l.strip().startswith("📊"))
    pie = re.sub(r"\n{3,}", "\n\n", pie).strip()
    etiquetas = ["#Coordenada18Noticias"]
    for h in d.get("hashtags", []):
        h = "#" + re.sub(r"[^0-9A-Za-z]", "", sin_tildes(str(h)))
        if len(h) > 2 and h.lower() not in {e.lower() for e in etiquetas}:
            etiquetas.append(h)
    alerta = bool(d.get("alerta"))
    guion = limpiar_guion(str(d.get("guion", "")), pie)
    gancho = " ".join(re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF#]", "", str(d.get("gancho") or "")).split())
    if not gancho or len(gancho) > 30:
        gancho = " ".join(re.sub(r"</?a>", "", titulo, flags=re.I).split()[:4])
    cifra = d.get("cifra") if isinstance(d.get("cifra"), dict) else None
    if cifra and str(cifra.get("valor", "")).strip() and len(str(cifra["valor"])) <= 12:
        cifra = {"valor": str(cifra["valor"]).strip(), "texto": " ".join(str(cifra.get("texto", "")).split()[:5])}
    else:
        cifra = None
    claves = [str(c).strip() for c in (d.get("claves") or []) if str(c).strip()][:3]
    try:
        fuerza = max(1, min(10, int(d.get("fuerza", 5))))
    except (TypeError, ValueError):
        fuerza = 5
    tema = sin_tildes(str(d.get("tema") or "otro").strip().lower()).replace(" ", "_")
    busqueda_video = " ".join(re.sub(r"[^\w\s]", " ", str(d.get("busqueda_video") or "")).split()[:6])
    pie_limpio = sin_marcas(pie)
    grupos = texto_para_grupos(str(d.get("grupos") or ""), pie_limpio, re.sub(r"</?a>", "", titulo, flags=re.I))
    return {
        "grupos": grupos,
        "guion": guion,
        "gancho": gancho,
        "cifra": cifra,
        "claves": claves,
        "fuerza": fuerza,
        "tema": tema,
        "busqueda_video": busqueda_video,
        "categoria": categoria,
        "titulo": titulo,
        "titulo_limpio": re.sub(r"</?a>", "", titulo, flags=re.I).strip(),
        "alerta": alerta,
        "urgente": alerta and bool(d.get("urgente")),
        # las marcas <a> son para resaltar el título en amarillo; si Gemini las pone en el texto, se quitan
        "pie": ajustar_pie(pie_limpio,
                           " ".join(etiquetas[:5])),  # Instagram ya no deja más de 5 hashtags
    }


# ----------------------------------------------------------------------------- texto para grupos de Facebook
#
# Hay grupos que bloquean solas las publicaciones compartidas con menos de 35 palabras, y no deja
# repetir el texto de la noticia tal cual. Cada noticia trae aparte un texto de 35 a 40 palabras,
# con otra redacción, para pegarlo al compartir.

GRUPOS_MIN, GRUPOS_MAX = 35, 40


def contar_palabras(texto):
    return len(re.findall(r"[0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+(?:[.,'’-][0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+)*", texto))


def _repite_frases(texto, pie, titulo, n=6):
    """True si el texto copia 6 palabras seguidas del pie o del título."""
    def trozos(t):
        p = sin_tildes(t.lower())
        p = re.findall(r"\w+", p)
        return {" ".join(p[i:i + n]) for i in range(len(p) - n + 1)}
    return bool(trozos(texto) & (trozos(pie) | trozos(titulo)))


def _limpiar_grupos(t):
    t = re.sub(r"</?[a-zA-Z][^>]*>", "", t)
    t = re.sub(r"#\w+|https?://\S+|[\U0001F300-\U0001FAFF\u2600-\u27BF]", "", t)
    return " ".join(t.split()).strip()


def texto_para_grupos(propuesta, pie, titulo):
    """Deja el texto entre 35 y 40 palabras y sin frases copiadas del pie; si no cumple, se lo pide de nuevo a Gemini."""
    texto = _limpiar_grupos(propuesta)
    for intento in range(3):
        n = contar_palabras(texto)
        if GRUPOS_MIN <= n <= GRUPOS_MAX and not _repite_frases(texto, pie, titulo):
            return texto
        try:
            d = como_objeto(gemini(
                f"Noticia:\n{titulo}\n\n{pie}\n\n"
                + (f"Este texto no sirve ({n} palabras"
                   + (", y copia frases de la noticia" if texto and _repite_frases(texto, pie, titulo) else "")
                   + f"):\n{texto}\n\n" if texto else "")
                + f"Escribe un texto de entre {GRUPOS_MIN} y {GRUPOS_MAX} palabras (cuéntalas) para compartir esta "
                  "noticia en grupos de Facebook. Un solo párrafo, con otras palabras: no repitas frases del título ni "
                  "del texto de la noticia. Mismos hechos, tono neutral de noticiero, presunción de inocencia. Sin "
                  "hashtags, sin emojis, sin enlaces, sin preguntas ni llamados a comentar. "
                  'Responde solo con JSON: {"grupos": "..."}',
                temperatura=0.7, rapido=True))
            texto = _limpiar_grupos(str(d.get("grupos") or ""))
        except Exception as e:  # noqa: BLE001
            log(f"  texto para grupos: {e}")
            break
    if contar_palabras(texto) > GRUPOS_MAX:  # se corta al final de una oración o de una coma, sin bajar de 35
        trozos, corto = re.split(r"(?<=[.!?,;])\s+", texto), ""
        for tr in trozos:
            if contar_palabras((corto + " " + tr).strip()) > GRUPOS_MAX:
                break
            corto = (corto + " " + tr).strip()
        if contar_palabras(corto) >= GRUPOS_MIN:
            texto = corto.rstrip(",;") + ("" if corto.endswith((".", "!", "?")) else ".")
    return texto if contar_palabras(texto) >= 20 else ""


def enviar_texto_grupos(cid, nota, responder_a=None):
    """Manda el texto para grupos en su propio mensaje, en bloque para copiarlo de un toque."""
    t = nota.get("grupos") or ""
    if not t:
        return
    datos = {"chat_id": cid, "parse_mode": "HTML", "disable_web_page_preview": True,
             "text": f"👥 Texto para grupos de Facebook ({contar_palabras(t)} palabras):\n<code>{html.escape(t)}</code>"}
    if responder_a:
        datos["reply_to_message_id"] = responder_a
    try:
        tg("sendMessage", data=datos)
    except Exception as e:  # noqa: BLE001
        log(f"  no se pudo mandar el texto para grupos: {e}")


LIMITE_PIE = 1024  # Telegram no acepta más en el texto de una foto o un video


def ajustar_pie(cuerpo, etiquetas):
    """Une el texto y los hashtags sin pasar el límite: quita párrafos del final o corta en una oración."""
    parrafos = [x.strip() for x in cuerpo.split("\n\n") if x.strip()]
    def unir(ps):
        return "\n\n".join(ps + [etiquetas])
    while len(parrafos) > 1 and len(unir(parrafos)) > LIMITE_PIE:
        parrafos.pop()
    if len(unir(parrafos)) > LIMITE_PIE:
        espacio = LIMITE_PIE - len(etiquetas) - 2
        oraciones, recorte = re.split(r"(?<=[.!?])\s+", parrafos[0]), ""
        for o in oraciones:
            if len((recorte + " " + o).strip()) > espacio:
                break
            recorte = (recorte + " " + o).strip()
        parrafos = [recorte or parrafos[0][:espacio]]
    return unir(parrafos)



def limpiar_guion(guion, pie):
    """Deja el guion listo para leer en voz alta; si Gemini no lo dio, lo arma con el pie."""
    g = " ".join(guion.split())
    if len(g.split()) < 25:  # sin guion útil: se toman las primeras oraciones del pie
        texto = re.sub(r"#\w+", "", pie)
        oraciones, g = re.split(r"(?<=[.!?])\s+", " ".join(texto.split())), ""
        for o in oraciones:
            if len((g + " " + o).split()) > 50:
                break
            g = (g + " " + o).strip()
    def moneda(nombre):
        return lambda m: f"{m.group(1)}{' de' if m.group(1).endswith('millones') else ''} {nombre}"
    g = re.sub(r"RD\$\s?([\d.,]+(?:\s(?:mil millones|millones|mil))?)", moneda("pesos"), g)
    g = re.sub(r"US\$\s?([\d.,]+(?:\s(?:mil millones|millones|mil))?)", moneda("dólares"), g)
    g = re.sub(r"RD\$\s?|US\$\s?", "", g)
    g = g.replace("%", " por ciento").replace("#", "")
    g = re.sub(r"(\d)[.,]00\b", r"\1", g)  # «4.00 pesos» se lee «4 pesos»
    g = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", "", g)
    g = " ".join(g.split())
    g = re.sub(r"\s*Sigue a Coordenada 18 Noticias\.?$", "", g, flags=re.I)
    return g


# ----------------------------------------------------------------------------- Telegram

def tg(metodo, timeout=60, **kw):
    """Llama a Telegram. Si la conexión se corta, prueba otra vez (hasta 4): un corte de un segundo tumbaba la
    ronda entera y la noticia se quedaba sin publicar (5 veces del 17 al 23/12/2026 entre los dos bots)."""
    token = os.environ["TELEGRAM_TOKEN"]
    error = None
    for intento in range(4):
        if intento:
            time.sleep(4 * intento)
        for archivo in (kw.get("files") or {}).values():  # el archivo se manda otra vez desde el principio
            f = archivo[1] if isinstance(archivo, (tuple, list)) else archivo
            if hasattr(f, "seek"):
                f.seek(0)
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/{metodo}", timeout=timeout, **kw)
            datos = r.json()
        except (requests.RequestException, ValueError) as e:
            error = RuntimeError(f"Telegram {metodo}: no contestó ({type(e).__name__})")
            log(f"  {error}; intento {intento + 1} de 4")
            continue
        if datos.get("ok"):
            return datos["result"]
        error = RuntimeError(f"Telegram {metodo}: {datos.get('description')}")
        if r.status_code == 429 or r.status_code >= 500:  # muchas seguidas o caído: se espera lo que pida
            time.sleep(min(30, int((datos.get("parameters") or {}).get("retry_after") or 0)))
            continue
        break
    raise error


def avisar(cid, texto):
    """Un aviso suelto a Telegram. Si no sale, la ronda sigue."""
    try:
        tg("sendMessage", data={"chat_id": cid, "text": texto})
    except Exception as e:  # noqa: BLE001
        log(f"  no se pudo avisar por Telegram: {str(e)[:150]}")


def chat_id():
    if os.getenv("TELEGRAM_CHAT_ID", "").strip():
        return os.environ["TELEGRAM_CHAT_ID"].strip()
    try:
        with open(CHAT_FILE, encoding="utf-8") as f:
            guardado = f.read().strip()
            if guardado:
                return guardado
    except FileNotFoundError:
        pass
    for upd in reversed(tg("getUpdates")):
        msg = upd.get("message") or upd.get("channel_post")
        if msg:
            cid = str(msg["chat"]["id"])
            os.makedirs(ESTADO, exist_ok=True)
            with open(CHAT_FILE, "w", encoding="utf-8") as f:
                f.write(cid)
            return cid
    raise RuntimeError("No encuentro tu chat de Telegram. Abre TU bot (no BotFather) con el enlace t.me/… "
                       "que te dio BotFather, escríbele /start y vuelve a correr la ronda.")


LEIDOS_RONDA = {}  # artículos ya leídos en la ronda (por enlace), para no leerlos dos veces


def leer_noticia(noticia):
    """Los artículos de una noticia (hasta 4 medios), leídos una sola vez por ronda."""
    directos = [g for g in noticia["grupo"] if g["directo"]][:4]
    faltan = [g["link"] for g in directos if g["link"] not in LEIDOS_RONDA]
    if faltan:
        with ThreadPoolExecutor(max_workers=4) as ex:
            for url, art in zip(faltan, ex.map(leer_articulo, faltan)):
                LEIDOS_RONDA[url] = art
    return [{**g, **LEIDOS_RONDA[g["link"]]} for g in directos]


def articulos_vigentes(noticia):
    """Los artículos de la noticia, sin los viejos. Las sacadas de una portada no traen hora: si el artículo dice
    que es de anteayer o antes, no sirve. Si sin los viejos ya no sale en 2 medios, devuelve []."""
    articulos, hoy = leer_noticia(noticia), ahora_rd().date()
    viejos = [a for a in articulos if not a["fecha"] and a.get("publicada") and (hoy - a["publicada"]).days > 1]
    if not viejos:
        return articulos
    for a in viejos:
        log(f"    {a['medio']}: es del {a['publicada'].strftime('%d/%m')}, muy vieja, no se usa")
    links = {a["link"] for a in viejos}
    if len({g["medio"].lower() for g in noticia["grupo"] if g["link"] not in links}) < 2:
        return []
    return [a for a in articulos if a["link"] not in links]


def redes_del_reel(carril):
    return {"global": {"facebook"}, "dominicano": {"instagram"}}.get(carril, {"facebook", "instagram"})


# ----------------------------------------------------------------------------- los reels de la ronda
#
# Cómo se escoge (28/12/2026). Antes el reel salía de la noticia que trajera video, fuera cual fuera, y si ninguna
# traía, se probaban las fotos de UNA sola noticia. Resultado de la semana del 21 al 27/12: 17 rondas sin reel por
# falta de fotos de esa única noticia, y 41 temas dominicanos de 8/10 o más que se quedaron en imagen.
# Ahora:
#   1. Cada ronda hace hasta dos reels: el de RD (Instagram y TikTok) y el de Facebook.
#   2. Se trabaja con las noticias más fuertes (la de más nota y las que estén a un punto). Entre ellas se busca
#      video real, porque rinde más: con nota de 9 o 10, 4,145 vistas en Instagram contra 1,378 de las de fotos.
#   3. Si ninguna de las fuertes tiene video, sale el reel de fotos de la más fuerte que tenga 3 buenas; si a la
#      primera no le alcanzan, se prueba con la segunda, y así.
#   4. Solo si las fuertes no dan para reel se pasa a las demás.

REELS_NOTAS = {}   # notas redactadas para los reels de la ronda, para no pedirlas dos veces


def _nota_de_reel(noticia, articulos):
    k = tuple(sorted(g["link"] for g in noticia["grupo"]))
    if k not in REELS_NOTAS:
        REELS_NOTAS[k] = redactar(noticia, articulos)
    return dict(REELS_NOTAS[k])


def toca_reel(carril, historial, sin_espera=False):
    """¿Se puede hacer ahora un reel de este carril? Devuelve (sí o no, motivo).
    sin_espera: no importa que el último de esa red haya salido hace poco."""
    if REEL_MUESTRA:
        return True, ""
    if not REELS:
        return False, "los reels están apagados"
    red = "ig_reel" if carril == "dominicano" else "fb_reel"
    ahora, hoy = dt.datetime.now(dt.timezone.utc), ahora_rd().date()
    fechas = [(dt.datetime.fromisoformat(h["fecha"]), h) for h in historial if h.get("reel")]
    del_dia = [(f, h) for f, h in fechas if f.astimezone(RD).date() == hoy]
    if len(del_dia) >= REELS_MAX_DIA:
        return False, f"ya salieron {len(del_dia)} hoy"
    en_red = [f for f, h in del_dia if h.get(red)]
    if len(en_red) >= REELS_CARRIL_MAX_DIA:
        return False, f"ya salieron {len(en_red)} hoy en esta red"
    if en_red and not sin_espera and ahora - max(en_red) < dt.timedelta(minutes=REEL_MIN_ENTRE):
        return False, "el último de esta red salió hace poco"
    return True, ""


def ya_tuvo_reel(noticia, historial):
    """Una noticia que ya salió en reel no vuelve a salir en reel, aunque venga de otros artículos."""
    enlaces = {g["link"] for g in noticia["grupo"]}
    p = _palabras_clave(noticia["tema"] + " " + " ".join(g["titulo"] for g in noticia["grupo"][:2]))
    hace2d = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)
    for h in historial:
        if not h.get("reel"):
            continue
        if enlaces & set(h.get("urls", [])):
            return True
        if dt.datetime.fromisoformat(h["fecha"]) > hace2d:
            if mismo_tema(p, _palabras_clave(h.get("tema", "") + " " + h.get("titulo", ""))):
                return True
    return False


def pool_del_reel(candidatas, carril, historial):
    """Las noticias que dan para reel en este carril, de la más fuerte a la menos. En Facebook van primero las de
    Haití, El Salvador y Bukele (lo que da seguidores allá)."""
    pool = []
    for c in candidatas:
        if c.get("viral", 5) < REEL_VIRAL_MIN or c.get("solo_historia") or c.get("carril") not in (carril, "ambos"):
            continue
        c["tema_fb"] = es_tema_fb(c["tema"] + " " + " ".join(g["titulo"] for g in c["grupo"][:3]))
        if ya_tuvo_reel(c, historial):
            log(f"  {c['tema'][:80]}: ya salió en reel, no se repite")
            continue
        pool.append(c)
    return sorted(pool, key=lambda c: (carril == "global" and not c["tema_fb"], -c.get("viral", 5)))


def separar_fuertes(pool, carril):
    """Las más fuertes (la de más nota y las que estén a un punto) y las demás."""
    if not pool:
        return [], []
    tope = max(c.get("viral", 5) for c in pool)
    fuertes = [c for c in pool if c.get("viral", 5) >= tope - 1 or (carril == "global" and c.get("tema_fb"))]
    return fuertes, [c for c in pool if c not in fuertes]


def _videos_por_noticia(candidatas):
    """{posición: [(red, enlace), …]} con los videos que traen las noticias y se pueden bajar."""
    bajables = {"X", "Facebook", "TikTok"} | ({"YouTube"} if os.getenv("YT_COOKIES") else set()) \
        | ({"Instagram"} if os.getenv("IG_COOKIES") else set())
    # un video que sale en las páginas de varias noticias distintas es de la barra lateral del medio
    veces = {}
    for c in candidatas:
        for v in {v for a in leer_noticia(c) for v in a.get("videos", [])}:
            veces[v] = veces.get(v, 0) + 1

    def de_la_cuenta_del_medio(v, medio):
        """Un tuit o video de la propia cuenta del medio (barra lateral), no de la noticia."""
        m = re.search(r"(?:x\.com/|tiktok\.com/@|facebook\.com/)([\w.]+)", v[1])
        cuenta = re.sub(r"[^a-z0-9]", "", (m.group(1) if m else "").lower())
        nombre = re.sub(r"[^a-z0-9]", "", sin_tildes(medio.lower()))
        return len(cuenta) >= 4 and len(nombre) >= 4 and (nombre in cuenta or cuenta in nombre)

    out = {}
    for i, c in enumerate(candidatas):
        articulos = leer_noticia(c)
        todos = list(dict.fromkeys(v for a in articulos for v in a.get("videos", [])
                                   if veces.get(v, 0) < 2 and not de_la_cuenta_del_medio(v, a["medio"])))
        out[i] = ([v for v in todos if v[0] in bajables]
                  + [(f"{a['medio']} (página)", a["link"]) for a in articulos if a.get("reproductor")])
        if todos or out[i]:
            redes = sorted({r if r in bajables else f"{r} (no se puede bajar sin cuenta)" for r, _ in todos})
            pagina = any(a.get("reproductor") for a in articulos)
            log(f"  🎥 {c['tema'][:80]}: {', '.join(redes)}{' + reproductor en la página' if pagina else ''}")
    return out


def _reel_con_video_de(noticia, candidatos, carril, limite):
    """Busca video real de esta noticia y arma el reel. Devuelve (ruta, duración, nota) o None."""
    articulos = articulos_vigentes(noticia)
    if not any(len(a["texto"]) >= 300 for a in articulos):
        return None
    log(f"\n  → {noticia['tema']}")
    try:
        nota = _nota_de_reel(noticia, articulos)
    except ErrorGemini as e:
        log(f"    no se pudo redactar: {str(e)[:150]}")
        return None
    resumen = " ".join(a["texto"][:600] for a in articulos if a["texto"])[:1500]
    ruta, dur, clip = c18_clip.reel_con_video(
        candidatos, nota["titulo_limpio"], resumen, nota["titulo"], nota["categoria"],
        os.path.join(SALIDA, f"reel_{carril}.mp4"), os.path.join(SALIDA, "video_ronda"), gemini,
        nota.get("busqueda_video", ""), noticia.get("figuras") or nota.get("claves", []), "",
        nota.get("guion", ""), nota.get("claves", []), "", bool(nota.get("alerta")),
        larga=carril == "global" and noticia.get("tema_fb", False), fin=limite)
    nota["clip"] = clip
    return (ruta, dur, nota) if ruta else None


def fotos_de_la_noticia(noticia, items, historial):
    """Todas las fotos que hay a mano de esta noticia: las de sus artículos, las de otros titulares de la ronda sobre
    lo mismo (Vladimir Jr. salió 5 rondas con 9/10 y nunca llegó a reel por tener una sola foto, con el debut
    en todos los medios) y las que el bot ya publicó de este tema."""
    articulos = leer_noticia(noticia)
    fotos = [(a["imagen"], a["medio"], a["link"]) for a in articulos if a.get("imagen")]
    fotos += [(u, a["medio"], a["link"]) for a in articulos for u in a.get("imagenes", [])]
    fotos += [(u, a["medio"], a["link"]) for a in articulos for u in a.get("imagenes_cuerpo", [])]
    p = _palabras_clave(noticia["tema"] + " " + " ".join(g["titulo"] for g in noticia["grupo"][:2]))
    propias = {g["link"] for g in noticia["grupo"]}

    def parecido(texto):
        r = _palabras_clave(texto)
        comunes = len(p & r)
        return comunes if comunes >= 2 and comunes / max(1, min(len(p), len(r))) >= 0.3 else 0
    hermanas = sorted((i for i in items if i["directo"] and i["link"] not in propias and parecido(i["titulo"])),
                      key=lambda i: -parecido(i["titulo"]))[:4]
    if hermanas:
        for a in leer_noticia({"grupo": hermanas}):
            fotos += [(u, a["medio"], a["link"]) for u in [a.get("imagen")] + a.get("imagenes_cuerpo", [])[:4] if u]
    hace3 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)
    for h in historial:
        if h.get("foto") and dt.datetime.fromisoformat(h["fecha"]) > hace3 \
                and parecido(h.get("tema", "") + " " + h.get("titulo", "")):
            fotos.append((h["foto"], "publicada antes", (h.get("urls") or [""])[0]))
    return fotos


def _reel_de_fotos_de(noticia, items, historial, carril):
    """Reel con las fotos de esta noticia y la voz de Emilio. Devuelve (ruta, duración, nota) o None.
    Hacen falta REEL_FOTOS_MIN fotos distintas (con 2 repetidas se ve mal: Carlos, 6/12/2026) y por lo menos una
    del protagonista (hablaba de Yailin y solo salieron fanáticos)."""
    articulos = articulos_vigentes(noticia)
    if not any(len(a["texto"]) >= 300 for a in articulos):
        return None
    candidatas = fotos_de_la_noticia(noticia, items, historial)
    distintas = len({f[0] for f in candidatas})
    log(f"\n  📷 {noticia['tema']}: {distintas} foto(s) para revisar")
    if distintas < REEL_FOTOS_MIN:
        return None
    buenas = reunir_fotos(candidatas, noticia["grupo"][0]["titulo"], maximo=REEL_FOTOS_MIN + 2)
    if len(buenas) < REEL_FOTOS_MIN:
        log(f"    solo {len(buenas)} foto(s) buena(s) (hacen falta {REEL_FOTOS_MIN})")
        return None
    if not any(f["protagonista"] for f in buenas):
        log("    ninguna foto muestra al protagonista de la noticia")
        return None
    buenas.sort(key=lambda f: not f["protagonista"])  # que empiece con el protagonista
    try:
        nota = _nota_de_reel(noticia, articulos)
    except ErrorGemini as e:
        log(f"    no se pudo redactar: {str(e)[:150]}")
        return None
    motivos = (nota.get("clip") or {}).get("motivos") or ["ninguna de las noticias fuertes trajo un video que sirva"]
    ruta, dur = c18_clip.reel_de_fotos([(f["img"], f["fx"], f["fy"]) for f in buenas], nota,
                                       os.path.join(SALIDA, f"reel_{carril}.mp4"),
                                       os.path.join(SALIDA, "fotos_ronda"), bool(nota.get("alerta")))
    nota["clip"] = {"motivos": motivos}
    return ruta, dur, nota


def reel_del_carril(carril, candidatas, items, historial, cid, limite):
    """Hace y publica el reel de un carril. Devuelve True si salió."""
    red = "Facebook" if carril == "global" else "Instagram y TikTok"
    pool = pool_del_reel(candidatas, carril, historial)[:10]
    log(f"\n🎬 Reel para {red}: {len(pool)} noticia(s) con {REEL_VIRAL_MIN}/10 o más")
    if not pool:
        return False
    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(leer_noticia, pool))
    videos = _videos_por_noticia(pool)
    # las fotos (revisarlas y armar el reel) necesitan unos 4 minutos: la búsqueda de video no se los puede comer
    limite_video = limite - 4 * 60
    con_fotos = os.getenv("REEL_FOTOS", "").strip().lower() not in ("no", "0", "false", "apagado")
    intentos = 0
    for grupo in separar_fuertes(pool, carril):
        # 1) video real; entre las de igual nota, primero las que ya lo traen
        for c in sorted(grupo, key=lambda c: (pool.index(c) if carril == "global" and c["tema_fb"] else 99,
                                              -c.get("viral", 5), not videos[pool.index(c)])):
            if intentos >= REEL_INTENTOS or time.time() > limite_video:
                break
            intentos += 1
            try:
                hecho = _reel_con_video_de(c, videos[pool.index(c)], carril, limite_video)
            except Exception as e:  # noqa: BLE001  (una noticia con problemas no deja sin reel a las demás)
                log(f"    esta noticia falló ({type(e).__name__}: {str(e)[:150]}); se prueba con otra")
                continue
            if hecho:
                publicar_reel_de_la_ronda(*hecho, c, historial, cid, carril)
                return True
        # 2) fotos: la más fuerte que tenga 3 buenas
        for c in grupo if con_fotos else []:
            if time.time() > limite - 2 * 60:
                log("  se acabó el tiempo de este reel")
                return False
            try:
                hecho = _reel_de_fotos_de(c, items, historial, carril)
            except Exception as e:  # noqa: BLE001
                log(f"    el reel de fotos falló ({str(e)[:200]})")
                continue
            if hecho:
                publicar_reel_de_la_ronda(*hecho, c, historial, cid, carril)
                return True
    log(f"  ninguna noticia dio para reel de {red} en esta ronda")
    return False


def reels_de_la_ronda(candidatas, items, historial, cid, inicio):
    """Hasta dos reels por ronda: primero el de RD (Instagram y TikTok) y después el de Facebook."""
    fin = inicio + FIN_REELS
    REELS_NOTAS.clear()
    for n, carril in enumerate(("dominicano", "global")):
        queda = fin - time.time()
        if queda < 5 * 60:
            log("\nSe acabó el tiempo de la ronda para más reels.")
            break
        # si el de RD salió también en Facebook, el segundo solo se hace si hay algo de Haití o El Salvador
        estrella = carril == "global" and any(c["carril"] in ("global", "ambos") and es_tema_fb(c["tema"])
                                              for c in candidatas)
        hacer, motivo = toca_reel(carril, historial, sin_espera=estrella)
        if not hacer:
            log(f"\nSin reel para {'Facebook' if carril == 'global' else 'Instagram y TikTok'}: {motivo}")
            continue
        limite = time.time() + (queda * 0.5 if n == 0 else queda)  # el primero le deja tiempo al segundo
        FIN_GEMINI[0] = limite
        try:
            reel_del_carril(carril, candidatas, items, historial, cid, limite)
        except Exception as e:  # noqa: BLE001
            log(f"\nEl reel falló: {str(e)[:300]}")
            traceback.print_exc()
        finally:
            FIN_GEMINI[0] = None


def publicar_reel_de_la_ronda(ruta, dur, nota, noticia, historial, cid, carril="ambos"):
    """Manda el reel a Telegram y lo publica en la red de su carril (salvo en las muestras):
    global → Facebook, dominicano → Instagram y TikTok, ambos → las tres."""
    # Cierre «SÍGUENOS» al final de cada reel: el 98 % de las vistas son de gente que no sigue la página
    # (Asistente de Meta, 6/12/2026), y el cierre la invita a seguir. SIGUENOS=no lo apaga.
    if os.getenv("SIGUENOS", "").strip().lower() not in ("no", "0", "false", "apagado"):
        ruta, extra = c18_clip.agregar_siguenos(ruta)
        dur += extra
    carril_noticia = noticia.get("carril", "ambos")
    redes = redes_del_reel(carril_noticia)  # global → Facebook, dominicano → Instagram y TikTok, ambos → todas
    if REEL_MUESTRA:  # hoja con un cuadro cada 2.5 s, para revisar la muestra sin abrir Telegram
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", ruta, "-vf",
                        "fps=1/2.5,scale=216:-2,tile=6x3:padding=6:color=white", "-frames:v", "1",
                        os.path.join(SALIDA, f"hoja_{carril}.jpg")], check=False, timeout=120)
        with open(os.path.join(SALIDA, f"noticia_{carril}.txt"), "w", encoding="utf-8") as f:
            f.write(nota["titulo_limpio"] + "\n\n" + nota["pie"] + aviso_video(nota) + "\n")
    mensaje = None  # si Telegram falla, el reel se publica igual
    try:
        with open(ruta, "rb") as f:
            mensaje = tg("sendVideo", data={"chat_id": cid, "caption": nota["pie"][:1000], "supports_streaming": "true",
                                            "width": 1080, "height": 1350, "duration": int(dur)},
                         files={"video": ("coordenada18.mp4", f, "video/mp4")}, timeout=300)["message_id"]
    except Exception as e:  # noqa: BLE001
        log(f"  no se pudo mandar el reel a Telegram ({str(e)[:150]}); se publica igual")
    if REEL_MUESTRA:
        _responder(cid, mensaje, "🎬 Reel de muestra: no se publicó nada.\n"
                   f"Se habría publicado en: {' y '.join(sorted(redes | ({'tiktok'} if 'instagram' in redes else set()))).title()} "
                   f"(carril {carril_noticia}, {noticia.get('viral', '?')}/10: {noticia.get('porque', '')})"
                   + aviso_video(nota))
        enviar_texto_grupos(cid, nota, mensaje)
        return
    lineas, info = [], {}
    if meta_activo() and not APROBAR:
        with open(ruta, "rb") as f:
            video = f.read()
        hace24 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)
        if "facebook" in redes and sum(
                1 for h in historial if h.get("fb_reel") and dt.datetime.fromisoformat(h["fecha"]) > hace24) \
                < LIMITE_REELS_FB - 1:
            try:
                lineas.append(f"🎬 Reel en Facebook: {publicar_facebook_reel(video, nota['pie'], c18_reel.ruta_portada(ruta))}")
                info["fb_reel"] = True
            except Exception as e:  # noqa: BLE001
                log(f"  reel en Facebook falló: {e}")
                lineas.append(f"⚠️ Reel en Facebook no salió: {str(e)[:250]}")
        if "instagram" in redes and cupo_instagram() > 0:
            try:
                lineas.append(f"🎬 Reel en Instagram: {publicar_instagram_reel(video, nota['pie'])}")
                info["ig_reel"] = True
            except Exception as e:  # noqa: BLE001
                log(f"  reel en Instagram falló: {e}")
                lineas.append(f"⚠️ Reel en Instagram no salió: {str(e)[:250]}")
        # Los reels del carril dominicano (los de Instagram) también van a TikTok
        if "instagram" in redes and tiktok_activo():
            if tiktoks_24h(historial) < LIMITE_TIKTOK:
                try:
                    lineas.append(f"🎵 Reel en TikTok: "
                                  f"{publicar_tiktok(video, nota['pie'], nota.get('titulo_limpio'), video=True)}")
                    info["tiktok_reel"] = True
                except Exception as e:  # noqa: BLE001
                    log(f"  reel en TikTok falló: {e}")
                    lineas.append(f"⚠️ Reel en TikTok no salió: {str(e)[:250]}")
            else:
                lineas.append(f"⏸️ Reel en TikTok: ya salieron {LIMITE_TIKTOK} en 24 horas, que es lo más que deja.")
    _responder(cid, mensaje, "\n".join(lineas) + aviso_video(nota))
    enviar_texto_grupos(cid, nota, mensaje)
    if meta_activo() and not APROBAR and not info:
        log(f"  ✘ el reel no salió en ninguna red: {nota['titulo_limpio']}")
        return
    historial.append({
        "reel": True, **info,
        "fecha": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "tema": noticia["tema"], "titulo": nota["titulo_limpio"],
        "urls": [g["link"] for g in noticia["grupo"] if g["directo"]],
        "figuras": noticia.get("figuras", []), "video": (nota.get("clip") or {}).get("url"),
        "carril_reel": carril, "carril": carril_noticia, "viral": noticia.get("viral"), "tipo": noticia.get("tipo"),
    })
    guardar_historial(historial)
    log(f"  ✔ reel publicado ({', '.join(sorted(redes))}): {nota['titulo_limpio']}")


def aviso_video(nota):
    """De dónde salió el video del reel (para revisarlo), o por qué salió el de fotos."""
    c = nota.get("clip")
    if c is None:
        return ""
    if c.get("url"):
        return "\n\n" + "\n".join([f"🎥 Reel con video real de {c['red']}: {c['url']}", c.get("pronostico", "")]
                                    + [f"• {r}" for r in c.get("razones", [])])
    motivos = c.get("motivos") or ["no había videos de la noticia"]
    return "\n\n📷 Reel de fotos (no encontré un video que sirva):\n" + "\n".join(f"• {m}" for m in motivos[:4])


def enlaces_video(nota):
    """Para los temas que mejor le funcionan a la cuenta: enlaces que abren la búsqueda de videos del hecho."""
    q = nota.get("busqueda_video", "")
    if not q or nota.get("tema") not in TEMAS_BUENOS | {"politica_conflicto"}:
        return ""
    sitios = [("TikTok", f"https://www.tiktok.com/search/video?q={quote_plus(q)}"),
              ("X", f"https://x.com/search?q={quote_plus(q + ' filter:videos')}&f=live"),
              ("YouTube", f"https://www.youtube.com/results?search_query={quote_plus(q)}&sp=EgIIAg%253D%253D"),
              ("Facebook", f"https://www.facebook.com/search/videos/?q={quote_plus(q)}")]
    botones = " · ".join(f'<a href="{html.escape(u, quote=True)}">{s}</a>' for s, u in sitios)
    return ("\n\n🎥 Este tema pega en video. Busca uno: " + botones +
            "\nSi encuentras uno bueno, mándale el enlace al bot editor de reels.")


def enviar(cid, nota, n, ruta_img, ruta_video=None, dur=0):
    """Manda la imagen y el reel, cada uno con el texto como pie y (si Meta está listo) con sus botones.

    Como cada botón está pegado a su propia imagen o video, el bot ya sabe qué publicar y con qué
    texto, sin depender de archivos guardados. Al final manda el título para copiarlo.
    """
    botones = meta_activo() and APROBAR
    enviados = []
    with open(ruta_img, "rb") as f:
        datos = {"chat_id": cid, "caption": nota["pie"]}
        if botones:
            datos["reply_markup"] = _botones("🖼️ Imagen")
        enviados.append(tg("sendPhoto", data=datos, files={"photo": ("coordenada18.jpg", f, "image/jpeg")}))
    if ruta_video:
        with open(ruta_video, "rb") as f:
            datos = {"chat_id": cid, "caption": nota["pie"], "supports_streaming": "true",
                     "width": 1080, "height": 1920, "duration": int(dur)}
            if botones:
                datos["reply_markup"] = _botones("🎬 Reel")
            enviados.append(tg("sendVideo", data=datos, files={"video": ("coordenada18.mp4", f, "video/mp4")},
                               timeout=300))
    tg("sendMessage", data={"chat_id": cid, "parse_mode": "HTML", "disable_web_page_preview": True,
                            "text": f"🗞️ Noticia {n} · {nota['categoria']}\n<code>{html.escape(nota['titulo_limpio'])}</code>"
                                    + enlaces_video(nota)})
    enviar_texto_grupos(cid, nota)
    if botones:
        pendientes = _leer_json(PENDIENTES, [])
        ahora = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        pendientes += [{"msg_id": m["message_id"], "fecha": ahora} for m in enviados]
        _guardar_json(PENDIENTES, pendientes)
    return enviados


# ----------------------------------------------------------------------------- publicación con aprobación (Meta)
#
# Cada noticia llega a Telegram con botones. Al principio de cada ronda el bot lee qué botón
# tocaste y publica en la página de Facebook y en Instagram con la API oficial de Meta.

PENDIENTES = os.path.join(ESTADO, "pendientes.json")
GRAPH = "https://graph.facebook.com/v27.0"
HORAS_VENCE = 12  # si no la apruebas en este tiempo, se le quitan los botones
HORAS_VIEJA = 24  # una noticia con más de 24 horas ya no se publica aunque la apruebes
META_PAGE_ID = os.getenv("META_PAGE_ID", "").strip() or "1298846173302318"   # Coordenada 18 Noticias
META_IG_ID = os.getenv("META_IG_ID", "").strip() or "17841472866386352"      # @coordenada18
# Por defecto publica solo (sin aprobación). Con APROBAR=true vuelve a mandar botones para aprobar.
APROBAR = os.getenv("APROBAR", "").strip().lower() == "true"
LIMITE_IG = 50        # Instagram: publicaciones por API cada 24 horas
LIMITE_REELS_FB = 30  # Facebook: reels por API cada 24 horas


def meta_activo():
    return bool(os.getenv("META_PAGE_TOKEN", "").strip())


def _leer_json(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return defecto


def _guardar_json(ruta, datos):
    os.makedirs(ESTADO, exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)


def _botones(que="Publicar"):
    return json.dumps({"inline_keyboard": [
        [{"text": f"✅ {que}: Facebook + Instagram", "callback_data": "fi"}],
        [{"text": "📘 Solo Facebook", "callback_data": "f"},
         {"text": "❌ Descartar", "callback_data": "d"}],
    ]})


class CorteMeta(RuntimeError):
    """Se cortó la conexión con Meta: no se sabe si lo último que se mandó llegó o no."""


def graph(metodo, ruta, params=None, files=None, token=None):
    p = dict(params or {})
    p["access_token"] = (token or os.environ["META_PAGE_TOKEN"]).strip()
    # las consultas se repiten si se corta la conexión; las publicaciones no, para no publicar doble
    for intento in range(3 if metodo == "GET" else 1):
        if intento:
            time.sleep(5)
        try:
            if metodo == "GET":
                r = requests.get(f"{GRAPH}/{ruta}", params=p, timeout=60)
            else:
                r = requests.post(f"{GRAPH}/{ruta}", data=p, files=files, timeout=180)
            break
        except requests.RequestException as e:
            corte = type(e).__name__
    else:
        raise CorteMeta(f"Meta no contestó ({corte})")
    try:
        datos = r.json()
    except ValueError:
        raise RuntimeError(f"Meta respondió HTTP {r.status_code}") from None
    if isinstance(datos, dict) and "error" in datos:
        e = datos["error"]
        raise RuntimeError(f"Meta: {e.get('message')} (código {e.get('code')})")
    return datos


def bajar_de_telegram(file_id):
    info = tg("getFile", data={"file_id": file_id})
    token = os.environ["TELEGRAM_TOKEN"]
    r = requests.get(f"https://api.telegram.org/file/bot{token}/{info['file_path']}", timeout=60)
    r.raise_for_status()
    return r.content


# Like de la página apenas se publica: así ninguna publicación sale con 0 reacciones (prueba social).
# LIKE_PROPIO=no lo apaga. Instagram y TikTok no dejan dar likes por la API: para esos, Telegram
# trae botones "❤️ Dale like" que abren la publicación.
LIKE_PROPIO = os.getenv("LIKE_PROPIO", "").strip().lower() not in ("no", "0", "false", "apagado")
NOTAS_LIKE = []  # resultado de los likes, se agrega al mensaje de Telegram de la publicación


_TOKEN_LIKES = []


def token_de_likes():
    """Token con permiso para reaccionar como la página. META_STATS_TOKEN puede ser de usuario: en ese caso se
    saca de él el token de la página. Si no hay, se usa el token normal."""
    if _TOKEN_LIKES:
        return _TOKEN_LIKES[0]
    t = os.getenv("META_STATS_TOKEN", "").strip()
    out = None
    if t:
        out = t
        try:
            for c in graph("GET", "me/accounts", params={"fields": "id,access_token"}, token=t).get("data", []):
                if c.get("id") == META_PAGE_ID and c.get("access_token"):
                    out = c["access_token"]
                    break
        except Exception as e:  # noqa: BLE001
            log(f"  token de likes: {e}")
    _TOKEN_LIKES.append(out)
    return out


def dar_like_facebook(*objetos, intentos=3, pausa=10):
    """La página le da "Me gusta" a su propia publicación. Prueba con cada id (post, foto o video)."""
    if not LIKE_PROPIO:
        return False
    ultimo = None
    for n in range(intentos):
        for obj in [o for o in objetos if o]:
            try:
                # el like necesita el permiso pages_manage_engagement, que tiene META_STATS_TOKEN
                graph("POST", f"{obj}/likes", token=token_de_likes())
                log(f"  like de la página puesto ({obj})")
                NOTAS_LIKE.append("👍 La página le dio like en Facebook.")
                return True
            except Exception as e:  # noqa: BLE001
                if "already" in str(e).lower():
                    return True
                ultimo = e
        if n < intentos - 1:
            time.sleep(pausa)  # un reel recién subido puede estar procesándose todavía
    log(f"  no se pudo dar el like de la página ({ultimo})")
    NOTAS_LIKE.append(f"⚠️ El like automático de la página no salió: {str(ultimo)[:160]}")
    return False


def publicar_facebook(img, texto):
    d = graph("POST", f"{META_PAGE_ID}/photos", params={"message": texto, "published": "true"},
              files={"source": ("coordenada18.jpg", img, "image/jpeg")})
    dar_like_facebook(d.get("post_id"), d["id"])
    return d["id"], f"https://www.facebook.com/{d.get('post_id', d['id'])}"


def url_foto_facebook(foto_id):
    imgs = graph("GET", foto_id, params={"fields": "images"}).get("images", [])
    if not imgs:
        raise RuntimeError("Facebook no devolvió el enlace de la imagen")
    return max(imgs, key=lambda i: i.get("width", 0))["source"]


def _ig_publicar(cont, intentos, pausa):
    for _ in range(intentos):
        estado = graph("GET", cont, params={"fields": "status_code"}).get("status_code")
        if estado == "FINISHED":
            break
        if estado in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram no aceptó el archivo ({estado})")
        time.sleep(pausa)
    else:
        raise RuntimeError("Instagram tardó demasiado procesando el archivo")
    for n in range(4):
        try:
            media = graph("POST", f"{META_IG_ID}/media_publish", params={"creation_id": cont})["id"]
            break
        except CorteMeta:  # se cortó justo al publicar: si ya salió, no se publica otra vez
            time.sleep(10)
            if graph("GET", cont, params={"fields": "status_code"}).get("status_code") == "PUBLISHED":
                return "https://www.instagram.com/coordenada18/"
            if n == 3:
                raise
        except RuntimeError as e:  # 9007: todavía no está listo de verdad (no se publicó nada)
            if "9007" not in str(e) or n == 3:
                raise
            time.sleep(10)
    try:
        return graph("GET", media, params={"fields": "permalink"}).get("permalink") or "https://www.instagram.com/coordenada18/"
    except RuntimeError:
        return "https://www.instagram.com/coordenada18/"


def imagen_historia(ruta_img):
    """La imagen de la noticia (4:5) en formato de historia (9:16): la imagen al centro y, detrás, la misma
    imagen ampliada, desenfocada y oscurecida. Devuelve los bytes en JPG."""
    from PIL import ImageEnhance, ImageFilter
    img = Image.open(ruta_img).convert("RGB")
    W, H = 1080, 1920
    esc = max(W / img.width, H / img.height)
    fondo = img.resize((int(img.width * esc) + 1, int(img.height * esc) + 1))
    fondo = fondo.crop(((fondo.width - W) // 2, (fondo.height - H) // 2, (fondo.width - W) // 2 + W,
                        (fondo.height - H) // 2 + H)).filter(ImageFilter.GaussianBlur(40))
    fondo = ImageEnhance.Brightness(fondo).enhance(0.45)
    frente = img.resize((W, int(img.height * W / img.width)))
    fondo.paste(frente, (0, (H - frente.height) // 2))
    out = io.BytesIO()
    fondo.save(out, "JPEG", quality=92)
    return out.getvalue()


def publicar_historia_instagram(ruta_img):
    """Sube la noticia como HISTORIA de Instagram. Instagram pide la imagen por enlace: se sube primero a
    Facebook sin publicarla (no sale en la página) y se le pasa ese enlace."""
    foto = graph("POST", f"{META_PAGE_ID}/photos", params={"published": "false"},
                 files={"source": ("historia.jpg", imagen_historia(ruta_img), "image/jpeg")})["id"]
    cont = graph("POST", f"{META_IG_ID}/media", params={"image_url": url_foto_facebook(foto),
                                                         "media_type": "STORIES"})["id"]
    _ig_publicar(cont, 20, 3)
    return "https://www.instagram.com/stories/coordenada18/"


def publicar_instagram(url_imagen, texto):
    cont = graph("POST", f"{META_IG_ID}/media", params={"image_url": url_imagen, "caption": texto})["id"]
    return _ig_publicar(cont, 20, 3)


def _rupload(url, datos):
    """Sube un video a los servidores de Meta (rupload)."""
    token = os.environ["META_PAGE_TOKEN"].strip()
    try:
        r = requests.post(url, data=datos, timeout=600, headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(datos)),
            "Content-Type": "application/octet-stream"})
    except requests.RequestException as e:  # todavía no se ha publicado nada: se puede reintentar
        raise RuntimeError(f"se cortó la subida del video a Meta ({type(e).__name__})") from None
    try:
        res = r.json()
    except ValueError:
        res = {}
    if r.status_code != 200 or (isinstance(res, dict) and "error" in res):
        detalle = res.get("error", {}).get("message") if isinstance(res, dict) and "error" in res else r.text[:200]
        raise RuntimeError(f"Meta no recibió el video: {detalle}")


def poner_portada_facebook(vid, portada, intentos=4, pausa=15):
    """Le pone al reel de Facebook la portada con el gancho. Si no, Facebook escoge un cuadro cualquiera."""
    ultimo = None
    for _ in range(intentos):
        try:
            with open(portada, "rb") as f:
                graph("POST", f"{vid}/thumbnails", params={"is_preferred": "true"},
                      files={"source": ("portada.jpg", f.read(), "image/jpeg")})
            log("  portada del reel de Facebook puesta")
            return True
        except Exception as e:  # noqa: BLE001  (el video puede estar procesándose todavía)
            ultimo = e
            time.sleep(pausa)
    log(f"  no se pudo poner la portada del reel de Facebook ({ultimo})")
    return False


def publicar_facebook_reel(video, texto, portada=None):
    try:
        ini = graph("POST", f"{META_PAGE_ID}/video_reels", params={"upload_phase": "start"})
        vid = ini["video_id"]
        _rupload(ini.get("upload_url") or f"https://rupload.facebook.com/video-upload/v27.0/{vid}", video)
        graph("POST", f"{META_PAGE_ID}/video_reels", params={
            "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED", "description": texto})
        if portada and os.path.exists(portada):
            poner_portada_facebook(vid, portada)
        _like_reel(vid)
        return f"https://www.facebook.com/reel/{vid}"
    except CorteMeta:  # no se sabe si salió: mejor no publicarlo otra vez como video normal
        raise
    except RuntimeError as e:
        # si los Reels fallan, se publica como video normal de la página
        log(f"  reel de Facebook falló ({e}); se intenta como video normal")
        d = graph("POST", f"{META_PAGE_ID}/videos", params={"description": texto},
                  files={"source": ("coordenada18.mp4", video, "video/mp4")})
        _like_reel(d["id"])
        return f"https://www.facebook.com/{META_PAGE_ID}/videos/{d['id']}"


def _like_reel(vid):
    """Like al reel: primero al video y, si no, a la publicación que Facebook le crea."""
    if not LIKE_PROPIO:
        return
    post = None
    try:
        post = graph("GET", vid, params={"fields": "post_id"}).get("post_id")
    except Exception:  # noqa: BLE001
        pass
    if post and "_" not in str(post):
        post = f"{META_PAGE_ID}_{post}"
    dar_like_facebook(vid, post)


def _esperar_ig(cont, intentos, pausa):
    """Espera a que Instagram termine de procesar el archivo (sin publicarlo)."""
    for _ in range(intentos):
        estado = graph("GET", cont, params={"fields": "status_code"}).get("status_code")
        if estado == "FINISHED":
            return
        if estado in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram no aceptó el archivo ({estado})")
        time.sleep(pausa)
    raise RuntimeError("Instagram tardó demasiado procesando el archivo")


def publicar_instagram_reel(video, texto, intentos=3):
    """A veces Meta rechaza la subida sin motivo ("ProcessingFailedError"): entonces se prueba otra vez
    con un contenedor nuevo. Nada se publica hasta el final, así que reintentar no duplica el reel."""
    ultimo = None
    for n in range(intentos):
        if n:
            log(f"  reel en Instagram: intento {n + 1} de {intentos} (el anterior falló: {ultimo})")
            time.sleep(30)
        c = graph("POST", f"{META_IG_ID}/media", params={
            "media_type": "REELS", "upload_type": "resumable", "caption": texto, "share_to_feed": "true",
            # portada: el cuadro donde ya se ve el gancho (si no, Instagram usa el primer cuadro)
            "thumb_offset": str(int(c18_reel.PORTADA_SEG * 1000))})
        cont = c["id"]
        try:
            _rupload(c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/v27.0/{cont}", video)
            _esperar_ig(cont, 30, 10)  # Instagram tarda un poco procesando videos
        except RuntimeError as e:
            ultimo = e
            continue
        return _ig_publicar(cont, 3, 5)
    raise RuntimeError(f"{ultimo} (después de {intentos} intentos)")


def cupo_instagram():
    """Cuántas publicaciones le quedan a Instagram en las últimas 24 horas (según Meta)."""
    try:
        d = graph("GET", f"{META_IG_ID}/content_publishing_limit", params={"fields": "quota_usage,config"})
        datos = (d.get("data") or [{}])[0]
        total = (datos.get("config") or {}).get("quota_total", LIMITE_IG)
        return max(0, int(total) - int(datos.get("quota_usage", 0)))
    except (RuntimeError, ValueError, TypeError, AttributeError, IndexError):
        return LIMITE_IG


# ----------------------------------------------------------------------------- TikTok (por Zernio)

ZERNIO = "https://zernio.com/api/v1"
LIMITE_TIKTOK = int(os.getenv("TIKTOK_MAX_DIA", "") or 15)      # TikTok deja unas 15 por API cada 24 horas
TIKTOK_POR_RONDA = int(os.getenv("TIKTOK_POR_RONDA", "") or 1)  # así se reparten por todo el día
_TIKTOK = {}
TIKTOK_EN_RONDA = [0]
# Cupo de TikTok que se guarda para los reels (los reels del carril dominicano van a Instagram Y a TikTok)
TIKTOK_RESERVA_REELS = int(os.getenv("TIKTOK_RESERVA_REELS", "") or 10)


def tiktoks_24h(historial):
    hace24 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)
    return sum(1 for h in historial if (h.get("tiktok") or h.get("tiktok_reel"))
               and dt.datetime.fromisoformat(h["fecha"]) > hace24)


def tiktok_activo():
    return bool(os.getenv("ZERNIO_API_KEY", "").strip())


def zernio(metodo, ruta, **kw):
    r = requests.request(metodo, f"{ZERNIO}/{ruta}", timeout=120,
                         headers={"Authorization": f"Bearer {os.environ['ZERNIO_API_KEY'].strip()}"}, **kw)
    try:
        datos = r.json()
    except ValueError:
        datos = {}
    if r.status_code >= 400:
        msg = datos.get("error") or datos.get("message") if isinstance(datos, dict) else None
        if isinstance(msg, dict):
            msg = msg.get("message") or json.dumps(msg)[:200]
        raise RuntimeError(f"Zernio HTTP {r.status_code}: {msg or r.text[:200]}")
    return datos


def _buscar(dato, clave):
    """Busca una clave en cualquier parte de la respuesta (las respuestas de Zernio vienen anidadas)."""
    if isinstance(dato, dict):
        if dato.get(clave):
            return dato[clave]
        dato = list(dato.values())
    if isinstance(dato, list):
        for x in dato:
            v = _buscar(x, clave)
            if v:
                return v
    return None


def cuenta_tiktok():
    """id de la cuenta de TikTok conectada en Zernio."""
    if "id" not in _TIKTOK:
        fijo = os.getenv("ZERNIO_TIKTOK_ID", "").strip()
        if not fijo:
            d = zernio("GET", "accounts", params={"platform": "tiktok"})
            cuentas = d.get("accounts", []) if isinstance(d, dict) else d
            tiktok = [c for c in cuentas or [] if isinstance(c, dict)
                      and str(c.get("platform", "tiktok")).lower() == "tiktok"]
            if not tiktok:
                raise RuntimeError("no hay ninguna cuenta de TikTok conectada en Zernio")
            c = tiktok[0]
            fijo = c.get("_id") or c.get("id") or c.get("accountId")
            _TIKTOK["usuario"] = c.get("username") or c.get("displayName") or ""
        _TIKTOK["id"] = fijo
    return _TIKTOK["id"]


def _titulo_tiktok(titulo, texto):
    """TikTok deja 90 letras de título en las fotos (sin hashtags)."""
    t = (titulo or next((l for l in texto.splitlines() if l.strip()), "")).strip()
    t = re.sub(r"\s+", " ", re.sub(r"#\S+", "", t)).strip()
    if len(t) > 90:
        t = t[:88].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"
    return t


def publicar_tiktok(imagen, texto, titulo=None, video=False):
    """Publica en TikTok (por Zernio) la imagen de la noticia como foto o, con video=True, el reel."""
    cuenta = cuenta_tiktok()
    nombre, tipo = ("coordenada18.mp4", "video/mp4") if video else ("coordenada18.jpg", "image/jpeg")
    p = zernio("POST", "media/presign", json={"filename": nombre, "contentType": tipo, "size": len(imagen)})
    r = requests.put(p["uploadUrl"], data=imagen, headers={"Content-Type": tipo}, timeout=600)
    r.raise_for_status()
    if video:
        # en los videos el texto completo va en "content" (TikTok deja 2.200 letras)
        contenido = texto[:2200]
        ajustes = {"privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True, "allow_duet": True,
                   "allow_stitch": True, "content_preview_confirmed": True, "express_consent_given": True}
    else:
        contenido = _titulo_tiktok(titulo, texto)
        ajustes = {"privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True,
                   "media_type": "photo", "photo_cover_index": 0,
                   "description": texto[:4000], "auto_add_music": True,
                   "content_preview_confirmed": True, "express_consent_given": True}
    d = zernio("POST", "posts", json={
        "content": contenido,
        "mediaItems": [{"type": "video" if video else "image", "url": p["publicUrl"]}],
        "platforms": [{"platform": "tiktok", "accountId": cuenta}],
        "tiktokSettings": ajustes,
        "publishNow": True,
    })
    post_id = _buscar(d, "_id") or _buscar(d, "id")
    for _ in range(8):  # TikTok tarda un poco en procesarla
        enlace = _buscar(d, "platformPostUrl")
        if enlace:
            return enlace
        estado = str(_buscar(d, "status") or "").lower()
        if estado in ("failed", "error"):
            raise RuntimeError(str(_buscar(d, "errorMessage") or _buscar(d, "error") or "TikTok la rechazó")[:250])
        if not post_id:
            break
        time.sleep(15)
        d = zernio("GET", f"posts/{post_id}")
    usuario = _TIKTOK.get("usuario")
    return (f"enviada (TikTok la está procesando; sale en https://www.tiktok.com/@{usuario.lstrip('@')})"
            if usuario else "enviada (TikTok la está procesando)")


def publicar_noticia(ruta_img, ruta_video, texto, historial, titulo=None, carril="ambos", viral=5,
                     solo_historia=False):
    """Publica la imagen y el reel en Facebook e Instagram. Devuelve (líneas para Telegram, datos).
    solo_historia: noticia institucional o política de más → en Instagram solo historia, y nada en TikTok."""
    lineas, info = [], {}
    hace24 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)
    reels_fb = sum(1 for h in historial if h.get("fb_reel") and dt.datetime.fromisoformat(h["fecha"]) > hace24)
    cupo_ig = cupo_instagram()

    # Imagen en Facebook: solo lo de carril global o ambos (Facebook es para el público internacional y
    # monetizar). Lo dominicano e institucional va a las historias de Instagram y a TikTok.
    foto_id = None
    if carril == "dominicano":
        lineas.append("⏸️ Facebook: noticia de carril dominicano; va a Instagram (historia) y TikTok.")
    else:
        try:
            with open(ruta_img, "rb") as f:
                foto_id, url = publicar_facebook(f.read(), texto)
            lineas.append(f"🖼️ Imagen en Facebook: {url}")
            info["fb_img"] = True
        except Exception as e:  # noqa: BLE001
            log(f"  imagen en Facebook falló: {e}")
            lineas.append(f"⚠️ Imagen en Facebook no salió: {str(e)[:250]}")
    reserva = 1 if ruta_video else 0  # se guarda cupo para el reel
    if not IG_IMAGENES:
        pass  # las imágenes ya no van a Instagram (ver IG_IMAGENES); los reels sí
    elif not IG_IMAGENES_FEED and cupo_ig > reserva and carril != "global" and viral >= IG_FEED_VIRAL_MIN \
            and not solo_historia:
        try:  # dominicana y fuerte: al feed de Instagram
            if not foto_id:
                with open(ruta_img, "rb") as f:
                    foto_id = graph("POST", f"{META_PAGE_ID}/photos", params={"published": "false"},
                                    files={"source": ("coordenada18.jpg", f.read(), "image/jpeg")})["id"]
            lineas.append(f"🖼️ Imagen en Instagram: {publicar_instagram(url_foto_facebook(foto_id), texto)}")
            cupo_ig -= 1
            info["ig_img"] = True
        except Exception as e:  # noqa: BLE001
            log(f"  imagen en Instagram falló: {e}")
            lineas.append(f"⚠️ Imagen en Instagram no salió: {str(e)[:250]}")
    elif not IG_IMAGENES_FEED and cupo_ig > reserva:
        try:
            lineas.append(f"📲 Historia en Instagram: {publicar_historia_instagram(ruta_img)}")
            cupo_ig -= 1
            info["ig_historia"] = True
        except Exception as e:  # noqa: BLE001
            log(f"  historia en Instagram falló: {e}")
            lineas.append(f"⚠️ Historia en Instagram no salió: {str(e)[:250]}")
    elif foto_id and cupo_ig > reserva:
        try:
            lineas.append(f"🖼️ Imagen en Instagram: {publicar_instagram(url_foto_facebook(foto_id), texto)}")
            cupo_ig -= 1
            info["ig_img"] = True
        except Exception as e:  # noqa: BLE001
            log(f"  imagen en Instagram falló: {e}")
            lineas.append(f"⚠️ Imagen en Instagram no salió: {str(e)[:250]}")
    elif foto_id:
        lineas.append("⏸️ Imagen en Instagram: no se subió para no pasar el límite de 50 publicaciones al día.")

    # Imagen en TikTok (como foto): TikTok es para el público dominicano, no van las noticias de carril global
    if tiktok_activo() and solo_historia:
        lineas.append("⏸️ TikTok: noticia institucional o política; TikTok queda para lo que se comenta en RD.")
    elif tiktok_activo() and carril == "global":
        lineas.append("⏸️ TikTok: esta noticia es de carril global (para Facebook); TikTok queda para lo dominicano.")
    elif tiktok_activo() and TIKTOK_EN_RONDA[0] >= TIKTOK_POR_RONDA:
        lineas.append("⏸️ TikTok: en cada ronda sube solo la noticia más importante, para repartirlas por todo el día.")
    elif tiktok_activo():
        tiktoks = tiktoks_24h(historial)
        if tiktoks < LIMITE_TIKTOK - TIKTOK_RESERVA_REELS:
            try:
                with open(ruta_img, "rb") as f:
                    lineas.append(f"🎵 Imagen en TikTok: {publicar_tiktok(f.read(), texto, titulo)}")
                info["tiktok"] = True
                TIKTOK_EN_RONDA[0] += 1
            except Exception as e:  # noqa: BLE001
                log(f"  TikTok falló: {e}")
                lineas.append(f"⚠️ Imagen en TikTok no salió: {str(e)[:250]}")
        else:
            lineas.append(f"⏸️ TikTok: ya van {tiktoks} en 24 horas (TikTok deja {LIMITE_TIKTOK}); "
                          "el cupo que queda se guarda para los reels.")

    # Reel
    if ruta_video:
        with open(ruta_video, "rb") as f:
            video = f.read()
        if reels_fb < LIMITE_REELS_FB - 1:
            try:
                lineas.append(f"🎬 Reel en Facebook: "
                              f"{publicar_facebook_reel(video, texto, c18_reel.ruta_portada(ruta_video))}")
                info["fb_reel"] = True
            except Exception as e:  # noqa: BLE001
                log(f"  reel en Facebook falló: {e}")
                lineas.append(f"⚠️ Reel en Facebook no salió: {str(e)[:250]}")
        else:
            lineas.append("⏸️ Reel en Facebook: se llegó al límite de 30 reels al día.")
        if cupo_ig > 0:
            try:
                lineas.append(f"🎬 Reel en Instagram: {publicar_instagram_reel(video, texto)}")
                info["ig_reel"] = True
            except Exception as e:  # noqa: BLE001
                log(f"  reel en Instagram falló: {e}")
                lineas.append(f"⚠️ Reel en Instagram no salió: {str(e)[:250]}")
        else:
            lineas.append("⏸️ Reel en Instagram: se llegó al límite de 50 publicaciones al día.")
    return lineas, info


def _botones_like(texto):
    """Botones "❤️ Dale like" con los enlaces de Instagram, TikTok y Facebook del mensaje."""
    filas, vistos = [], set()
    for url in re.findall(r"https?://\S+", texto):
        url = url.rstrip(").,")
        red = ("Instagram" if "instagram.com" in url else "TikTok" if "tiktok.com" in url
               else "Facebook" if "facebook.com" in url else None)
        if red and url not in vistos and len(filas) < 6:
            vistos.add(url)
            filas.append([{"text": f"❤️ Dale like en {red}", "url": url}])
    return filas


def _responder(cid, msg_id, texto):
    if NOTAS_LIKE:
        texto = texto + "\n" + "\n".join(NOTAS_LIKE)
        NOTAS_LIKE.clear()
    try:
        datos = {"chat_id": cid, "text": texto, "disable_web_page_preview": True}
        if msg_id:  # sin mensaje al que responder (Telegram falló antes), va suelto
            datos["reply_to_message_id"] = msg_id
        botones = _botones_like(texto)
        if botones:
            datos["reply_markup"] = json.dumps({"inline_keyboard": botones})
        tg("sendMessage", data=datos)
    except Exception as e:  # noqa: BLE001
        log(f"  no se pudo responder en Telegram: {e}")


def _quitar_botones(cid, msg_id):
    try:
        tg("editMessageReplyMarkup", data={"chat_id": cid, "message_id": msg_id,
                                           "reply_markup": json.dumps({"inline_keyboard": []})})
    except Exception as e:  # noqa: BLE001
        log(f"  no se pudieron quitar los botones: {e}")


def _leer_botones(cid):
    """Trae los botones tocados y los marca como leídos en Telegram (para no repetirlos nunca)."""
    actualizaciones = tg("getUpdates", data={
        "timeout": 0, "allowed_updates": json.dumps(["message", "callback_query"])})
    if actualizaciones:
        tg("getUpdates", data={"offset": actualizaciones[-1]["update_id"] + 1, "limit": 1, "timeout": 0})
    decisiones = {}
    for u in actualizaciones:
        q = u.get("callback_query")
        if not q or str(q.get("message", {}).get("chat", {}).get("id")) != str(cid):
            continue
        try:
            tg("answerCallbackQuery", data={"callback_query_id": q["id"]})
        except Exception:  # noqa: BLE001
            pass
        decisiones[q["message"]["message_id"]] = (q.get("data") or "", q["message"])  # vale el último
    return decisiones


def procesar_aprobaciones(cid):
    """Publica lo que aprobaste con los botones de Telegram."""
    decisiones = _leer_botones(cid)
    pendientes = _leer_json(PENDIENTES, [])
    ahora = dt.datetime.now(dt.timezone.utc)
    publicadas = 0
    if decisiones:
        log(f"Revisando {len(decisiones)} botón(es) tocado(s)…")

    for msg_id, (dato, msg) in decisiones.items():
        accion, _, pid = dato.partition(":")
        if msg.get("video") or msg.get("photo"):  # el botón está en la imagen o el reel mismo
            media, texto = msg, msg.get("caption") or ""
        else:
            media, texto = msg.get("reply_to_message") or {}, msg.get("text") or ""
        file_id, es_video = None, False
        if media.get("video"):
            file_id, es_video = media["video"]["file_id"], True
        elif media.get("photo"):
            file_id = media["photo"][-1]["file_id"]
        elif pid:  # botones de la versión anterior del bot
            viejo = next((p for p in pendientes if p.get("id") == pid), None)
            if viejo:
                file_id, es_video, texto = viejo["file_id"], viejo.get("tipo") == "video", viejo["pie"]
        pendientes = [p for p in pendientes if p.get("msg_id") != msg_id and (not pid or p.get("id") != pid)]
        _guardar_json(PENDIENTES, pendientes)

        if accion == "d":
            _quitar_botones(cid, msg_id)
            _responder(cid, msg_id, "❌ Descartada.")
            continue
        if accion not in ("fi", "f"):
            continue
        if not file_id or not texto:
            _quitar_botones(cid, msg_id)
            _responder(cid, msg_id, "⚠️ No encontré el video de esta noticia, así que no la publiqué. "
                                    "Si la quieres, súbela a mano.")
            continue
        if ahora - dt.datetime.fromtimestamp(msg.get("date", ahora.timestamp()), dt.timezone.utc) > dt.timedelta(hours=HORAS_VIEJA):
            _quitar_botones(cid, msg_id)
            _responder(cid, msg_id, f"⌛ Esta noticia tiene más de {HORAS_VIEJA} horas; no la publiqué para no subir algo viejo.")
            continue

        try:
            archivo = bajar_de_telegram(file_id)
            if es_video:
                url_fb = publicar_facebook_reel(archivo, texto)
            else:
                foto_id, url_fb = publicar_facebook(archivo, texto)
        except Exception as e:  # noqa: BLE001
            log(f"  Facebook falló: {e}")
            _responder(cid, msg_id, f"⚠️ No se pudo publicar en Facebook: {str(e)[:300]}\n\n"
                                    "Toca otra vez el botón para reintentar en la próxima ronda.")
            continue
        _quitar_botones(cid, msg_id)  # ya salió: sin botones, para que no se publique doble
        lineas = [f"✅ Publicada en Facebook: {url_fb}"]
        if accion == "fi" and not es_video and not IG_IMAGENES:
            lineas.append("ℹ️ Las imágenes ya no van a Instagram; solo los reels.")
        elif accion == "fi":
            try:
                url_ig = (publicar_instagram_reel(archivo, texto) if es_video
                          else publicar_instagram(url_foto_facebook(foto_id), texto))
                lineas.append(f"✅ Publicada en Instagram: {url_ig}")
            except Exception as e:  # noqa: BLE001
                log(f"  Instagram falló: {e}")
                lineas.append(f"⚠️ En Instagram no salió: {str(e)[:300]}")
        _responder(cid, msg_id, "\n".join(lineas))
        publicadas += 1
        log("  publicada")

    # a las que nadie tocó en 12 horas se les quitan los botones
    quedan = []
    for p in pendientes:
        try:
            vieja = ahora - dt.datetime.fromisoformat(p["fecha"]) > dt.timedelta(hours=HORAS_VENCE)
        except (KeyError, ValueError):
            vieja = True
        if vieja and p.get("msg_id"):
            _quitar_botones(cid, p["msg_id"])
        elif not vieja:
            quedan.append(p)
    _guardar_json(PENDIENTES, quedan)
    return publicadas


# ----------------------------------------------------------------------------- ronda

def mandar_al_taller(nota, fotos):
    """Le pide al repositorio público del bot editor que arme y publique el reel. Solo viaja lo que se va a
    publicar (guion, gancho, cifra, pie, categoría y direcciones de las fotos), nunca la línea editorial."""
    campos = ("titulo", "titulo_limpio", "categoria", "alerta", "urgente", "guion", "gancho", "cifra", "claves", "pie")
    pedido = {"nota": {k: nota.get(k) for k in campos}, "fotos": fotos[:3]}
    r = requests.post(f"https://api.github.com/repos/{TALLER_REPO}/dispatches", timeout=30,
                      headers={"Authorization": f"Bearer {TALLER_TOKEN}", "Accept": "application/vnd.github+json",
                               "X-GitHub-Api-Version": "2022-11-28"},
                      json={"event_type": "reel_noticias", "client_payload": pedido})
    if r.status_code != 204:
        raise RuntimeError(f"GitHub respondió {r.status_code}: {r.text[:200]}")


_VACIAS = {"para", "como", "este", "esta", "estos", "estas", "tras", "sobre", "entre", "desde", "hasta", "pero",
           "porque", "donde", "cuando", "luego", "ante", "contra", "durante", "segun", "tiene", "tienen", "fueron",
           "sera", "seran", "hace", "dice", "dijo", "afirma", "asegura", "anuncia", "nuevo", "nueva", "nuevos",
           "nuevas", "republica", "dominicana", "dominicano", "santo", "domingo", "pais", "años", "anos",
           "policia", "nacional", "gobierno", "presidente", "ministerio", "ministro", "publico", "personas",
           "millones", "caso", "informo", "informa", "semana", "hoyo", "este", "otros", "otras", "donde"}


# Palabras que salen en casi todas las noticias de Haití, El Salvador y Cuba: que dos las compartan no quiere decir que
# sean la misma (si no, después de un reel de Haití se bloqueaban por 2 días las noticias nuevas de Haití)
_COMUNES_FB = {"haiti", "haitiano", "haitiana", "haitianos", "haitianas", "bukele", "nayib", "salvador", "salvadoreno",
               "salvadorena", "salvadorenos", "salvadorenas", "pandilla", "pandillas", "pandilleros", "militar",
               "militares", "soldados", "tropas", "fuerzas", "ejercito", "carrefour", "puerto", "principe", "operativo",
               "cuba", "cubano", "cubana", "cubanos", "cubanas", "habana", "ataque", "ataques", "estados", "unidos"}


def mismo_tema(p, r):
    """¿Las palabras clave de dos noticias dicen que son la misma?"""
    p, r = p - _COMUNES_FB, r - _COMUNES_FB
    return len(p & r) >= 2 and len(p & r) / max(1, min(len(p), len(r))) >= 0.25


def _palabras_clave(texto):
    return {w for w in re.findall(r"[a-z0-9ñ]+", sin_tildes(texto.lower())) if len(w) > 3 and w not in _VACIAS}


def ronda(cantidad, sin_enviar=False, solo_publicar=False):
    TIKTOK_EN_RONDA[0] = 0
    if REEL_MUESTRA:
        cantidad = 1
    os.makedirs(SALIDA, exist_ok=True)
    inicio = time.time()
    cid = None if sin_enviar else chat_id()  # primero: si no hay chat, no se gasta nada
    LEIDOS_RONDA.clear()
    if cid and meta_activo():
        try:
            procesar_aprobaciones(cid)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            avisar(cid, f"⚠️ Error al revisar las aprobaciones: {str(e)[:300]}")
    if solo_publicar:
        log("Solo se publicaron las aprobadas (no se buscaron noticias nuevas).")
        return []
    historial = cargar_historial()
    # Solo se dejan de leer las noticias que ya salieron en REEL: las que salieron solo en imagen siguen
    # disponibles para un reel después (Carlos: que un reel que puede ser viral no se pierda por eso)
    urls_publicadas = {u for h in historial if h.get("reel") for u in h.get("urls", [])}

    log("Leyendo medios…")
    items = leer_medios(urls_publicadas)
    if not items:
        raise RuntimeError("No se pudo leer ningún medio.")

    MOTIVOS.clear()
    log(f"Escogiendo noticias entre {len(items)} titulares…")
    candidatas = seleccionar(items, historial, cantidad)
    log(f"  {len(candidatas)} candidatas ({time.time() - inicio:.0f} s)")

    # Primero los reels: uno para RD (Instagram y TikTok) y otro para Facebook. Así la noticia más fuerte sale en
    # reel y no se repite en imagen, y las imágenes son de otras noticias (28/12/2026: antes iban primero las
    # imágenes y el tema más fuerte del momento se gastaba ahí). Si no dio para reel, sale en imagen.
    if not sin_enviar and candidatas:
        reels_de_la_ronda(candidatas, items, historial, cid, inicio)

    # fotos de los últimos 3 días: no se repiten (los medios usan fotos de archivo para varias noticias)
    hace3 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)
    recientes = [h for h in historial if dt.datetime.fromisoformat(h["fecha"]) > hace3]
    usadas = {"urls": {h["foto"] for h in recientes if h.get("foto")},
              "huellas": {h["huella"] for h in recientes if h.get("huella")}}

    # Una noticia que ya salió en REEL no vuelve a salir después en imagen (al revés sí se vale: Carlos, 6/12/2026)
    hace2d = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)
    reels_recientes = [h for h in historial if h.get("reel") and dt.datetime.fromisoformat(h["fecha"]) > hace2d]
    urls_reel = {u for h in reels_recientes for u in h.get("urls", [])}
    palabras_reel = [_palabras_clave(h.get("tema", "") + " " + h.get("titulo", "")) for h in reels_recientes]

    imagenes_recientes = [h for h in historial if not h.get("reel") and dt.datetime.fromisoformat(h["fecha"]) > hace2d]
    urls_img = {u for h in imagenes_recientes for u in h.get("urls", [])}
    palabras_img = [_palabras_clave(h.get("tema", "") + " " + h.get("titulo", "")) for h in imagenes_recientes]

    def _parecida(noticia, urls, palabras):
        if {g["link"] for g in noticia["grupo"]} & urls:
            return True
        p = _palabras_clave(noticia["tema"] + " " + " ".join(g["titulo"] for g in noticia["grupo"][:2]))
        return any(mismo_tema(p, r) for r in palabras)

    def ya_salio_en_reel(noticia):
        return _parecida(noticia, urls_reel, palabras_reel)

    def ya_salio_en_imagen(noticia):  # las que salieron en imagen siguen en la lista solo para el reel
        return _parecida(noticia, urls_img, palabras_img)

    hechas = []

    def preparar_y_publicar(noticia):
        """Busca la foto, redacta, arma la imagen y la publica."""
        log(f"\n→ {noticia['tema']}")
        directos = [g for g in noticia["grupo"] if g["directo"]][:4]
        articulos = articulos_vigentes(noticia)
        if not articulos:
            log("    sin la vieja ya no sale en 2 medios, se salta")
            contar("noticia vieja")
            return
        if not any(len(a["texto"]) >= 300 for a in articulos):
            log("    sin texto suficiente, se salta")
            contar("no se pudo leer el artículo")
            return

        fotos = [(a["imagen"], a["medio"], a["link"]) for a in articulos if a.get("imagen")]
        fotos += [(u, a["medio"], a["link"]) for a in articulos for u in a.get("imagenes", [])]
        n = len(hechas) + 1
        ruta_foto, medio_foto, url_foto, huella_foto = buscar_foto(
            fotos, directos[0]["titulo"], os.path.join(SALIDA, f"foto{n}.jpg"), usadas)
        if not ruta_foto:
            log("    sin foto limpia (o solo fotos ya usadas), se salta")
            contar("sin foto limpia")
            return
        usadas["urls"].add(url_foto)
        usadas["huellas"].add(huella_foto)

        try:
            nota = redactar(noticia, articulos)
        except ErrorGemini as e:
            log(f"    no se pudo redactar: {e}")
            contar("Gemini no pudo redactarla")
            return

        # «ÚLTIMO MINUTO» solo si algún medio la publicó en las últimas 2 horas
        limite = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)
        if not any(g["fecha"] and g["fecha"] > limite for g in noticia["grupo"]):
            nota["urgente"] = False

        # Sin crédito de la foto en la imagen ni en el texto (Carlos lo pone a mano en sus estados)
        log(f"    foto de: {medio_foto}")

        ruta_img = os.path.join(SALIDA, f"noticia{n}.jpg")
        c18_render.render(Namespace(
            titulo=nota["titulo"], categoria=nota["categoria"], foto=ruta_foto, foco=0.5,
            logo=None, sin_logo=False, alerta=nota["alerta"], urgente=nota["urgente"],
            credito=None, dato=None, dato_sub=None, salida=ruta_img))
        ruta_video, dur, en_taller = None, 0, False  # los reels van aparte (reels_de_la_ronda)
        with open(os.path.join(SALIDA, f"noticia{n}.txt"), "w", encoding="utf-8") as f:
            f.write(nota["titulo_limpio"] + "\n\n" + nota["pie"] + "\n\nGUION:\n" + nota["guion"] + "\n")
        log(f"    ✔ {nota['titulo_limpio']} ({time.time() - inicio:.0f} s)")
        hechas.append((noticia, nota, ruta_img, articulos))

        # Se manda enseguida, sin esperar a la otra noticia
        if not sin_enviar:
            try:
                enviados = enviar(cid, nota, n, ruta_img, ruta_video, dur)
            except Exception as e:  # noqa: BLE001
                log(f"    no se pudo mandar a Telegram ({str(e)[:150]}); se publica igual")
                enviados = [{"message_id": None}]
            if REEL_MUESTRA:
                _responder(cid, enviados[-1]["message_id"],
                           ("🎬 Reel de muestra: no se publicó nada en Facebook, Instagram ni TikTok."
                            if ruta_video else f"⚠️ El reel de muestra no salió: {nota.get('reel_error', 'sin detalle')}")
                           + aviso_video(nota))
                return
            publicado = {}
            if meta_activo() and not APROBAR:
                log("    publicando en Facebook e Instagram…")
                lineas, publicado = publicar_noticia(ruta_img, ruta_video, nota["pie"], historial,
                                                     nota.get("titulo_limpio"), noticia.get("carril", "ambos"),
                                                     noticia.get("viral", 5), noticia.get("solo_historia", False))
                if nota.get("reel_error"):
                    lineas.append(f"⚠️ El reel no salió (se publicó solo la imagen): {nota['reel_error'][:250]}")
                elif ruta_video:
                    lineas.append(aviso_video(nota).strip())
                if en_taller:
                    lineas.append("🎬 Reel: se está armando aparte; en unos minutos sale en Facebook e Instagram "
                                  "y el aviso con los enlaces te llega en el bot editor.")
                _responder(cid, enviados[0]["message_id"], "\n".join(lineas))
            historial.append({
                "reel": bool(ruta_video) or en_taller,
                **publicado,
                "fecha": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "tema": noticia["tema"], "titulo": nota["titulo_limpio"],
                "urls": [g["link"] for g in noticia["grupo"] if g["directo"]],
                "foto": url_foto, "huella": huella_foto, "figuras": noticia.get("figuras", []),
                "video": (nota.get("clip") or {}).get("url"),
                "carril": noticia.get("carril"), "viral": noticia.get("viral"), "tipo": noticia.get("tipo"),
            })
            guardar_historial(historial)

    for noticia in ([] if REEL_MUESTRA else candidatas):  # en las muestras de reel solo se hace el reel
        if len(hechas) >= cantidad:
            break
        if ya_salio_en_reel(noticia):
            log(f"\n→ {noticia['tema']}: ya salió en reel, no se publica en imagen")
            contar("ya salió en reel")
            continue
        if ya_salio_en_imagen(noticia):
            log(f"\n→ {noticia['tema']}: ya salió en imagen (queda disponible para reel)")
            continue
        if time.time() - inicio > LIMITE_SEGUNDOS:
            log("\nSe acabó el tiempo de esta ronda; lo demás queda para la próxima.")
            break
        try:
            preparar_y_publicar(noticia)
        except Exception as e:  # noqa: BLE001  (antes una sola noticia con problemas tumbaba la ronda entera)
            log(f"    esta noticia falló y se salta: {type(e).__name__}: {str(e)[:200]}")
            traceback.print_exc()
            contar("falló al prepararla")

    if not hechas and not sin_enviar and not REEL_MUESTRA:
        directos = sum(1 for i in items if i["directo"])
        detalle = "\n".join(f"• {k}: {v}" for k, v in sorted(MOTIVOS.items(), key=lambda x: -x[1]))
        avisar(cid,
            f"Coordenada 18 · ronda de las {ahora_rd().strftime('%I:%M %p')}: no encontré noticias nuevas "
            "confirmadas en 2 medios y con foto limpia. Pruebo otra vez en la próxima ronda.\n\n"
            f"Leí {directos} titulares nuevos."
            + (f" No respondieron: {', '.join(FALLIDOS)}." if FALLIDOS else "")
            + (f" Noticias descartadas y por qué:\n{detalle}" if detalle else
               " Ninguna noticia salió en 2 medios a la vez."))
    if not sin_enviar:
        guardar_historial(historial)
    log(f"\nListo: {len(hechas)} noticia(s) en {time.time() - inicio:.0f} s.")
    return hechas


def main():
    p = argparse.ArgumentParser(description="Ronda de noticias de Coordenada 18")
    p.add_argument("--cantidad", type=int, default=int(os.getenv("CANTIDAD", "2") or 2))
    p.add_argument("--sin-enviar", action="store_true", help="prueba: guarda en salida/ y no manda a Telegram")
    p.add_argument("--solo-publicar", action="store_true",
                   default=os.getenv("SOLO_PUBLICAR", "").lower() == "true",
                   help="solo publica las noticias ya aprobadas, sin buscar nuevas")
    a = p.parse_args()
    try:
        ronda(a.cantidad, a.sin_enviar, a.solo_publicar)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        # Google saturado (no es una falla del bot): la ronda se salta sin marcar error, la próxima sigue normal
        saturado = isinstance(e, ErrorGemini) and not any(f"HTTP {c}" in str(e) for c in (400, 401, 403, 404))
        if not a.sin_enviar and os.getenv("TELEGRAM_TOKEN"):
            try:
                tg("sendMessage", data={"chat_id": chat_id(), "text": (
                    "⏸️ Gemini (Google) está saturado: esta ronda se saltó. El bot sigue solo en la próxima."
                    if saturado else f"⚠️ El bot de Coordenada 18 tuvo un error en esta ronda: {str(e)[:300]}")})
            except Exception:  # noqa: BLE001
                pass
        sys.exit(0 if saturado else 1)


if __name__ == "__main__":
    main()
