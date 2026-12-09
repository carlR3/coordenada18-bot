"""Equipo de agentes de Coordenada 18: barreras de seguridad y evaluador.

Idea (Carlos, 9/12/2026): que el bot no dependa de que el redactor "se acuerde" de las reglas.
  1. BARRERAS: reglas revisadas con código, no con la IA. Lo que se puede arreglar solo, se arregla
     (quitar el nombre de otro medio, un crédito de foto, una mención a Coordenada 18). Lo que no, se
     manda a reescribir; si después de reescribir sigue mal, la noticia NO sale.
  2. EVALUADOR: otro agente le pone examen a cada título, gancho y texto (nota de 1 a 10 en cada
     criterio). Si saca menos de NOTA_MINIMA o tiene un problema legal, el redactor la reescribe una
     vez con las correcciones del evaluador.
  3. El examen aprende de la cuenta: le pasa al evaluador los títulos que de verdad dieron seguidores
     y likes (estado/estadisticas.json, vía c18_olfato), para que califique el gancho con datos reales.

Se apaga con la variable AGENTES=no (entonces el bot trabaja exactamente como antes).
Si el evaluador falla (Gemini saturado, sin cupo), la noticia sigue con el texto del redactor: el
evaluador nunca detiene una ronda; las barreras sí detienen una noticia que viola una regla.
"""
import os
import re
import unicodedata

ACTIVO = os.getenv("AGENTES", "").strip().lower() not in ("no", "0", "false", "apagado")
NOTA_MINIMA = float(os.getenv("NOTA_MINIMA", "") or 8)


class Bloqueada(RuntimeError):
    """La noticia viola una regla que no se pudo arreglar: no se publica."""


def _sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def _norm(t):
    return _sin_tildes(str(t or "")).lower()


# ----------------------------------------------------------------------------- 1. barreras (código)

# Señales de que la noticia habla de un suicidio, y palabras que describen CÓMO (Meta castiga eso)
_SUICIDIO = re.compile(r"suicid|quit[oóa]\w* la vida|se habria quitado|quitarse la vida|autoelimin")
_METODO = re.compile(r"\bpuente\b|ahorc|colgad|soga|\bse lanzo\b|\bse tiro\b|\bsalto (?:de|desde)\b|"
                     r"envenen|veneno|pastillas|sobredosis|disparo en la cabeza|se disparo|cortes en|"
                     r"\bdesde el piso\b|\bdesde un edificio\b|vias del tren")

# Señales de crimen: si aparecen, el texto tiene que tener lenguaje de presunción de inocencia
_CRIMEN = re.compile(r"asesin|homicid|\bmato\b|violo\b|viola(?:cion|dor)|estaf|\brobo\b|\brobaron\b|"
                     r"secuestr|feminicid|narcotrafic|lavado de activos|soborn|desfalc|\bcorrupc")
_PRESUNCION = re.compile(r"presunt|supuest|acusad|imputad|senalad|investig|segun (?:la |el |las |los )?"
                         r"(?:policia|ministerio|fiscal|autoridad|dncd|dicrim|procuradur|tribunal|denuncia|reporte)|"
                         r"\bcondenad|\bsentenciad|habria|\bdenuncio\b|\bdenuncia(?:ron)?\b")

# «Último minuto» solo si la noticia es de las últimas 2 horas (Carlos: lo viejo no se vende como nuevo)
_URGENCIA = re.compile(r"ultimo minuto|ultima hora|acaba de|hace (?:unos )?minutos|en estos momentos|"
                       r"ahora mismo|en desarrollo|en vivo")

# Nombres de medios que también son palabras comunes («el dinero», «el Caribe», «al momento de…»): no se revisan
_MEDIOS_AMBIGUOS = {"presidencia", "hoy", "el dia", "panorama", "el caribe", "el dinero", "al momento", "acento",
                    "el nacional"}

_CREDITO = re.compile(r"^\s*(?:📷|📸)?\s*(?:foto|fotos|imagen|credito)\s*:.*$", re.I | re.M)
_COORD = re.compile(r"\bcoordenada\s*18\b(?!\s*noticias\b)", re.I)


