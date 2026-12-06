"""Olfato viral de Coordenada 18: qué noticias dan de qué hablar y en qué red va cada una.

Dos carriles (lo decidió Carlos, 6/12/2026):
  - "global": Facebook, para MONETIZAR. Videos virales de cualquier país (el público de la página es de
    Brasil, EE. UU., México, RD y Colombia), más lo dominicano que se entienda fuera de RD.
  - "dominicano": Instagram y TikTok, para tener INFLUENCIA EN RD. Lo dominicano que dé de qué hablar
    en RD (y en la diáspora).
  - "ambos": lo dominicano que también pega afuera (va a las tres redes).

Los ejemplos salen de lo que de verdad funcionó y fracasó en cada red (estado/estadisticas.json, que
se actualiza solo cada lunes). Si ese archivo no está, se usan los ejemplos del análisis del 6/12/2026.
"""
import datetime as dt
import json
import os

import requests

AQUI = os.path.dirname(os.path.abspath(__file__))
ESTADISTICAS = os.path.join(AQUI, "estado", "estadisticas.json")
# Antes de este día el bot publicaba con la app de Meta en modo desarrollo: en Facebook nadie veía sus
# publicaciones, así que sus "fracasos" de esas fechas no enseñan nada.
FB_VISIBLE_DESDE = "2026-12-06"

OLFATO = """Olfato viral (lo más importante al escoger):
Escoge lo que la gente va a comentar, compartir y discutir, no lo que "es importante" para una institución.
Da de qué hablar:
- Polémica y choque: alguien dijo o hizo algo que divide opiniones; pleitos entre figuras públicas.
- Famosos e influencers: artistas, peloteros, influencers y empresarios conocidos (su vida, sus líos, sus lujos).
- Drama humano: una persona común en una situación fuerte (alguien que defiende a su familia, una víctima que
  habla, un gesto heroico, una historia que conmueve).
- Indignación: abusos, privilegios, injusticias, precios, algo que da coraje.
- Lo insólito: algo raro, llamativo o difícil de creer.
- Video impactante: hay un video del hecho (captado por cámaras, grabado por testigos, operativos, enfrentamientos).
- Orgullo dominicano: dominicanos que triunfan (deportes, artistas, logros) y la selección.
- Dinero y lujo: fortunas, estilos de vida, cifras que sorprenden.
- Bukele, El Salvador y Haití (pandillas, operativos): a la página de Facebook le funciona muchísimo.
  Según Meta (6/12/2026), ese tema dio el 74 % de los seguidores nuevos de la página.
- Seguridad internacional y operativos en tiempo real, con video.
- Desastres naturales y emergencias (temblores, huracanes) y lo que afecta a mucha gente a la vez
  (cancelaciones de vuelos, apagones, precios).
NO da de qué hablar (casi nunca sirve para reel, solo como imagen):
- Ruedas de prensa, inauguraciones, entregas, firmas de acuerdos, anuncios de ministerios o de la DGII.
- Juramentaciones, actos de partido, comunicados, nombramientos.
- Cifras oficiales sin un caso humano detrás.
"""

CARRILES = """Carril de cada noticia:
- "dominicano": pasa en RD o es de dominicanos (aquí o en la diáspora) y le interesa sobre todo a la gente de RD.
- "global": se entiende y engancha sin conocer RD (un video impactante de cualquier país, un famoso
  internacional, Bukele, Haití, algo insólito).
- "ambos": es dominicano pero también engancha afuera (un video fuerte, algo insólito, un famoso conocido afuera).
"""

# Ejemplos del análisis del 6/12/2026 (reels de Carlos que pegaron y del bot que no)
SEMILLA = {
    "ig_bien": [
        "Hombre defiende a su hermana y abofetea a un sujeto (video viral)",
        "Polémica: entrevista del empresario Eliezer Salvador defendiendo su estilo de vida",
        "Víctima de un robo cometido por un menor de edad habla tras el hecho",
        "Agente de DICRIM herido de bala en Santo Domingo Norte",
        "Yailin La Más Viral comparte algo personal en redes",
        "Familiares de 'Los Mellos', abatidos por la Policía, hablan",
        "Terremoto de magnitud 6.7 sacude la región",
    ],
    "ig_mal": [
        "El ministro de Defensa encabeza un acto oficial",
        "La Oficina Judicial de Servicios de Atención Permanente informa un procedimiento",
        "El Ministerio Público y la DNCD presentan un informe",
        "Gobierno entrega un edificio de estacionamiento de la DGII",
    ],
    # Los 10 videos que más SEGUIDORES le dieron a la página en 60 días (Asistente de Meta, 6/12/2026)
    "fb_seguidores": [
        "El Gobierno de El Salvador confirmó… (916 seguidores)",
        "En redes sociales circula una grabación… (910 seguidores)",
        "Temblor de tierra sacudió este viernes… (280 seguidores)",
        "Nayib Bukele informó asalto marítimo… (249 seguidores)",
        "Retrasos y cancelaciones en aeropuertos de EE. UU. (211 seguidores)",
        "Miles de haitianos agradecen a Bukele… (194 seguidores)",
        "Militares haitianos se suman a El Salvador… (146 seguidores)",
        "Bukele publica video de operativo contra vivienda… (135 seguidores)",
        "Identifican a Emerson, soldado fallecido… (123 seguidores)",
        "Recuperan el Estadio Sylvio Cator… (61 seguidores)",
    ],
    "fb_bien": [
        "Bukele: militares salvadoreños vuelven de Haití",
        "Helicóptero en un operativo contra pandillas en Haití (video)",
        "Cae el líder de la banda haitiana 400 Mawozo",
        "El Ejército de El Salvador exhibe armas incautadas",
        "Miles de haitianos salen a las calles de Puerto Príncipe",
    ],
}


