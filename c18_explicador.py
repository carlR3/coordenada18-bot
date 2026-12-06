"""Videos «Explicador» de Coordenada 18 (carpeta explicador/, Remotion).

El formato de los explicadores que pegan en RD (como el de la Operación CRIPTOX): de 60 a 110
segundos, una escena nueva cada 2 a 4 segundos, gancho en el primer segundo, la noticia contada por
partes con una pregunta en grande para cada una (¿Qué pasó? ¿De qué se le acusa? ¿Qué sigue?),
datos grandes, etiquetas, tablas, el mapa de RD con los lugares, los íconos de las redes, subtítulos
palabra por palabra y, al final, «¿Y tú qué opinas?». Todo con los colores de Coordenada 18.

1. guion(): Gemini escribe el guion por escenas (lo que se dice + qué sale en pantalla), solo con
   los datos de las fuentes y con las reglas legales (presunción de inocencia, todo atribuido).
2. render(): la voz de Emilio, los tiempos de cada palabra, las fotos de la noticia, y Remotion arma
   el video con las escenas del repertorio (explicador/src/Explicador.tsx).
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata


import c18_reel
import c18_video

AQUI = os.path.dirname(os.path.abspath(__file__))
CARPETA = os.path.join(AQUI, "explicador")
VELOCIDAD = "+12%"
VELOCIDAD_MAX = "+22%"
MAX_SEG = 115.0
TIPOS = ("foto", "numero", "etiquetas", "pregunta", "tabla", "mapa", "redes", "video", "cierre")
CIERRE = "¿Y tú qué opinas? Déjanos tu comentario."


def log(*a):
    print(*a, flush=True)


def _norm(t):
    if isinstance(t, dict):  # a veces Gemini manda {"nombre": ...} en vez del nombre
        t = t.get("nombre") or t.get("name") or t.get("red") or t.get("texto") or ""
    t = unicodedata.normalize("NFD", str(t or "").lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in t if unicodedata.category(c) != "Mn"))


with open(os.path.join(CARPETA, "src", "mapa_rd.json"), encoding="utf-8") as _f:
    MAPA = json.load(_f)
LUGARES = {_norm(n): (n, xy) for n, xy in MAPA["ciudades"].items()}


# ----------------------------------------------------------------------------- palabras en pantalla
# Como hacen los explicadores que pegan: las palabras que las plataformas castigan salen con asterisco
# en pantalla (la voz las dice completas).
_CENSURA = [
    (r"\b(dr)o(gas?)\b", r"\1*\2"), (r"\b(marihu)a(na)\b", r"\1*\2"), (r"\b(coca)í(na)\b", r"\1*\2"),
    (r"\b(arm)a(s)\b", r"\1*\2"), (r"\b(asesin)a(t?os?|d[oa]s?)\b", r"\1*\2"), (r"\b(suic)i(dios?)\b", r"\1*\2"),
    (r"\b(viol)a(ci[oó]n|d[oa]r?)\b", r"\1*\2"), (r"\b(lav)a(do|ba|ban)\b", r"\1*\2"), (r"\b(traf)i(ca\w*)\b", r"\1*\2"),
    (r"\b(narcotr)á(fico)\b", r"\1*\2"), (r"\b(cad)á(ver(es)?)\b", r"\1*\2"), (r"\b(sic)a(rios?)\b", r"\1*\2"),
    (r"\b(tab)a(cos)\b", r"\1*\2"), (r"\b(bal)a(cera|zos?|eado|eada)\b", r"\1*\2"), (r"\b(mu)e(rt[oe]s?)\b", r"\1*\2"),
]


def censurar(texto):
    t = str(texto or "")
    for patron, cambio in _CENSURA:
        t = re.sub(patron, cambio, t, flags=re.I)
    return t


# ----------------------------------------------------------------------------- guion por escenas

SISTEMA_GUION = """Eres el guionista de los videos «Explicador» de Coordenada 18, un periódico digital dominicano. Haces explicadores de noticias para Reels y TikTok que la gente ve hasta el final: claros, con ritmo, con sabor dominicano y nada robóticos, como si se lo contaras a un pana que no sabe nada del tema.

Así son los explicadores que pegan en RD (aprende de este ejemplo de estructura, no de su tema):
«¿Recuerdan este tema? [la canción famosa del artista] Más de 230 millones de vistas. Hoy el Ministerio Público no lo busca para un concierto: lo incluye entre ocho personas requeridas en la Operación CRIPTOX. Atención: está buscado, no detenido. Se presume inocente. ¿De qué se le acusa? Según el comunicado oficial... Eso dice el expediente. Todavía no hay condena. ¿Cómo operaban, presuntamente? Vendían por Instagram, TikTok, WhatsApp y Telegram... Este lunes hicieron 30 allanamientos en Santo Domingo, Baní, Santiago e Higüey... ¿El estatus, hoy? ... ¿Qué dice la ley? ... Nada de esto es una sentencia. ¿Y tú qué opinas? Déjanos tu comentario.»

