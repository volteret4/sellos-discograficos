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


def _es_reedicion(formato: str | None, anio, primer: int | None) -> bool:
    partes = {p.strip() for p in (formato or "").split(",")}
    if partes & _FMT_REEDICION:
        return True
    try:
        anio = int(str(anio)[:4])
    except (TypeError, ValueError):
        return False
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
    partes = {p.strip() for p in (formato or "").split(",")}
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
                "plays": 0,
            }
            for r in query("SELECT id, name FROM artists")
        }
        for a in artistas.values():
            a["plays"] = escuchas.get(a["key"], 0)
        artistas_por_clave = {a["key"]: a["id"] for a in artistas.values() if a["key"]}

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
    if s:
        for aid, discos in s["artistas"].items():
            a = artistas[aid]
            otros = sorted(
                (
                    {"key": k, "name": red["sellos"][k]["name"]}
                    for k in red["sellos_de_artista"][aid]
                    if k != key
                ),
                key=lambda x: x["name"].lower(),
            )
            mios.append(
                {
                    "id": aid,
                    "name": a["name"],
                    "plays": a["plays"],
                    "discos": sorted(discos, key=lambda x: x["year"] or ""),
                    "otros_sellos": otros,
                }
            )
        mios.sort(key=lambda x: (-len(x["discos"]), -x["plays"], x["name"].lower()))

    # Sellos tuyos que comparten artistas con este
    hermanos: dict[str, dict] = {}
    if s:
        for aid in s["artistas"]:
            for k in red["sellos_de_artista"][aid]:
                if k == key:
                    continue
                h = hermanos.setdefault(k, {"key": k, "name": red["sellos"][k]["name"], "artistas": []})
                h["artistas"].append({"id": aid, "name": artistas[aid]["name"]})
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


def sugerencias_sellos(
    artistas_base: set | None = None,
    incluir_majors: bool = False,
    incluir_recopilatorios: bool = False,
    min_artistas: int = 1,
    limite: int = 300,
) -> list[dict]:
    """Sellos que no tienes por los que han pasado tus artistas (según Discogs)."""
    red = RED.get()
    artistas = red["artistas"]
    out = []
    for key, d in red["discogs"].items():
        if key in red["sellos"]:
            continue
        if not incluir_majors and es_major(key):
            continue
        propios, colab, recop = [], [], []
        for aid, tipos in d["artistas"].items():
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
                item["discos"] = [d for o in otros for d in o["discos"]][:8]
                item["n"] = sum(o["n"] for o in otros)
                recop.append(item)
        if not incluir_recopilatorios:
            recop_count = len(recop)
            recop = []
        else:
            recop_count = len(recop)
        total = len(propios) + len(colab) + len(recop)
        if total < min_artistas or (not propios and not colab and not recop):
            continue
        # El mismo artista con dos grafías en tu colección cuenta una vez.
        vistos: set[str] = set()
        for grupo in (propios, colab, recop):
            grupo.sort(key=lambda x: (-x["plays"], x["name"].lower()))
            unicos = []
            for x in grupo:
                k = artistas[x["id"]]["key"]
                if k not in vistos:
                    vistos.add(k)
                    unicos.append(x)
            grupo[:] = unicos
        if len(propios) + len(colab) + len(recop) < min_artistas:
            continue
        plays = sum(x["plays"] for x in propios + colab + recop)
        score = 3 * len(propios) + 1.5 * len(colab) + 0.5 * len(recop) + (plays ** 0.25 if plays else 0)
        out.append(
            {
                "key": key,
                "name": d["name"],
                "major": es_major(key),
                "discogs_id": discogs_id(red, key),
                "mb_id": mb_id(red, key),
                "score": score,
                "plays": plays,
                "propios": propios,
                "colaboraciones": colab,
                "recopilatorios": recop,
                "recopilatorios_ocultos": 0 if incluir_recopilatorios else recop_count,
            }
        )
    out.sort(key=lambda x: (-x["score"], -x["plays"], x["name"].lower()))
    return out[:limite]


def ficha_artista(artist_id: int) -> dict | None:
    red = RED.get()
    a = red["artistas"].get(artist_id)
    if not a:
        return None
    tuyos = []
    for k in red["sellos_de_artista"].get(artist_id, ()):
        s = red["sellos"][k]
        companeros = [
            {"id": o, "name": red["artistas"][o]["name"]} for o in s["artistas"] if o != artist_id
        ]
        companeros.sort(key=lambda x: x["name"].lower())
        tuyos.append(
            {
                "key": k,
                "name": s["name"],
                "discos": sorted(s["artistas"][artist_id], key=lambda x: x["year"] or ""),
                "companeros": companeros,
            }
        )
    tuyos.sort(key=lambda x: (-len(x["discos"]), x["name"].lower()))

    otros = []
    for k, tipos in red["disc_de_artista"].get(artist_id, {}).items():
        if k in red["sellos_de_artista"].get(artist_id, ()):
            continue
        d = red["discogs"][k]
        info = d["artistas"][artist_id]
        tipo = next(t for t in ("propio", "colaboracion", "reedicion", "recopilatorio") if t in tipos)
        otros.append(
            {
                "key": k,
                "name": d["name"],
                "tuyo": k in red["sellos"],
                "major": es_major(k),
                "tipo": tipo,
                "n": info[tipo]["n"],
                "discos": info[tipo]["discos"],
                "otros_tuyos": len(d["artistas"]) - 1,
            }
        )
    orden_tipo = {"propio": 0, "colaboracion": 1, "reedicion": 2, "recopilatorio": 3}
    otros.sort(key=lambda x: (orden_tipo[x["tipo"]], not x["tuyo"], x["major"], -x["n"], x["name"].lower()))
    return {"id": artist_id, "name": a["name"], "plays": a["plays"], "sellos": tuyos, "discogs_sellos": otros}


def buscar_artistas(q: str) -> list[dict]:
    red = RED.get()
    ql = q.strip().lower()
    if not ql:
        return []
    out = [
        {"id": a["id"], "name": a["name"], "plays": a["plays"], "sellos": len(red["sellos_de_artista"].get(a["id"], ()))}
        for a in red["artistas"].values()
        if ql in a["name"].lower()
    ]
    out.sort(key=lambda x: (not x["name"].lower().startswith(ql), -x["sellos"], x["name"].lower()))
    return out[:40]