def _corto(t, n=110):
    t = " ".join(str(t or "").split())
    return t[:n] + ("…" if len(t) > n else "")


def _aprendido():
    """Lo mejor y lo peor de cada red, según las estadísticas reales. None si no hay archivo."""
    try:
        with open(ESTADISTICAS, encoding="utf-8") as f:
            r = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None
    hace2 = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)).strftime("%Y-%m-%d")
    hace75 = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=75)).strftime("%Y-%m-%d")
    out = {}

    ig = [m for m in (r.get("instagram") or {}).get("media", [])
          if m.get("media_product_type") == "REELS" and hace75 <= m.get("timestamp", "")[:10] <= hace2]
    ig.sort(key=lambda m: -((m.get("like_count") or 0) + (m.get("comments_count") or 0)))
    if len(ig) >= 8:
        out["ig_bien"] = [f"{_corto(m.get('caption'))} ({m.get('like_count') or 0} likes)" for m in ig[:8]]
        out["ig_mal"] = [f"{_corto(m.get('caption'))} ({m.get('like_count') or 0} likes)" for m in ig[-6:]]

    # Facebook: lo mejor es lo que trajo SEGUIDORES (post_video_followers de cada reel), no solo likes
    reels = [v for v in (r.get("facebook") or {}).get("reels", [])
             if (v.get("insights") or {}).get("post_video_followers") is not None
             and hace75 <= v.get("created_time", "")[:10] <= hace2]
    reels.sort(key=lambda v: -(v["insights"].get("post_video_followers") or 0))
    if len(reels) >= 8:
        out["fb_seguidores"] = [f"{_corto(v.get('description'))} ({v['insights']['post_video_followers']} seguidores)"
                                for v in reels[:10]]
        visibles = [v for v in reels if v.get("created_time", "")[:10] >= FB_VISIBLE_DESDE]
        if len(visibles) >= 10:
            out["fb_mal"] = [f"{_corto(v.get('description'))} ({v['insights']['post_video_followers']} seguidores)"
                             for v in visibles[-5:]]

    def total(p):
        return ((p.get("reactions") or {}).get("summary", {}).get("total_count", 0)
                + (p.get("comments") or {}).get("summary", {}).get("total_count", 0)
                + (p.get("shares") or {}).get("count", 0))
    fb = [p for p in (r.get("facebook") or {}).get("posts", [])
          if p.get("status_type") == "added_video" and hace75 <= p.get("created_time", "")[:10] <= hace2]
    fb.sort(key=lambda p: -total(p))
    if len(fb) >= 8:
        out["fb_bien"] = [f"{_corto(p.get('message'))} ({total(p)} interacciones)" for p in fb[:8]]
        visibles = [p for p in fb if p.get("created_time", "")[:10] >= FB_VISIBLE_DESDE]
        if len(visibles) >= 10 and "fb_mal" not in out:
            out["fb_mal"] = [f"{_corto(p.get('message'))} ({total(p)} interacciones)" for p in visibles[-5:]]
    return out or None


def bloque_ejemplos():
    """Texto con ejemplos reales de lo que funcionó y fracasó en cada red, para el editor."""
    datos = dict(SEMILLA)
    datos.update(_aprendido() or {})
    partes = []
    titulos = {"fb_seguidores": "Facebook — los videos que MÁS SEGUIDORES dieron (lo que hay que buscar para Facebook)",
               "ig_bien": "Instagram (público dominicano) — reels que MÁS funcionaron",
               "ig_mal": "Instagram — reels que FRACASARON (evita noticias así para reel)",
               "fb_bien": "Facebook (público internacional) — videos que MÁS funcionaron",
               "fb_mal": "Facebook — videos que FRACASARON"}
    for k, t in titulos.items():
        if datos.get(k):
            partes.append(t + ":\n" + "\n".join(f"- {x}" for x in datos[k]))
    return "Ejemplos reales de la cuenta:\n" + "\n\n".join(partes) + "\n\n" if partes else ""


# Lo que la gente busca AHORA en RD (Google Trends). Lo llena cada 15 minutos el repositorio público de
# Farándula (tendencias.py), que además manda las alertas por Telegram.
TENDENCIAS_URL = os.getenv("TENDENCIAS_URL", "").strip() or \
    "https://raw.githubusercontent.com/carlR3/coordenada18-farandula/main/estado/tendencias.json"


def bloque_tendencias():
    try:
        r = requests.get(TENDENCIAS_URL, timeout=15)
        r.raise_for_status()
        d = r.json()
        if dt.datetime.fromisoformat(d["actualizado"]) < dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2):
            return ""
        actuales = d.get("actuales", [])[:10]
    except Exception:  # noqa: BLE001  (sin tendencias, la ronda sigue igual)
        return ""
    if not actuales:
        return ""
    lineas = [f"- {t['tema']} ({t['busquedas']}+ búsquedas)"
              + (f": {t['noticias'][0]}" if t.get("noticias") else "") for t in actuales]
    return ("LO QUE LA GENTE ESTÁ BUSCANDO AHORA MISMO EN RD (Google). Si algún titular trata de uno de estos "
            "temas, súbele el potencial viral (8 o más) y ponlo de los primeros: llegar antes que los demás "
            "es lo que más seguidores da. EXCEPCIÓN: los resultados de partidos y juegos (NBA, MLB, fútbol, "
            "pelota invernal) son tendencia solo porque la gente busca el marcador: a esos NO les subas la nota "
            "por ser tendencia, juzgalos como cualquier otra noticia.\n" + "\n".join(lineas) + "\n\n")


def instrucciones_editor():
    return OLFATO + "\n" + CARRILES + "\n" + bloque_tendencias() + bloque_ejemplos()
