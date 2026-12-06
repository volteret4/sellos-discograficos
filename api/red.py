"""
Red sellos ↔ artistas, en memoria (se reconstruye cada 10 minutos).

- Sellos tuyos: `albums.label` de tu colección, juntando variantes del mismo
  nombre con `claves.clave_sello`.
- Sellos de la discografía de tus artistas: `discogs_discography` (todo lo que
  Discogs tiene de cada artista tuyo, no solo lo que tienes). De ahí salen
  los sellos que aún no tienes pero por los que han pasado tus artistas.
- Escuchas (opcional, `LASTFM_DB` = lastfm_stats.db del servicio scrobbles):
  cuántas veces has escuchado a cada artista, para ordenar por lo que oyes.
"""
import json
import os
import re
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

from .claves import clave_artista, clave_sello, es_major, limpiar_nombre, trocear_discogs
from . import mb
from .db import query

_TTL = 600
LASTFM_DB = os.environ.get("LASTFM_DB", "")

# Rol de tu artista en un disco de Discogs → cómo de fuerte es el vínculo.
ROLES_PROPIOS = {"Main"}
ROLES_COLABORACION = {"Remix", "Producer", "Co-producer", "Mixed by", "DJ Mix"}
ROLES_RECOPILATORIO = {"Appearance", "TrackAppearance"}
ROLES = ROLES_PROPIOS | ROLES_COLABORACION | ROLES_RECOPILATORIO


_FMT_FUERA = {"Transcription", "Unofficial Release"}
_FMT_RECOPILATORIO = {"Comp", "Promo", "Smplr", "Mixed"}


_FMT_REEDICION = {"RE", "RM", "RP", "Unofficial"}
REEDICION_ANIOS = 20


def _partes_formato(formato: str | None) -> set[str]:
    """«CD, Album, RE + CD, Album, RE» → {"CD", "Album", "RE"}."""
    return {p.strip() for p in re.split(r"[,+]", formato or "") if p.strip()}


def _es_reedicion(formato: str | None, anio, primer: int | None) -> bool:
    partes = _partes_formato(formato)
    if partes & _FMT_REEDICION:
        return True
    try:
        anio = int(str(anio)[:4])
    except (TypeError, ValueError):
        anio = 0
    # Sin año no se puede saber si es la edición original: en Discogs los
    # discos normales vienen como «master» (sin sello), y lo que queda suelto
    # sin fecha suele ser reedición barata o rareza. Los sellos originales ya
    # los da MusicBrainz.
    if anio < 1900:
        return True
    return bool(primer) and anio - primer > REEDICION_ANIOS


_ES_URL = re.compile(r"^(https?://|www\.)|\.(com|net|org|co\.uk|de|fr|es)/?$", re.I)


def _nombre(variantes: Counter) -> str:
    """La variante más común que no sea una URL («http://warp.net/»)."""
    for v, _ in variantes.most_common():
        if not _ES_URL.search(v):
            return v
    v = variantes.most_common(1)[0][0]
    m = re.match(r"^(?:https?://)?(?:www\.)?([^/]+)", v)
    return m.group(1) if m else v


_MARCADO = [
    (re.compile(r"\[[alm]=([^\]]+)\]"), r"\1"),
    (re.compile(r"\[url=[^\]]+\](.*?)\[/url\]", re.S), r"\1"),
    (re.compile(r"\[/?[biu]\]"), ""),
    (re.compile(r"\[[almr]\d+\]"), ""),
]


def sin_marcado(texto: str | None) -> str | None:
    """Quita el marcado de Discogs: [a=Artista], [l=Sello], [b]…[/b]…"""
    if not texto:
        return texto
    for patron, cambio in _MARCADO:
        texto = patron.sub(cambio, texto)
    return re.sub(r"\s*\(\d+\)(?=[\s,.)]|$)", "", texto).strip()