Reglas del guion:
- Arranca con un GANCHO de 1 o 2 frases: una pregunta que conecte con lo que la gente ya conoce, un dato que sorprenda o el giro de la historia. Nunca empieces con «hoy te contamos», «en el día de hoy» ni saludos.
- Cuenta la historia completa por partes. Cada parte arranca con una pregunta corta que sale en grande en pantalla: «¿Qué pasó?», «¿Quién es?», «¿De qué se le acusa?», «¿Cómo pasó?», «¿Qué dicen las autoridades?», «¿El estatus, hoy?», «¿Qué viene ahora?», «¿Qué dice la ley?» (las que apliquen a esta noticia).
- Frases cortas, de habla, con energía. Nada de «cabe destacar», «en ese sentido», «dicho esto».
- Solo datos de las fuentes que te paso: nombres, cifras, lugares, fechas, leyes. No inventes nada. Si una ley o pena no está en las fuentes, no la menciones.
- Presunción de inocencia y atribución: «según el Ministerio Público», «presuntamente», «eso dice el expediente», «se presume inocente», «eso lo decide un juez». Nunca des a nadie por culpable sin condena. Eso vale también para el gancho: si habla de un delito, va en condicional o atribuido («¿Y si te dijera que, según el Ministerio Público, …?»).
- Nada de datos de menores ni de víctimas de violencia sexual.
- Tono neutral: cuentas, no opinas.
- Termina siempre con: «¿Y tú qué opinas? Déjanos tu comentario.»
- En total, de 200 a 300 palabras (de 75 a 110 segundos).

- Cifras y dinero en "texto" escritos para leerse en voz alta: «28,800 millones de pesos», «800 mil dólares» (nada de «RD$» ni «US$» en lo que se dice; en pantalla sí).

Escenas: divide el guion en 22 a 34 escenas. Cada escena es UNA frase corta narrada (de 4 a 14 palabras) y lo que sale en pantalla mientras se dice.
- TODAS las escenas llevan algo escrito en pantalla (salvo las de video, que pueden ir limpias): un título, un dato, una etiqueta, una tabla. Lo de pantalla es corto y fuerte (de 1 a 6 palabras), no repite la frase entera: es la idea clave (un nombre, una cifra, un hecho).
- Al menos la mitad de las escenas son gráficas (numero, etiquetas, pregunta, tabla, mapa, redes): así el video no depende de las fotos.
- Nunca dos escenas seguidas del mismo tipo ni con la misma foto.
- La escena 1 es de tipo "foto" o "numero" y lo de pantalla es el gancho mismo, corto y fuerte (por ejemplo «DR*GAS POR INSTAGRAM» o «230 MILLONES DE VISTAS»), nunca una pregunta de sección como «¿Qué pasó?»."""

ESQUEMA = """Tipos de escena (usa los campos de cada tipo):
- "foto": una foto de la noticia en movimiento. Campos: "titulo" (1 a 6 palabras, opcional), "antes" (opcional, 1 a 4 palabras arriba del título), "despues" (opcional), "tarjeta": {"etiqueta": "HOY" o "SEGÚN EL MP" o similar, "texto": "frase corta de contexto"} (opcional), "foto": número de foto (0 a N-1).
- "numero": un dato en grande. Campos: "numero" (por ejemplo "230", "RD$28,800", "30"), "arriba" (por ejemplo "MÁS DE"), "abajo" (por ejemplo "MILLONES DE VISTAS"), "foto" (opcional).
- "etiquetas": de 1 a 3 sellos grandes. Campos: "titulo" (opcional), "etiquetas": [{"texto": "BUSCADO, NO DETENIDO", "color": "rojo" | "verde" | "amarillo" | "azul" | "gris"}]. Verde para «SE PRESUME INOCENTE», rojo para lo grave, amarillo para lo que falta por saberse.
- "pregunta": la pregunta de cada parte, sola en grande. Campos: "titulo" (por ejemplo "¿DE QUÉ SE LE ACUSA?").
- "tabla": de 2 a 5 filas que se van llenando. Campos: "titulo", "filas": [{"etiqueta": "...", "valor": "..."}].
- "mapa": el mapa de RD con los lugares marcados. Campos: "titulo" (por ejemplo "30 ALLANAMIENTOS"), "lugares": nombres de esta lista: LISTA_LUGARES.
- "redes": íconos de redes sociales. Campos: "titulo", "redes": de estas: Instagram, TikTok, WhatsApp, Telegram, Facebook, X, YouTube.
- "video": VIDEO_DISPONIBLE Campos: "titulo" (opcional).
- "cierre": la última escena, con la pregunta para comentar. Sin campos.

Cada escena lleva además "texto" (lo que se dice) y, si aplica, "fuente" (quién lo dice o de dónde sale el dato, por ejemplo "Fuente: Ministerio Público", máximo 5 palabras).