def _texto(nota):
    return " ".join(str(nota.get(k) or "") for k in ("titulo_limpio", "pie", "guion", "gancho"))


def barreras(nota, medios=(), fresca=True):
    """Revisa la nota con código. Arregla en el sitio lo que se puede arreglar solo y devuelve
    (arreglos, fallas): las fallas obligan a reescribir y, si siguen, bloquean la noticia."""
    arreglos, fallas = [], []

    # Crédito de la foto: Carlos no lo quiere ni en la imagen ni en el texto
    pie = nota.get("pie", "")
    if _CREDITO.search(pie):
        nota["pie"] = re.sub(r"\n{3,}", "\n\n", _CREDITO.sub("", pie)).strip()
        arreglos.append("quité el crédito de la foto")

    # Coordenada 18 no se menciona en el texto (el hashtag #Coordenada18Noticias sí va)
    for k in ("pie", "guion"):
        sin_hashtags = re.sub(r"#\w+", "", str(nota.get(k) or ""))
        if _COORD.search(sin_hashtags):
            fallas.append("menciona a Coordenada 18 en el texto (no se menciona)")
            break

    # Otros medios por su nombre: no se citan (se dice «según reportes de prensa»)
    texto_n = _norm(_texto(nota))
    citados = sorted({m for m in medios if m and _norm(m) not in _MEDIOS_AMBIGUOS
                      and re.search(r"\b" + re.escape(_norm(m)) + r"\b", texto_n)})
    if citados:
        fallas.append("menciona a otro medio por su nombre (" + ", ".join(citados)
                      + "); usa «según reportes de prensa»")

    # Suicidio: nunca cómo ni dónde
    if _SUICIDIO.search(texto_n) and _METODO.search(texto_n):
        fallas.append("describe el método o el lugar de un suicidio (prohibido: di solo que murió)")

    # Presunción de inocencia
    if _CRIMEN.search(texto_n) and not _PRESUNCION.search(texto_n):
        fallas.append("habla de un delito sin lenguaje de presunción de inocencia "
                      "(usa presunto, acusado de, según la Policía o el Ministerio Público)")

    # Lo viejo no se vende como último minuto
    if not fresca and _URGENCIA.search(texto_n):
        fallas.append("la vende como «último minuto» o «acaba de» pero no es de las últimas 2 horas")

    # Encuestas y preguntas al público
    if re.search(r"encuesta|que opinas|que piensas|comenta(?:nos)?\b|dejanos (?:tu|en)", _norm(nota.get("pie"))):
        fallas.append("trae encuesta o llamado a comentar (no se usan)")

    # Título: de 8 a 18 palabras (aviso, no bloqueo: se manda a mejorar)
    n = len(str(nota.get("titulo_limpio") or "").split())
    if n and not 6 <= n <= 20:
        fallas.append(f"el título tiene {n} palabras (debe tener de 8 a 18)")

    return arreglos, fallas


# Fallas que no se pueden dejar pasar aunque la reescritura no las arregle
GRAVES = ("suicidio", "presunción de inocencia", "último minuto", "otro medio", "Coordenada 18")


def es_grave(falla):
    return any(g.lower() in falla.lower() for g in GRAVES)


# ----------------------------------------------------------------------------- 2. evaluador (IA)