def tipo_rol(rol: str, formato: str | None = None) -> str | None:
    """None: no cuenta (transcripciones de radio, piratas)."""
    partes = _partes_formato(formato)
    if partes & _FMT_FUERA:
        return None
    # Recopilatorios baratos, CD de revistas, promos: no son «su» sello.
    if partes & _FMT_RECOPILATORIO and "Album" not in partes:
        return "recopilatorio"
    if rol in ROLES_PROPIOS:
        return "propio"
    if rol in ROLES_COLABORACION:
        return "colaboracion"
    return "recopilatorio"


def _escuchas_por_artista() -> dict[str, int]:
    if not LASTFM_DB or not Path(LASTFM_DB).is_file():
        return {}
    try:
        conn = sqlite3.connect(f"file:{LASTFM_DB}?mode=ro", uri=True)
        rows = conn.execute(
            "SELECT a.name, COUNT(*) FROM scrobbles s JOIN artists a ON a.artist_id = s.artist_id GROUP BY a.artist_id"
        ).fetchall()
        conn.close()
    except sqlite3.Error:
        return {}
    out: dict[str, int] = defaultdict(int)
    for name, n in rows:
        out[clave_artista(name)] += n
    return dict(out)


class Red:
    def __init__(self):
        self._lock = threading.Lock()
        self._built_at = 0.0
        self._data: dict | None = None

    def get(self) -> dict:
        with self._lock:
            if self._data is None or time.time() - self._built_at > _TTL:
                self._data = self._build()
                self._built_at = time.time()
            return self._data

    # ── Construcción ─────────────────────────────────────────────────────

    def _build(self) -> dict:
        escuchas = _escuchas_por_artista()

        artistas = {
            r["id"]: {
                "id": r["id"],
                "name": r["name"],
                "key": clave_artista(r["name"]),
                "partes": partes_artista(r["name"]),
                "plays": 0,
            }
            for r in query("SELECT id, name FROM artists")
        }
        # «Parecidos» de Last.fm de cada artista tuyo: clave → tus artistas
        # que lo tienen como parecido. Sirve para ordenar artistas por buscar.
        parecidos: dict[str, dict] = defaultdict(dict)
        for r in query("SELECT id, similar_artists FROM artists WHERE similar_artists IS NOT NULL AND similar_artists != ''"):
            if r["id"] not in artistas:
                continue
            for nombre in r["similar_artists"].split(","):
                k = clave_artista(nombre)
                if k:
                    mio = artistas[r["id"]]
                    parecidos[k].setdefault(mio["key"], mio["name"])
        for a in artistas.values():
            a["plays"] = escuchas.get(a["key"], 0)
        artistas_por_clave = {a["key"]: a["id"] for a in artistas.values() if a["key"]}
        ids_por_clave: dict[str, list[int]] = defaultdict(list)
        for a in artistas.values():
            if a["key"]:
                ids_por_clave[a["key"]].append(a["id"])

        # Sellos tuyos
        sellos: dict[str, dict] = {}
        for r in query(
            """SELECT id, artist_id, name, year, label, genre FROM albums
               WHERE label IS NOT NULL AND TRIM(label) != ''"""
        ):
            if r["artist_id"] not in artistas:
                continue
            key = clave_sello(r["label"])
            if not key:
                continue
            s = sellos.setdefault(
                key, {"key": key, "variantes": Counter(), "discos": [], "artistas": defaultdict(list), "generos": Counter()}
            )
            s["variantes"][r["label"].strip()] += 1
            s["discos"].append(r["id"])
            s["artistas"][r["artist_id"]].append(
                {"id": r["id"], "name": r["name"], "year": r["year"], "label": r["label"].strip()}
            )
            if r["genre"] and r["genre"].strip().lower() not in {"unknown", "other", "misc"}:
                s["generos"][r["genre"].strip().lower()] += 1
        sellos_de_artista: dict[int, set] = defaultdict(set)
        for key, s in sellos.items():
            s["name"] = _nombre(s["variantes"])
            for aid in s["artistas"]:
                sellos_de_artista[aid].add(key)

        # Sellos de la discografía de tus artistas (Discogs + MusicBrainz).
        # Se llama «discogs» por historia: es todo lo que viene de fuera.
        discogs: dict[str, dict] = {}
        disc_de_artista: dict[int, dict] = defaultdict(dict)
        titulos_vistos: set[tuple] = set()

        def anadir(key, nombre, aid, tipo, disco, discogs_id=None, mb_id=None):
            d = discogs.setdefault(
                key,
                {"key": key, "variantes": Counter(), "discogs_ids": Counter(), "mb_ids": Counter(), "artistas": defaultdict(dict)},
            )
            d["variantes"][limpiar_nombre(nombre)] += 1
            if discogs_id:
                d["discogs_ids"][discogs_id] += 1
            if mb_id:
                d["mb_ids"][mb_id] += 1
            disc_de_artista[aid].setdefault(key, set()).add(tipo)
            # La misma obra en varias ediciones/fuentes cuenta una vez.
            marca = (key, aid, tipo, clave_artista(disco["title"] or ""))
            if marca in titulos_vistos:
                return
            titulos_vistos.add(marca)
            rec = d["artistas"][aid].setdefault(tipo, {"n": 0, "discos": []})
            rec["n"] += 1
            if len(rec["discos"]) < 8:
                rec["discos"].append(disco)

        # Primer año de cada artista (masters de Discogs y tu colección), para
        # distinguir reediciones tardías del sello original.
        primer_anio: dict[int, int] = {}
        for r in query(
            """SELECT artist_id, MIN(CAST(year AS INTEGER)) AS y FROM discogs_discography
               WHERE role = 'Main' AND CAST(year AS INTEGER) > 1900 GROUP BY artist_id
               UNION ALL
               SELECT artist_id, MIN(CAST(SUBSTR(year, 1, 4) AS INTEGER)) FROM albums
               WHERE CAST(SUBSTR(year, 1, 4) AS INTEGER) > 1900 GROUP BY artist_id"""
        ):
            if r["y"]:
                primer_anio[r["artist_id"]] = min(primer_anio.get(r["artist_id"], 9999), r["y"])
        rows = query(
            f"""SELECT artist_id, role, label, labels, album_name, release_title, year, format, uri_release, discogs_id
                FROM discogs_discography
                WHERE label IS NOT NULL AND label != ''
                  AND role IN ({','.join('?' * len(ROLES))})""",
            tuple(ROLES),
        )
        for r in rows:
            aid = r["artist_id"]
            if aid not in artistas:
                continue
            ids: dict[str, int] = {}
            nombres: list[str] = []
            if r["labels"] and r["labels"].startswith("["):
                try:
                    for l in json.loads(r["labels"]):
                        nombres.append(l.get("name", ""))
                        if l.get("id"):
                            ids[clave_sello(l.get("name", ""))] = l["id"]
                except (ValueError, TypeError, AttributeError):
                    nombres = []
            if not nombres:
                nombres = trocear_discogs(r["label"])
            tipo = tipo_rol(r["role"], r["format"])
            if not tipo:
                continue
            if tipo == "propio" and _es_reedicion(r["format"], r["year"], primer_anio.get(aid)):
                tipo = "reedicion"
            disco = {
                "title": r["release_title"] or r["album_name"],
                "year": r["year"],
                "format": r["format"],
                "url": r["uri_release"],
            }
            vistos = set()
            for nombre in nombres:
                key = clave_sello(nombre)
                if not key or key in vistos:
                    continue
                vistos.add(key)
                anadir(key, nombre, aid, tipo, disco, discogs_id=ids.get(key))

        # Discografía de MusicBrainz (api/mb.py): aquí sí vienen los sellos de
        # los discos normales, y la fecha original para separar reediciones.
        for r in mb.lanzamientos():
            aid = r["artist_id"]
            if aid not in artistas or r["estado"] == "Bootleg" or r["tipo"] == "Broadcast":
                continue
            secundarios = set(filter(None, (r["secundarios"] or "").split(",")))
            if r["estado"] == "Promotion" or secundarios & {"Compilation", "DJ-mix", "Mixtape/Street"}:
                tipo = "recopilatorio"
            else:
                tipo = "propio"
                try:
                    if int(r["fecha"][:4]) - int(r["primera"][:4]) > 2:
                        tipo = "reedicion"
                except (TypeError, ValueError):
                    pass
            key = clave_sello(r["sello"] or "")
            if not key:
                continue
            disco = {
                "title": r["titulo"],
                "year": (r["fecha"] or "")[:4] or None,
                "format": r["tipo"],
                "url": f"https://musicbrainz.org/release/{r['release_mbid']}",
            }
            anadir(key, r["sello"], aid, tipo, disco, mb_id=r["sello_mbid"])

        for d in discogs.values():
            d["name"] = _nombre(d["variantes"])

        # Fichas de la tabla `labels` (país, perfil, Discogs) por clave
        fichas: dict[str, dict] = {}
        for r in query("SELECT * FROM labels"):
            key = clave_sello(r["name"] or "")
            if key and key not in fichas:
                fichas[key] = r

        return {
            "artistas": artistas,
            "artistas_por_clave": artistas_por_clave,
            "ids_por_clave": dict(ids_por_clave),
            "parecidos": dict(parecidos),
            # Claves de tus artistas y de cada parte de sus colaboraciones.
            "partes_mias": set().union(*(a["partes"] for a in artistas.values())),
            "sellos": sellos,
            "sellos_de_artista": sellos_de_artista,
            "discogs": discogs,
            "disc_de_artista": disc_de_artista,
            "fichas": fichas,
            "con_escuchas": bool(escuchas),
        }


