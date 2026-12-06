"""
Claves normalizadas de sellos y artistas, para juntar variantes del mismo
nombre: «Warp», «Warp Records» y «http://warp.net/» son la clave «warp»;
«Domino Recording Co.» es «domino»; «Ninja Tune» y «ninjatune.net», «ninjatune».

Discogs desambigua con « (2)», « (3)»… al final del nombre: se quita.
"""
import re
import unicodedata

# Palabras finales que no distinguen un sello de otro (se quitan una a una).
_SUFIJOS = {
    "records", "record", "recordings", "recording", "rec", "recs", "label",
    "labels", "ltd", "limited", "inc", "llc", "gmbh", "co", "company", "corp",
    "sl", "sa", "bv", "ag", "music", "musique", "musik", "discos", "disques",
    "schallplatten", "editions", "entertainment", "group", "uk", "us", "usa",
}

# Sin sello de verdad: autoedición, promos, cosas de radio.
_BASURA = {
    "", "no", "nolabel", "notonlabel", "selfreleased", "self", "unknown", "none",
    "whitelabel", "independent", "various", "na", "unofficial", "bootleg",
}

# Multinacionales y sus sellos principales: muchos de tus artistas pasan por
# ellas, así que como sugerencia aportan poco (se pueden mostrar igualmente).
MAJORS = {
    "columbia", "sony", "sonybmg", "epic", "rca", "arista", "legacy", "emi",
    "emiamerica", "capitol", "parlophone", "virgin", "universal", "umg",
    "polydor", "island", "mercury", "decca", "interscope", "geffen",
    "defjam", "motown", "verve", "deutschegrammophon", "philips", "fontana",
    "aandm", "warner", "warnerbros", "wea", "atlantic", "elektra", "reprise",
    "sire", "asylum", "rhino", "eastwest", "londonrecords", "london", "cbs",
    "bmg", "ariola", "hispavox", "zafiro", "dro", "harvest", "liberty",
    "unitedartists", "mca", "abc", "chrysalis",
}

_NO_ALNUM = re.compile(r"[^a-z0-9]+")
_DISAMBIG = re.compile(r"\s*\(\d+\)\s*$")
_URL = re.compile(r"^(?:https?://)?(?:www\.)?([^/\s]+?)\.[a-z]{2,6}(?:/.*)?$", re.I)


def _plano(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return texto.lower().replace("&", " and ")


_DISAMBIG_DENTRO = re.compile(r"\s*\(\d+\)(?=\s|,|$)")
_ANV = re.compile(r"\*(?=\s|,|$)")


def limpiar_nombre(nombre: str) -> str:
    """Nombre para mostrar: sin los « (2)» ni los «*» (variación de nombre)
    de Discogs, también dentro de colaboraciones («N Kramer* & X (3)»)."""
    nombre = _DISAMBIG_DENTRO.sub("", (nombre or "").strip())
    return _ANV.sub("", nombre).strip()


def clave_sello(nombre: str) -> str:
    """Clave del sello, o "" si no es un sello de verdad."""
    nombre = limpiar_nombre(nombre)
    if not nombre:
        return ""
    if nombre.lower().startswith("not on label"):
        return ""
    m = _URL.match(nombre)
    if m and " " not in nombre:
        nombre = m.group(1)
    palabras = [p for p in _NO_ALNUM.split(_plano(nombre)) if p]
    if palabras and palabras[0] == "the" and len(palabras) > 1:
        palabras = palabras[1:]
    while len(palabras) > 1 and palabras[-1] in _SUFIJOS:
        palabras.pop()
    clave = "".join(palabras)
    if clave in _BASURA or clave in _SUFIJOS or len(clave) < 2:
        return ""
    return clave


def clave_artista(nombre: str) -> str:
    """Clave de artista: sin acentos, «the», signos ni el « (2)» de Discogs."""
    nombre = limpiar_nombre(nombre).rstrip("*")
    palabras = [p for p in _NO_ALNUM.split(_plano(nombre)) if p]
    if palabras and palabras[0] == "the" and len(palabras) > 1:
        palabras = palabras[1:]
    return "".join(palabras)


# Filiales con nombre de la casa madre: «Warner Music France», «Universal
# Music Group International», «Sony Music Entertainment España»…
_PREFIJOS_MAJOR = ("warner", "universal", "sonymusic", "sonybmg", "emi", "bmg", "umg", "wea", "cbs", "polygram")


def es_major(clave: str) -> bool:
    return clave in MAJORS or clave.startswith(_PREFIJOS_MAJOR)


def trocear_discogs(texto: str) -> list[str]:
    """El campo `label` de Discogs junta varios sellos con «, »."""
    out = []
    for parte in (texto or "").split(", "):
        parte = parte.strip()
        if parte and parte.lower().rstrip(".") not in {"inc", "ltd", "llc", "s.l", "s.a", "co", "s.a. de c.v", "sa de cv", "s.r.l", "gmbh"}:
            out.append(parte)
    return out