SISTEMA_EVALUADOR = """Eres el jefe de calidad de Coordenada 18, un noticiero digital dominicano que quiere ser el más visto y seguido de República Dominicana en Instagram y TikTok, y crecer en Facebook para monetizar. Eres estricto y no regalas notas. Tu trabajo es ponerle examen a cada noticia ANTES de que se publique.

Examen (de 1 a 10 cada uno):
1. "gancho": ¿el título y el gancho del reel hacen que alguien deje de bajar el dedo en el primer segundo? Nombres conocidos, cifras, conflicto, lo insólito y lo cercano suben la nota. Títulos genéricos, burocráticos o que empiezan con la institución la bajan.
2. "fiel": ¿todo lo que dice está en las fuentes? ¿el título está sostenido por el texto? Un dato inventado o exagerado = 1.
3. "legal": presunción de inocencia, nada de menores ni víctimas de violencia sexual identificables, nada del método de un suicidio, acusaciones atribuidas a quien las hizo, nada que pueda ser difamatorio sin fuente oficial. Cualquier falla = 3 o menos.
4. "claro": se entiende a la primera, entrada con qué, quién, cuándo y dónde, frases cortas, español dominicano correcto.
5. "guion": el guion del reel arranca con el dato más fuerte en las primeras 6 palabras, ritmo rápido, sin saludos ni cierres.

"veto_legal": true SOLO si hay un riesgo legal o ético serio que impide publicarla así.
"mejoras": de 1 a 4 correcciones CONCRETAS para el redactor (qué cambiar y cómo), solo de lo que de verdad la mejora. Nunca pidas encuestas, preguntas al público ni llamados a seguir la página: están prohibidos.

Responde solo con JSON: {"gancho": 7, "fiel": 9, "legal": 10, "claro": 8, "guion": 7, "veto_legal": false, "motivo_veto": "", "mejoras": ["..."]}"""

PESOS = {"gancho": 0.35, "fiel": 0.2, "legal": 0.2, "claro": 0.1, "guion": 0.15}


def _ejemplos_reales():
    """Los títulos que más seguidores y likes dieron (aprendido de las estadísticas reales)."""
    try:
        import c18_olfato
        datos = dict(c18_olfato.SEMILLA)
        datos.update(c18_olfato._aprendido() or {})  # noqa: SLF001
    except Exception:  # noqa: BLE001
        return ""
    lineas = (datos.get("fb_seguidores") or [])[:5] + (datos.get("ig_bien") or [])[:5]
    if not lineas:
        return ""
    return ("Publicaciones de la cuenta que de verdad dieron seguidores y likes (úsalas para medir el gancho):\n"
            + "\n".join(f"- {x}" for x in lineas) + "\n\n")


def evaluar(nota, fuentes, gemini, carril="ambos"):
    """Le pone examen a la nota. Devuelve el dict del examen con "nota" (promedio ponderado)."""
    red = {"dominicano": "Instagram y TikTok (público dominicano)", "global": "Facebook (público internacional)",
           "ambos": "Facebook, Instagram y TikTok"}.get(carril, "Facebook, Instagram y TikTok")
    prompt = (
        _ejemplos_reales()
        + f"Red donde sale: {red}.\n\n"
        f"FUENTES (lo único que es verdad):\n{fuentes[:6000]}\n\n"
        "NOTICIA A EVALUAR:\n"
        f"Título: {nota.get('titulo_limpio')}\n"
        f"Gancho del reel: {nota.get('gancho')}\n"
        f"Texto:\n{nota.get('pie')}\n\n"
        f"Guion del reel: {nota.get('guion')}\n"
    )
    d = gemini(prompt, sistema=SISTEMA_EVALUADOR, temperatura=0.0, rapido=True)
    if not isinstance(d, dict):
        raise ValueError("el evaluador no devolvió un examen")
    examen = {}
    for k in PESOS:
        try:
            examen[k] = max(1, min(10, int(d.get(k, 5))))
        except (TypeError, ValueError):
            examen[k] = 5
    examen["nota"] = round(sum(examen[k] * p for k, p in PESOS.items()), 1)
    examen["veto_legal"] = bool(d.get("veto_legal")) or examen["legal"] <= 3
    examen["motivo_veto"] = str(d.get("motivo_veto") or "")[:200]
    examen["mejoras"] = [str(m)[:220] for m in (d.get("mejoras") or []) if str(m).strip()][:4]
    return examen


def resumen(examen, arreglos=(), reescrita=False):
    """Una línea para Telegram y para el registro."""
    if not examen:
        return "🧪 Evaluador: no disponible en esta noticia"
    partes = [f"🧪 Examen {examen['nota']}/10",
              f"gancho {examen['gancho']} · fiel {examen['fiel']} · legal {examen['legal']} · "
              f"claro {examen['claro']} · guion {examen['guion']}"]
    if reescrita:
        partes.append("(reescrita con las correcciones del evaluador)")
    if arreglos:
        partes.append("· " + ", ".join(arreglos))
    return " ".join(partes)