RED = Red()


# ── Consultas ────────────────────────────────────────────────────────────


def _plays_sello(red: dict, key: str) -> int:
    s = red["sellos"].get(key)
    if not s:
        return 0
    return sum(red["artistas"][a]["plays"] for a in s["artistas"])


def discogs_id(red: dict, key: str) -> int | None:
    """Id de Discogs del sello: de la tabla `labels` o de la discografía."""
    ficha = red["fichas"].get(key)
    if ficha and ficha.get("discogs_url"):
        tail = ficha["discogs_url"].rstrip("/").rsplit("/", 1)[-1]
        num = tail.split("-", 1)[0]
        if num.isdigit():
            return int(num)
    d = red["discogs"].get(key)
    if d and d["discogs_ids"]:
        return d["discogs_ids"].most_common(1)[0][0]
    return None


def mb_id(red: dict, key: str) -> str | None:
    ficha = red["fichas"].get(key)
    if ficha and ficha.get("mbid"):
        return ficha["mbid"]
    d = red["discogs"].get(key)
    if d and d["mb_ids"]:
        return d["mb_ids"].most_common(1)[0][0]
    return None


def lista_sellos(q: str = "") -> dict:
    red = RED.get()
    ql = q.strip().lower()
    out = []
    for key, s in red["sellos"].items():
        if ql and ql not in s["name"].lower() and not any(ql in v.lower() for v in s["variantes"]):
            continue
        hermanos = set()
        for aid in s["artistas"]:
            hermanos |= red["sellos_de_artista"][aid]
        hermanos.discard(key)
        out.append(
            {
                "key": key,
                "name": s["name"],
                "artist_count": len({red["artistas"][a]["key"] for a in s["artistas"]}),
                "album_count": len(s["discos"]),
                "plays": _plays_sello(red, key),
                "hermanos": len(hermanos),
                "major": es_major(key),
            }
        )
    return {"con_escuchas": red["con_escuchas"], "sellos": out}