Responde solo con JSON:
{"claves": ["de 2 a 5 palabras sueltas del guion que se resaltan en los subtítulos (nombres, cifras clave)"],
 "escenas": [{"tipo": "...", "texto": "...", ...campos del tipo...}]}"""


def guion(noticia, articulos, nota, gemini, n_fotos=1, hay_video=False, contexto=""):
    """Devuelve {"escenas": [...], "claves": [...]} con el guion por escenas, ya revisado."""
    fuentes = "\n\n".join(f"### {a['medio']}: {a.get('titulo', '')}\n{(a.get('texto') or '')[:3500]}" for a in articulos)
    lugares = ", ".join(sorted(MAPA["ciudades"].keys()))
    esquema = (ESQUEMA.replace("LISTA_LUGARES", lugares)
               .replace("N-1", str(max(0, n_fotos - 1)))
               .replace("VIDEO_DISPONIBLE", "un pedazo del video real de la noticia (úsalo 2 o 3 veces, en las escenas más fuertes; "
                        "sin título o con uno muy corto para que se vea el video)." if hay_video
                        else "NO hay video para esta noticia: no uses este tipo."))
    prompt = (f"Noticia: {nota.get('titulo_limpio') or noticia.get('tema')}\n"
              f"Categoría: {nota.get('categoria', 'NACIONALES')}\n"
              f"Hay {n_fotos} foto(s) de la noticia (numeradas desde 0).\n\n"
              f"Fuentes de la noticia (lo que se afirma del hecho sale SOLO de aquí):\n{fuentes[:9000]}\n\n"
              + (f"Antecedentes y contexto buscados en la web (úsalos para el gancho, para explicar quién es quién, "
                 f"qué pasó antes y qué dice la ley; no para afirmar nada nuevo del hecho):\n{contexto[:3500]}\n\n"
                 if contexto else "")
              + esquema)
    def pedir(texto_prompt, temp):
        d = gemini(texto_prompt, sistema=SISTEMA_GUION, temperatura=temp)
        if isinstance(d, list):
            d = next((x for x in d if isinstance(x, dict)), {})
        d = d or {}
        esc = limpiar_escenas(d.get("escenas") or [], n_fotos, hay_video)
        cl = [str(c).strip() for c in (d.get("claves") or []) if str(c).strip()][:5]
        return esc, cl, sum(len(e["texto"].split()) for e in esc)

    escenas, claves, palabras = pedir(prompt, 0.7)
    log(f"    guion: {len(escenas)} escenas, {palabras} palabras")
    if palabras < 180 or len(escenas) < 16:  # muy corto: no se entiende la historia; se pide completo
        try:
            e2, c2, p2 = pedir(prompt + f"\n\nYa escribiste este guion, pero quedó corto ({len(escenas)} escenas, {palabras} "
                               "palabras) y así no se entiende la historia. Reescríbelo completo con 22 a 32 escenas y 200 a "
                               "300 palabras: agrega quién es quién, qué pasó antes, cómo pasó, qué dice cada parte y qué "
                               "sigue, con los datos de las fuentes (sin rellenar con frases vacías).\n"
                               + json.dumps({"escenas": _para_gemini(escenas)}, ensure_ascii=False)
                               + "\nCada escena nueva lleva sus campos de pantalla completos, como dice la lista de tipos.", 0.7)
            log(f"    guion alargado: {len(e2)} escenas, {p2} palabras")
            if p2 > palabras:
                escenas, claves, palabras = e2, c2 or claves, p2
        except Exception as e:  # noqa: BLE001
            log(f"    no se pudo alargar el guion ({e})")
    if len(escenas) < 9 or palabras < 90:
        raise RuntimeError(f"el guion salió muy corto ({len(escenas)} escenas, {palabras} palabras)")
    # segunda pasada: un editor revisa datos, atribuciones, gancho y ortografía
    try:
        r = gemini(REVISION + "\n\nFUENTES:\n" + fuentes[:9000]
                   + ("\n\nCONTEXTO DE LA WEB:\n" + contexto[:3500] if contexto else "")
                   + "\n\nGUION (JSON):\n" + json.dumps({"claves": claves, "escenas": _para_gemini(escenas)},
                                                          ensure_ascii=False),
                   sistema=SISTEMA_GUION, temperatura=0.3)
        if isinstance(r, list):
            r = next((x for x in r if isinstance(x, dict)), {})
        nuevas = limpiar_escenas((r or {}).get("escenas") or [], n_fotos, hay_video)
        # la revisión no puede dejar el guion mucho más corto
        if len(nuevas) >= 9 and sum(len(e["texto"].split()) for e in nuevas) >= palabras * 0.8:
            escenas = nuevas
            claves = [str(c).strip() for c in ((r or {}).get("claves") or claves) if str(c).strip()][:5]
            for c in (r or {}).get("cambios") or []:
                log(f"    revisión del guion: {str(c)[:160]}")
    except Exception as e:  # noqa: BLE001
        log(f"    la revisión del guion falló ({e}); se usa el primero")
    escenas = completar(escenas, claves, n_fotos, " ".join((a.get("texto") or "")[:3000] for a in articulos))
    return {"escenas": escenas, "claves": claves}


REVISION = """Eres el editor jefe. Revisa este guion de un video «Explicador» antes de grabarlo y devuélvelo corregido, con la misma estructura JSON.
Revisa, en este orden:
1. Datos: cada nombre, cifra, fecha, lugar, cargo o ley tiene que estar en las FUENTES (o en el CONTEXTO DE LA WEB si es un antecedente). Lo que no esté, se quita o se corrige. Nada inventado.
2. Legal (también en el gancho y en lo de pantalla): a nadie se le da por culpable sin condena. Lo de acusaciones va atribuido («según el Ministerio Público», «presuntamente», «eso dice el expediente»). Ningún dato de menores ni de víctimas de violencia sexual.
3. Gancho: las 2 primeras escenas tienen que enganchar a un dominicano en 2 segundos (pregunta que conecta, dato que sorprende o el giro). Si son flojas o empiezan con «hoy te contamos», reescríbelas.
4. Que se entienda sin saber nada del tema: quién es quién, qué pasó, por qué importa, qué sigue.
5. Que suene hablado y dominicano, no robótico: frases cortas, sin «cabe destacar», «en ese sentido», «dicho esto», sin repetir palabras.
6. Ortografía: tildes y signos de apertura (¿ ¡) completos, cifras bien escritas.
7. Pantalla: textos cortos y fuertes, que no repiten la frase entera; tipos de escena variados; la última escena es «cierre».
Responde solo con JSON: {"claves": [...], "escenas": [...], "cambios": ["lo que corregiste, en una línea cada cosa"]}"""


def investigar(tema, texto, clave, modelos):
    """Antecedentes de la noticia buscados en Google (Gemini con búsqueda): quién es quién, qué pasó
    antes, qué dice la ley. Devuelve texto con sus fuentes, o "" si no se pudo."""
    import requests
    prompt = ("Busca en la web los antecedentes de esta noticia dominicana para explicársela a alguien que no "
              "sabe nada del tema. Quiero: quiénes son las personas o instituciones que salen (por qué son "
              "conocidas: cargos, canciones famosas con sus vistas, casos anteriores), qué pasó antes (cronología "
              "corta), cifras de contexto y qué ley o norma aplica si la noticia la menciona. Solo datos que "
              "encuentres en fuentes confiables, cada uno con el nombre de la fuente entre paréntesis. "
              "Máximo 250 palabras, en viñetas.\n\n"
              f"Noticia: {tema}\n\nLo que dicen los medios:\n{texto[:2500]}")
    cuerpo = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
              "tools": [{"google_search": {}}], "generationConfig": {"temperature": 0.2}}
    for modelo in modelos[:1]:  # la búsqueda de Google no siempre tiene cupo en el plan gratis: un intento
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                              json=cuerpo, timeout=(10, 90),
                              headers={"x-goog-api-key": clave, "Content-Type": "application/json"})
        except Exception as e:  # noqa: BLE001
            log(f"    contexto ({modelo}): {e}")
            continue
        if r.status_code != 200:
            log(f"    contexto ({modelo}) HTTP {r.status_code}: {' '.join(r.text[:160].split())}")
            continue
        try:
            partes = r.json()["candidates"][0]["content"]["parts"]
            texto_r = "".join(p.get("text", "") for p in partes if not p.get("thought")).strip()
        except (KeyError, IndexError, ValueError):
            continue
        if len(texto_r) > 80:
            return texto_r
    return ""


def _txt(v, maximo=80):
    return " ".join(str(v or "").split())[:maximo]


def limpiar_escenas(crudas, n_fotos, hay_video):
    """Deja cada escena con su tipo y sus campos en orden; lo que no sirve se convierte en foto."""
    out = []
    for e in crudas[:40]:
        if not isinstance(e, dict):
            continue
        texto = " ".join(str(e.get("texto") or "").split())
        if not texto:
            continue
        tipo = str(e.get("tipo") or "foto").strip().lower()
        if tipo not in TIPOS or (tipo == "video" and not hay_video):
            tipo = "foto"
        x = {"tipo": tipo, "texto": texto, "fuente": _txt(e.get("fuente"), 40)}
        if tipo in ("foto", "etiquetas", "pregunta", "tabla", "mapa", "redes", "video"):
            x["titulo"] = _txt(e.get("titulo"), 60)
        if tipo == "foto":
            x["antes"], x["despues"] = _txt(e.get("antes"), 40), _txt(e.get("despues"), 50)
            tj = e.get("tarjeta") if isinstance(e.get("tarjeta"), dict) else None
            if tj and _txt(tj.get("texto")):
                x["tarjeta"] = {"etiqueta": _txt(tj.get("etiqueta"), 24), "texto": _txt(tj.get("texto"), 90)}
        if tipo in ("foto", "numero", "etiquetas"):
            try:
                x["foto"] = int(e.get("foto")) % max(1, n_fotos) if e.get("foto") is not None else None
            except (TypeError, ValueError):
                x["foto"] = None
        if tipo == "numero":
            x["numero"], x["arriba"], x["abajo"] = _txt(e.get("numero"), 14), _txt(e.get("arriba"), 30), _txt(e.get("abajo"), 40)
            if not x["numero"]:
                x["tipo"] = "foto"
        if tipo == "etiquetas":
            ets = [t if isinstance(t, dict) else {"texto": t} for t in (e.get("etiquetas") or [])]
            ets = [{"texto": _txt(t.get("texto"), 40), "color": str(t.get("color") or "rojo").lower()}
                   for t in ets if _txt(t.get("texto"))][:3]
            if ets:
                x["etiquetas"] = ets
            else:
                x["tipo"] = "foto"
        if tipo == "tabla":
            filas = [f if isinstance(f, dict) else {"etiqueta": f[0], "valor": f[1] if len(f) > 1 else ""}
                     for f in (e.get("filas") or []) if isinstance(f, dict) or (isinstance(f, (list, tuple)) and f)]
            filas = [{"etiqueta": _txt(f.get("etiqueta"), 40), "valor": _txt(f.get("valor"), 24)}
                     for f in filas if _txt(f.get("etiqueta"))][:5]
            if len(filas) >= 2:
                x["filas"] = filas
            else:
                x["tipo"] = "foto"
        if tipo == "mapa":
            lugares = []
            for nombre in e.get("lugares") or []:
                hallado = LUGARES.get(_norm(nombre))
                if hallado and hallado[0] not in [l["nombre"] for l in lugares]:
                    lugares.append({"nombre": hallado[0], "x": hallado[1][0], "y": hallado[1][1]})
            if lugares:
                x["lugares"] = lugares[:8]
            else:
                x["tipo"] = "foto"
        if tipo == "redes":
            validas = {"instagram": "Instagram", "tiktok": "TikTok", "whatsapp": "WhatsApp", "telegram": "Telegram",
                       "facebook": "Facebook", "x": "X", "twitter": "X", "youtube": "YouTube"}
            redes = list(dict.fromkeys(validas[_norm(r)] for r in (e.get("redes") or []) if _norm(r) in validas))
            if redes:
                x["redes"] = redes[:6]
            else:
                x["tipo"] = "foto"
        out.append(x)
    # la última escena siempre es el cierre con la pregunta para comentar
    if not out or out[-1]["tipo"] != "cierre":
        if out and "opinas" in out[-1]["texto"].lower():
            out[-1] = {"tipo": "cierre", "texto": out[-1]["texto"], "fuente": ""}
        else:
            out.append({"tipo": "cierre", "texto": CIERRE, "fuente": ""})
    # dos escenas seguidas del mismo tipo se ven repetidas: la segunda pasa a foto con lo suyo de título
    for i in range(1, len(out)):
        x, prev = out[i], out[i - 1]
        if x["tipo"] != prev["tipo"] or x["tipo"] in ("foto", "video", "cierre"):
            continue
        if x["tipo"] == "etiquetas" and x.get("etiquetas"):
            x["titulo"] = x.get("titulo") or x["etiquetas"][0]["texto"]
        elif x["tipo"] == "numero":
            x["titulo"] = " ".join(v for v in (x.get("arriba"), x.get("numero"), x.get("abajo")) if v)
        x["tipo"] = "foto"
    # la primera escena no puede ser una pregunta de sección: es el gancho
    if out and out[0]["tipo"] in ("pregunta", "tabla", "redes", "cierre"):
        out[0]["tipo"] = "foto"
        if re.fullmatch(r"¿?\s*(qu[eé] pas[oó]|qui[eé]n(es)? (es|son)|de qu[eé] se (le|les) acusa|c[oó]mo pas[oó])\s*\??",
                        (out[0].get("titulo") or "").strip(), re.I):
            out[0]["titulo"] = ""  # completar() le pone la idea clave de la frase
    return out


def _para_gemini(escenas):
    """Las escenas tal como se le mandan a Gemini para revisarlas (sin tiempos; lugares por nombre)."""
    out = []
    for e in escenas:
        x = {k: v for k, v in e.items() if k not in ("ini", "fin") and v not in (None, "", [], {})}
        if x.get("lugares"):
            x["lugares"] = [l["nombre"] for l in x["lugares"]]
        out.append(x)
    return out


_VACIAS = set("""a al ante bajo con contra de del desde durante e el en entre esta este esto hacia hasta la las le les lo
los más mas mediante no o para pero por que qué se sin sobre su sus también tras un una uno unos y ya fue son era
es ha han hay muy tiene tienen como cómo cuando donde ese esa eso""".split())


def _titulo_de(texto, claves, recientes):
    """Lo que sale en pantalla cuando Gemini dejó una escena sin nada: una clave, una cifra o un nombre propio
    de la frase (que no se haya usado en las escenas de al lado)."""
    plano = " ".join(texto.split())
    for c in claves:
        if c and _norm(c) in _norm(plano) and c.upper() not in recientes:
            return c.upper()
    m = re.search(r"(?:RD\$|US\$|\$)?\d[\d.,]*(?:\s*%)?(?:\s+(?:millones|mil)\b)?(?:\s+(?:de\s+)?[a-záéíóúñ]{3,})?",
                  plano, re.I)
    if m and len(m.group(0).strip()) >= 2:
        return m.group(0).strip().upper()
    palabras = plano.split()
    propios = []
    for i, w in enumerate(palabras):
        limpia = w.strip("¿?¡!.,;:«»\"'()")
        if i and limpia[:1].isupper() and limpia.lower() not in _VACIAS:
            propios.append(limpia)
        elif propios:
            break
    if propios and len(" ".join(propios)) >= 5 and " ".join(propios).upper() not in recientes:
        return " ".join(propios[:4]).upper()
    return ""  # sin una idea clave clara, mejor la foto limpia que un título armado con palabras sueltas


MAX_PALABRAS_FOTO = 11     # una foto quieta más de 4 segundos aburre
MAX_PALABRAS_GRAFICA = 16  # las escenas gráficas se animan por dentro (cifras que suben, etiquetas, pines)


def _claves_de_pantalla(e):
    partes = [e.get("titulo"), e.get("numero"), e.get("arriba"), e.get("abajo")]
    partes += [t.get("texto") for t in e.get("etiquetas") or []]
    partes += [l.get("nombre") for l in e.get("lugares") or []]
    partes += [f.get("etiqueta") for f in e.get("filas") or []] + list(e.get("redes") or [])
    return {_norm(w) for p in partes if p for w in str(p).split() if len(_norm(w)) >= 3 or _norm(w).isdigit()}


def partir_largas(escenas):
    """Una escena muy larga se parte en dos para que el video no se quede quieto. En las de foto o video, la segunda
    mitad sale como foto con su propia idea clave; en las gráficas, lo gráfico se queda con la mitad que lo dice
    (la cifra, la etiqueta, los lugares) y la otra mitad sale como foto."""
    out = []
    for e in escenas:
        palabras = e["texto"].split()
        grafica = e["tipo"] not in ("foto", "video", "cierre")
        tope = MAX_PALABRAS_GRAFICA if grafica else MAX_PALABRAS_FOTO
        if len(palabras) <= tope or e["tipo"] == "cierre" or not out:  # el gancho (la primera) no se parte
            out.append(e)
            continue
        mitad = len(palabras) / 2
        cortes = [i for i in range(3, len(palabras) - 3)
                  if palabras[i - 1][-1] in ",;:.?!" or palabras[i].lower() in ("y", "pero", "porque", "mientras", "aunque",
                                                                                "tras", "luego", "después", "donde", "que")]
        cortes = [c for c in cortes if c >= 5 and len(palabras) - c >= 5]
        if not cortes and len(palabras) < 14:
            out.append(e)
            continue
        i = min(cortes, key=lambda c: abs(c - mitad)) if cortes else int(mitad)
        a, b = " ".join(palabras[:i]), " ".join(palabras[i:])
        foto = {"tipo": "foto", "titulo": "", "fuente": e.get("fuente", ""), "foto": None}
        if e["tipo"] == "video":
            out += [{**e, "texto": a}, {**e, "texto": b, "titulo": ""}]
        elif grafica:
            claves = _claves_de_pantalla(e)
            en_a = sum(1 for w in a.split() if _norm(w) in claves)
            en_b = sum(1 for w in b.split() if _norm(w) in claves)
            out += [{**e, "texto": a}, {**foto, "texto": b}] if en_a >= en_b else [{**foto, "texto": a}, {**e, "texto": b}]
        else:
            # la segunda mitad: otra foto; lo de pantalla, el suyo propio si tiene una idea clave, si no el mismo
            out += [{**e, "texto": a}, {**foto, "texto": b, "heredar": {k: e.get(k) for k in ("titulo", "antes", "despues", "tarjeta")}}]
    return out


def preguntas_dichas(escenas):
    """Como en los explicadores que pegan: la pregunta de cada parte se DICE mientras sale en pantalla.
    Si la voz no la dice, se le agrega; lo que viene después de la pregunta sale en otra escena (foto).
    Y el gancho no puede ser una cifra que la voz no menciona."""
    out = []
    for e in escenas:
        if e["tipo"] == "pregunta" and (e.get("titulo") or "").strip():
            q = e["titulo"].strip().strip("¿?").strip()
            if q.isupper():
                q = q.lower()
            q = "¿" + q[:1].upper() + q[1:] + "?"
            if _norm(q) not in _norm(e["texto"]):
                e["texto"] = q + " " + e["texto"]
            m = re.match(r"(.*?\?)\s+(.+)$", e["texto"])
            if m and len(m.group(2).split()) >= 3:
                out += [{**e, "texto": m.group(1)},
                        {"tipo": "foto", "texto": m.group(2), "titulo": "", "fuente": e.get("fuente", ""), "foto": None}]
                continue
        out.append(e)
    if out and out[0]["tipo"] == "numero":
        digitos = re.sub(r"\D", "", out[0].get("numero") or "")
        if digitos and digitos not in re.sub(r"[^\d ]", "", out[0]["texto"]).replace(" ", ""):
            out[0]["tipo"] = "foto"
            out[0]["titulo"] = " ".join(v for v in (out[0].get("arriba"), out[0].get("abajo")) if v) or out[0]["numero"]
    return out


def completar(escenas, claves, n_fotos, texto_fuentes=""):
    """Arreglos que no dependen de Gemini:
    - ninguna escena de foto se queda sin nada en pantalla;
    - las fotos se reparten para que no salga la misma dos veces seguidas;
    - si la noticia es de un caso (acusados, arrestos, investigación) y el guion no lo dice, antes del cierre
      sale «SE PRESUME INOCENTE»."""
    escenas[:] = partir_largas(preguntas_dichas(escenas))
    recientes = []
    for e in escenas:
        tj = e.get("tarjeta")
        if tj and _norm(tj.get("etiqueta")) == _norm(e.get("titulo")):
            tj["etiqueta"] = ""  # la etiqueta de la tarjeta no repite el título
        if tj and _norm(tj.get("texto")) == _norm(e.get("titulo")):
            e.pop("tarjeta")
        heredado = e.pop("heredar", None)
        if e["tipo"] == "foto" and not (e.get("titulo") or e.get("antes") or e.get("despues") or e.get("tarjeta")):
            e["titulo"] = _titulo_de(e["texto"], claves, recientes[-2:])
            if not e["titulo"] and heredado:
                e.update({k: v for k, v in heredado.items() if v})
        recientes.append((e.get("titulo") or "").upper())
    # fotos: cada escena que usa foto toma la siguiente de la rueda, salvo que Gemini haya escogido una distinta
    # de la anterior
    usa_foto = ("foto", "numero", "etiquetas", "pregunta", "redes")
    anterior, rueda = None, 0
    for e in escenas:
        if e["tipo"] not in usa_foto or n_fotos <= 0:
            continue
        f = e.get("foto")
        if not isinstance(f, int) or f == anterior or n_fotos == 1:
            f = rueda % n_fotos
            if f == anterior and n_fotos > 1:
                rueda += 1
                f = rueda % n_fotos
            rueda += 1
        e["foto"] = f
        anterior = f
    # presunción de inocencia en los casos
    caso = re.search(r"acusad|imputad|arrest|detenid|apresad|allanamient|investigaci|medida de coerci|"
                     r"ministerio p[uú]blico|fiscal", texto_fuentes + " " + " ".join(e["texto"] for e in escenas), re.I)
    dicho = re.search(r"presun|se presume|inocen|ning[uú]n juez|no hay condena|sentencia", " ".join(
        e["texto"] for e in escenas), re.I)
    if caso and not dicho and escenas:
        escenas.insert(len(escenas) - 1 if escenas[-1]["tipo"] == "cierre" else len(escenas), {
            "tipo": "etiquetas", "texto": "Ojo: nada de esto es una sentencia. Todos se presumen inocentes.",
            "titulo": "", "fuente": "", "foto": None,
            "etiquetas": [{"texto": "NO HAY SENTENCIA", "color": "amarillo"},
                          {"texto": "SE PRESUMEN INOCENTES", "color": "verde"}]})
    return escenas


# ----------------------------------------------------------------------------- preparar el proyecto

_LISTO = []


def asegurar():
    """Instala Remotion y pone en explicador/public la letra, el logo y los sonidos."""
    if _LISTO:
        return
    publico = os.path.join(CARPETA, "public")
    for sub in ("fonts", "sfx"):
        os.makedirs(os.path.join(publico, sub), exist_ok=True)
    if not os.path.isdir(os.path.join(CARPETA, "node_modules", "remotion")):
        log("    instalando Remotion para el explicador…")
        orden = ["npm", "ci"] if os.path.isfile(os.path.join(CARPETA, "package-lock.json")) else ["npm", "install"]
        r = subprocess.run(orden + ["--no-audit", "--no-fund"], cwd=CARPETA, capture_output=True, text=True, timeout=400)
        if r.returncode != 0:
            raise RuntimeError("no se pudo instalar Remotion: " + (r.stderr or r.stdout)[-400:])
    anton = os.path.join(CARPETA, "node_modules", "@fontsource", "anton", "files", "anton-latin-400-normal.woff2")
    for origen, destino in [(os.path.join(AQUI, "c18_fonts", "Montserrat.ttf"), "fonts/Montserrat.ttf"),
                            (anton, "fonts/Anton.woff2"), (os.path.join(AQUI, "logo_c18.png"), "logo_c18.png")]:
        if not os.path.exists(os.path.join(publico, destino)):
            shutil.copy(origen, os.path.join(publico, destino))
    for nombre, (fuente, filtro) in c18_reel.SONIDOS.items():
        destino = os.path.join(publico, "sfx", nombre)
        if not os.path.exists(destino):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", fuente, "-af", filtro,
                            "-ac", "2", destino], check=True, timeout=60)
    if not os.getenv("REMOTION_BROWSER") and not shutil.which("google-chrome") and shutil.which("sudo"):
        subprocess.run("sudo apt-get update -qq && sudo apt-get install -y -qq libnss3 libdbus-1-3 libatk1.0-0 libgbm-dev "
                       "libxrandr2 libxkbcommon-dev libxfixes3 libxcomposite1 libxdamage1 libpango-1.0-0 libcairo2 "
                       "libcups2 libatk-bridge2.0-0 && (sudo apt-get install -y -qq libasound2t64 || "
                       "sudo apt-get install -y -qq libasound2)", shell=True, capture_output=True, timeout=300)
    if not os.getenv("REMOTION_BROWSER"):
        r = subprocess.run(["npx", "remotion", "browser", "ensure"], cwd=CARPETA, capture_output=True, text=True,
                           timeout=300)
        if r.returncode != 0:
            raise RuntimeError("no se pudo bajar el navegador de Remotion: " + (r.stderr or r.stdout)[-400:])
    _LISTO.append(True)


# ----------------------------------------------------------------------------- voz y tiempos

def preparar_voz(texto, carpeta):
    """(audio, palabras con tiempos, duración) con la voz de Emilio; si falla, la de Gemini."""
    mp3 = os.path.join(carpeta, "voz.mp3")
    try:
        limites = asyncio.run(c18_video._edge(texto, mp3, VELOCIDAD))
        dur = c18_video.duracion(mp3)
        if dur > MAX_SEG:
            limites = asyncio.run(c18_video._edge(texto, mp3, VELOCIDAD_MAX))
            dur = c18_video.duracion(mp3)
        if os.path.getsize(mp3) < 2000:
            raise RuntimeError("la voz de Microsoft no devolvió audio")
        palabras = c18_reel.alinear(texto, limites) if len(limites) >= len(texto.split()) * 0.6 else []
        if not palabras:
            palabras = [{"t": t, "ini": round(a, 3), "fin": round(b, 3)} for t, a, b in c18_video.tiempos_aproximados(texto, dur)]
        log(f"    voz: Emilio ({dur:.1f} s)")
        return mp3, palabras, dur
    except Exception as e:  # noqa: BLE001
        log(f"    voz de Microsoft falló: {e}")
    wav = os.path.join(carpeta, "voz.wav")
    c18_video.voz_gemini(texto, wav)
    dur = c18_video.duracion(wav)
    return wav, [{"t": t, "ini": round(a, 3), "fin": round(b, 3)} for t, a, b in c18_video.tiempos_aproximados(texto, dur)], dur


def tiempos_de_escenas(escenas, palabras, dur):
    """Cada escena empieza cuando se dice su primera palabra (un poquito antes)."""
    k = 0
    for e in escenas:
        n = len(e["texto"].split())
        e["ini"] = 0.0 if k == 0 else max(0.0, palabras[min(k, len(palabras) - 1)]["ini"] - 0.12)
        k += n
    for i, e in enumerate(escenas):
        e["fin"] = escenas[i + 1]["ini"] if i + 1 < len(escenas) else dur + 1.2
    return escenas


# ----------------------------------------------------------------------------- render

def _foto(img, carpeta, n):
    img = img.convert("RGB")
    img.thumbnail((1600, 1600))
    nombre = f"foto{n}.jpg"
    img.save(os.path.join(carpeta, nombre), "JPEG", quality=90)
    return nombre


def preparar(escenas, claves, fotos, nota, run, clip=None, voz=None):
    """Deja en la carpeta run (dentro de explicador/public) la voz, las fotos, el clip y props.json.
    Devuelve (ruta de props.json, duración de la voz)."""
    rel = os.path.basename(run)
    texto = " ".join(e["texto"] for e in escenas)
    audio, palabras, dur = voz if voz else preparar_voz(texto, run)
    if voz and audio and os.path.dirname(os.path.abspath(audio)) != os.path.abspath(run):
        shutil.copy(audio, os.path.join(run, os.path.basename(audio)))
    tiempos_de_escenas(escenas, palabras, dur)
    lista = [{"src": f"{rel}/{_foto(img, run, n)}", "fx": fx, "fy": fy} for n, (img, fx, fy) in enumerate(fotos[:6])]
    video_rel = None
    if clip:
        shutil.copy(clip[0], os.path.join(run, "clip.mp4"))
        video_rel = f"{rel}/clip.mp4"
    pantalla, usado = [], 0.0
    for e in escenas:
        x = {k: v for k, v in e.items() if k != "texto"}
        for campo in ("titulo", "antes", "despues", "numero", "arriba", "abajo"):
            if x.get(campo):
                x[campo] = censurar(x[campo])
        if x.get("tarjeta"):
            x["tarjeta"] = {k: censurar(v) for k, v in x["tarjeta"].items()}
        if x.get("etiquetas"):
            x["etiquetas"] = [{**t, "texto": censurar(t["texto"])} for t in x["etiquetas"]]
        if x.get("filas"):
            x["filas"] = [{"etiqueta": censurar(f["etiqueta"]), "valor": censurar(f["valor"])} for f in x["filas"]]
        if x["tipo"] == "video":
            # cada escena de video sigue donde se quedó la anterior (sin pasarse del corte escogido)
            ini, largo = (clip[1], clip[2] if len(clip) > 2 else 30.0) if clip else (0, 30.0)
            x["video"], x["video_ini"] = video_rel, round(ini + (usado % max(3.0, largo - 2)), 2)
            x["video_fx"] = clip[3] if clip and len(clip) > 3 else 0.5
            if not x.get("fuente") and (nota.get("clip") or {}).get("red"):
                x["fuente"] = "Video: " + re.sub(r"\s*\(.*?\)", "", nota["clip"]["red"])[:30]
            usado += e["fin"] - e["ini"]
        pantalla.append(x)
    props = {
        "voz": f"{rel}/{os.path.basename(audio)}" if audio else None,
        "fotos": lista,
        "palabras": [{**p, "t": censurar(p["t"])} for p in palabras],
        "escenas": pantalla,
        "claves": claves,
        "categoria": nota.get("categoria", "NACIONALES"),
        "musica": os.getenv("REEL_MUSICA", "si").strip().lower() not in ("no", "0", "false"),
        "duracion": round(dur + 1.2, 2),
    }
    ruta_props = os.path.join(run, "props.json")
    with open(ruta_props, "w", encoding="utf-8") as f:
        json.dump(props, f, ensure_ascii=False)
    return ruta_props, dur


def _navegador():
    b = os.getenv("REMOTION_BROWSER", "").strip()
    return [f"--browser-executable={b}"] if b else []


def render(escenas, claves, fotos, nota, salida, clip=None, voz=None):
    """escenas y claves: de guion(). fotos: [(imagen PIL, foco_x, foco_y)]. clip: (ruta, segundo de inicio,
    largo del corte, foco_x) del video real, si lo hay. voz: (audio, palabras, duración) ya hecha (para pruebas).
    Devuelve (ruta del video, duración)."""
    asegurar()
    run = tempfile.mkdtemp(prefix="run_", dir=os.path.join(CARPETA, "public"))
    try:
        ruta_props, dur = preparar(escenas, claves, fotos, nota, run, clip, voz)
        cmd = ["npx", "remotion", "render", "src/index.ts", "Explicador", os.path.abspath(salida),
               f"--props={ruta_props}", f"--concurrency={os.cpu_count() or 2}", "--crf=24",
               "--x264-preset=veryfast", "--log=error"] + _navegador()
        log(f"    armando el explicador ({len(escenas)} escenas, {len(fotos[:6])} foto(s), {dur:.0f} s de voz)…")
        r = subprocess.run(cmd, cwd=CARPETA, capture_output=True, text=True, timeout=1500)
        if r.returncode != 0 or not os.path.exists(salida):
            raise RuntimeError(("Remotion: " + (r.stderr or r.stdout)[-600:]).strip())
    finally:
        shutil.rmtree(run, ignore_errors=True)
    if os.path.getsize(salida) > 18_000_000:  # Telegram deja bajar hasta 20 MB
        menor = salida.replace(".mp4", "_c.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", salida, "-c:v", "libx264", "-preset", "veryfast",
                        "-crf", "29", "-c:a", "copy", "-movflags", "+faststart", menor], check=True)
        os.replace(menor, salida)
    return salida, c18_video.duracion(salida)


def fotogramas(escenas, claves, fotos, nota, salida_jpg, voz=None, ancho=270, clip=None):
    """Hoja de prueba sin renderizar el video: un fotograma a mitad de cada escena (con Remotion still)."""
    from PIL import Image
    asegurar()
    run = tempfile.mkdtemp(prefix="run_", dir=os.path.join(CARPETA, "public"))
    try:
        ruta_props, _ = preparar(escenas, claves, fotos, nota, run, clip, voz)
        paquete = os.path.join(tempfile.gettempdir(), "explicador_bundle")
        shutil.rmtree(paquete, ignore_errors=True)
        subprocess.run(["npx", "remotion", "bundle", "src/index.ts", f"--out-dir={paquete}", "--log=error"],
                       cwd=CARPETA, capture_output=True, timeout=300, check=True)
        cuadros = []
        for i, e in enumerate(escenas):
            f = int(((e["ini"] + min(e["fin"], e["ini"] + 3.0)) / 2) * 30)
            png = os.path.join(run, f"f{i}.png")
            subprocess.run(["npx", "remotion", "still", paquete, "Explicador", png, f"--props={ruta_props}",
                            f"--frame={f}", "--log=error"] + _navegador(), cwd=CARPETA, capture_output=True, timeout=300)
            if os.path.exists(png):
                im = Image.open(png).convert("RGB")
                cuadros.append(im.resize((ancho, int(im.height * ancho / im.width))))
        if not cuadros:
            raise RuntimeError("no salió ningún fotograma")
        cols = min(6, len(cuadros))
        filas = (len(cuadros) + cols - 1) // cols
        w, h = cuadros[0].size
        hoja = Image.new("RGB", (cols * (w + 8) + 8, filas * (h + 8) + 8), "white")
        for i, im in enumerate(cuadros):
            hoja.paste(im, (8 + (i % cols) * (w + 8), 8 + (i // cols) * (h + 8)))
        hoja.save(salida_jpg, quality=85)
    finally:
        shutil.rmtree(run, ignore_errors=True)
    return salida_jpg