def ficha_sello(key: str) -> dict | None:
    red = RED.get()
    s = red["sellos"].get(key)
    d = red["discogs"].get(key)
    if not s and not d:
        return None
    artistas = red["artistas"]

    mios = []
    hermanos: dict[str, dict] = {}
    if s:
        # Un artista con dos grafías en tu colección sale una vez.
        por_clave: dict[str, list[int]] = defaultdict(list)
        for aid in s["artistas"]:
            por_clave[artistas[aid]["key"] or str(aid)].append(aid)
        for ids in por_clave.values():
            ids.sort(key=lambda i: -len(s["artistas"][i]))
            discos, otros_k = [], set()
            for aid in ids:
                discos += s["artistas"][aid]
                otros_k |= red["sellos_de_artista"][aid]
            otros_k.discard(key)
            principal = artistas[ids[0]]
            mios.append(
                {
                    "id": ids[0],
                    "name": principal["name"],
                    "plays": max(artistas[i]["plays"] for i in ids),
                    "discos": sorted(discos, key=lambda x: x["year"] or ""),
                    "otros_sellos": sorted(
                        ({"key": k, "name": red["sellos"][k]["name"]} for k in otros_k),
                        key=lambda x: x["name"].lower(),
                    ),
                }
            )
            # Sellos tuyos que comparten artistas con este
            for k in otros_k:
                h = hermanos.setdefault(k, {"key": k, "name": red["sellos"][k]["name"], "artistas": []})
                h["artistas"].append({"id": ids[0], "name": principal["name"]})
        mios.sort(key=lambda x: (-len(x["discos"]), -x["plays"], x["name"].lower()))
    hermanos_l = sorted(hermanos.values(), key=lambda h: (-len(h["artistas"]), h["name"].lower()))

    # Tus artistas que según Discogs han sacado aquí algo que no tienes
    discogs_aqui = []
    if d:
        tuyos = set(s["artistas"]) if s else set()
        for aid, tipos in d["artistas"].items():
            discogs_aqui.append(
                {
                    "id": aid,
                    "name": artistas[aid]["name"],
                    "plays": artistas[aid]["plays"],
                    "ya_en_tu_coleccion": aid in tuyos,
                    "tipos": {t: v for t, v in tipos.items()},
                }
            )
        discogs_aqui.sort(key=lambda x: (x["ya_en_tu_coleccion"], "propio" not in x["tipos"], -x["plays"], x["name"].lower()))

    # Sellos por buscar a partir de los artistas de este sello
    sugeridos = sugerencias_sellos(artistas_base=set(s["artistas"]) if s else set(), limite=30) if s else []

    ficha = red["fichas"].get(key) or {}
    generos = [g for g, _ in s["generos"].most_common(6)] if s else []
    return {
        "key": key,
        "name": (s or d)["name"],
        "tuyo": bool(s),
        "major": es_major(key),
        "variantes": sorted((s or d)["variantes"], key=lambda v: -(s or d)["variantes"][v]),
        "album_count": len(s["discos"]) if s else 0,
        "artist_count": len({artistas[a]["key"] for a in s["artistas"]}) if s else 0,
        "plays": _plays_sello(red, key),
        "generos": generos,
        "country": ficha.get("country"),
        "founded_year": ficha.get("founded_year"),
        "profile": sin_marcado(ficha.get("profile") or ficha.get("description")),
        "parent_label": ficha.get("parent_label"),
        "official_website": ficha.get("official_website"),
        "wikipedia_url": ficha.get("wikipedia_url"),
        "bandcamp_url": ficha.get("bandcamp_url"),
        "discogs_id": discogs_id(red, key),
        "mb_id": mb_id(red, key),
        "artistas": mios,
        "hermanos": hermanos_l,
        "discogs_artistas": discogs_aqui,
        "sugeridos": sugeridos,
        "con_escuchas": red["con_escuchas"],
    }


_SEPARADORES = re.compile(r"\s*(?:\||,|&|/|\+|;|\bx\b|\bfeat\.?|\bft\.?|\bwith\b|\bvs\.?|\bmeets\b)\s*", re.I)


def partes_artista(nombre: str) -> set[str]:
    """«Ozmotic | Fennesz» → {"ozmoticfennesz", "ozmotic", "fennesz"}."""
    partes = {clave_artista(nombre)}
    partes |= {clave_artista(p) for p in _SEPARADORES.split(nombre or "") if len(clave_artista(p)) >= 3}
    partes.discard("")
    return partes


def _personas(items: list[dict], artistas: dict) -> list[dict]:
    """Junta los artistas que son la misma persona o colaboraciones suyas
    («Fennesz» y «Ozmotic | Fennesz»; «Boards of Canada» con dos grafías).
    Se queda con el de más escuchas (o nombre más corto) y anota los demás."""
    grupos: list[dict] = []
    for x in sorted(items, key=lambda x: (-x["plays"], len(x["name"]), x["name"].lower())):
        partes = artistas[x["id"]]["partes"]
        for g in grupos:
            if g["_partes"] & partes:
                g["_partes"] |= partes
                if x["name"].lower() not in {g["name"].lower(), *map(str.lower, g["tambien"])}:
                    g["tambien"].append(x["name"])
                g["n"] += x.get("n", 0)
                g["discos"] = (g.get("discos") or []) + [d for d in x.get("discos") or [] if d not in (g.get("discos") or [])]
                g["plays"] = max(g["plays"], x["plays"])
                break
        else:
            grupos.append({**x, "tambien": [], "_partes": set(partes)})
    for g in grupos:
        del g["_partes"]
        g["discos"] = (g.get("discos") or [])[:8]
    return grupos


def sugerencias_sellos(
    artistas_base: set | None = None,
    incluir_majors: bool = False,
    incluir_recopilatorios: bool = False,
    min_artistas: int = 1,
    limite: int = 300,
) -> list[dict]:
    """Sellos que no tienes por los que han pasado tus artistas."""
    red = RED.get()
    artistas = red["artistas"]
    out = []
    for key, d in red["discogs"].items():
        if key in red["sellos"]:
            continue
        if not incluir_majors and es_major(key):
            continue
        propios, colab, recop = [], [], []
        n_buenos = n_malos = 0
        for aid, tipos in d["artistas"].items():
            # Calidad del sello: cuánto de lo que tus artistas sacan ahí son
            # discos suyos y no recopilatorios/reediciones (cuenta a todos).
            n_buenos += sum(tipos[t]["n"] for t in ("propio", "colaboracion") if t in tipos)
            n_malos += sum(tipos[t]["n"] for t in ("reedicion", "recopilatorio") if t in tipos)
            if artistas_base is not None and aid not in artistas_base:
                continue
            item = {"id": aid, "name": artistas[aid]["name"], "plays": artistas[aid]["plays"]}
            if "propio" in tipos:
                item["discos"] = tipos["propio"]["discos"]
                item["n"] = tipos["propio"]["n"]
                propios.append(item)
            elif "colaboracion" in tipos:
                item["discos"] = tipos["colaboracion"]["discos"]
                item["n"] = tipos["colaboracion"]["n"]
                colab.append(item)
            else:
                otros = [tipos[t] for t in ("reedicion", "recopilatorio") if t in tipos]
                item["discos"] = [x for o in otros for x in o["discos"]][:8]
                item["n"] = sum(o["n"] for o in otros)
                recop.append(item)
        propios = _personas(propios, artistas)
        # Quien ya está en «propios» no se repite en colaboraciones.
        ya = {p for x in propios for p in artistas[x["id"]]["partes"]}
        colab = _personas([x for x in colab if not (artistas[x["id"]]["partes"] & ya)], artistas)
        ya |= {p for x in colab for p in artistas[x["id"]]["partes"]}
        recop = _personas([x for x in recop if not (artistas[x["id"]]["partes"] & ya)], artistas)
        recop_count = len(recop)
        if not incluir_recopilatorios:
            recop = []
        if len(propios) + len(colab) + len(recop) < max(min_artistas, 1):
            continue
        plays = sum(x["plays"] for x in propios + colab + recop)
        calidad = (n_buenos / (n_buenos + n_malos)) if (n_buenos + n_malos) else 0
        score = (
            3 * len(propios)
            + (1.5 if propios else 1.0) * len(colab)
            + 0.5 * len(recop)
            + (plays ** 0.25 if plays else 0)
        ) * (0.3 + 0.7 * calidad)
        out.append(
            {
                "key": key,
                "name": d["name"],
                "major": es_major(key),
                "discogs_id": discogs_id(red, key),
                "mb_id": mb_id(red, key),
                "score": round(score, 2),
                "calidad": round(calidad, 2),
                "plays": plays,
                "propios": propios,
                "colaboraciones": colab,
                "recopilatorios": recop,
                "recopilatorios_ocultos": 0 if incluir_recopilatorios else recop_count,
            }
        )
    out.sort(key=lambda x: (-x["score"], -x["plays"], x["name"].lower()))
    return out[:limite]


def _mismo_artista(red: dict, artist_id: int) -> list[int]:
    """Ids del artista con todas sus grafías en tu colección (él primero)."""
    clave = red["artistas"][artist_id]["key"]
    otros = [i for i in red["ids_por_clave"].get(clave, ()) if i != artist_id] if clave else []
    return [artist_id, *otros]


def _companeros(red: dict, ids_artista: set[int], de: list[int]) -> list[dict]:
    claves_propias = {red["artistas"][i]["key"] for i in ids_artista}
    vistos, out = set(), []
    for o in de:
        k = red["artistas"][o]["key"]
        if o in ids_artista or k in claves_propias or k in vistos:
            continue
        vistos.add(k)
        out.append({"id": o, "name": red["artistas"][o]["name"]})
    out.sort(key=lambda x: x["name"].lower())
    return out


def ficha_artista(artist_id: int) -> dict | None:
    red = RED.get()
    a = red["artistas"].get(artist_id)
    if not a:
        return None
    ids = _mismo_artista(red, artist_id)
    idset = set(ids)
    sellos_suyos = set().union(*(red["sellos_de_artista"].get(i, set()) for i in ids))

    tuyos = []
    for k in sellos_suyos:
        s = red["sellos"][k]
        discos = [x for i in ids for x in s["artistas"].get(i, [])]
        tuyos.append(
            {
                "key": k,
                "name": s["name"],
                "discos": sorted(discos, key=lambda x: x["year"] or ""),
                "companeros": _companeros(red, idset, list(s["artistas"])),
            }
        )
    tuyos.sort(key=lambda x: (-len(x["discos"]), x["name"].lower()))

    orden_tipo = {"propio": 0, "colaboracion": 1, "reedicion": 2, "recopilatorio": 3}
    otros: dict[str, dict] = {}
    for i in ids:
        for k, tipos in red["disc_de_artista"].get(i, {}).items():
            if k in sellos_suyos:
                continue
            d = red["discogs"][k]
            info = d["artistas"][i]
            tipo = min(info, key=lambda t: orden_tipo[t])
            prev = otros.get(k)
            if prev and orden_tipo[prev["tipo"]] <= orden_tipo[tipo]:
                continue
            otros[k] = {
                "key": k,
                "name": d["name"],
                "tuyo": k in red["sellos"],
                "major": es_major(k),
                "tipo": tipo,
                "n": info[tipo]["n"],
                "discos": info[tipo]["discos"],
                "otros_tuyos": len({red["artistas"][o]["key"] for o in d["artistas"] if o not in idset}),
            }
    lista = sorted(otros.values(), key=lambda x: (orden_tipo[x["tipo"]], not x["tuyo"], x["major"], -x["n"], x["name"].lower()))
    nombres = [red["artistas"][i]["name"] for i in ids[1:] if red["artistas"][i]["name"] != a["name"]]
    return {
        "id": artist_id,
        "name": a["name"],
        "tambien": nombres,
        "plays": max(red["artistas"][i]["plays"] for i in ids),
        "sellos": tuyos,
        "discogs_sellos": lista,
    }


def buscar_artistas(q: str) -> list[dict]:
    red = RED.get()
    ql = q.strip().lower()
    if not ql:
        return []
    out, vistos = [], set()
    for a in red["artistas"].values():
        if ql not in a["name"].lower() or (a["key"] and a["key"] in vistos):
            continue
        vistos.add(a["key"])
        ids = _mismo_artista(red, a["id"])
        n = len(set().union(*(red["sellos_de_artista"].get(i, set()) for i in ids)))
        out.append({"id": a["id"], "name": a["name"], "plays": a["plays"], "sellos": n})
    out.sort(key=lambda x: (not x["name"].lower().startswith(ql), -x["sellos"], x["name"].lower()))
    return out[:40]
