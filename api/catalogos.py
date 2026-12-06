"""
Catálogos de tus sellos en Discogs (/labels/{id}/releases), para encontrar
artistas que no tienes y que sacan en sellos que oyes.

Se guardan en `DATA_DIR/catalogos.db` (la BD de music-fuzzy es de solo
lectura). Una cola en un hilo los va trayendo despacio para no pasar del
límite de Discogs (60 peticiones/min con DISCOGS_TOKEN, 25 sin él).

Uso desde la terminal (p. ej. un cron de ofelia):
    python -m api.catalogos --top 40      # los 40 sellos tuyos con más artistas
"""
import argparse
import os
import queue
import sqlite3
import threading
import time
from collections import defaultdict
from pathlib import Path

import requests

from .claves import clave_artista, limpiar_nombre
from . import red as red_mod

DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))
DB = DATA_DIR / "catalogos.db"
DISCOGS_TOKEN = os.environ.get("DISCOGS_TOKEN", "")
MAX_PAGINAS = int(os.environ.get("CATALOGO_MAX_PAGINAS", "10"))
REFRESCO_DIAS = int(os.environ.get("CATALOGO_REFRESCO_DIAS", "60"))
_PAUSA = 1.1 if DISCOGS_TOKEN else 2.6
_HEADERS = {"User-Agent": "sellos_discograficos/0.2"}
if DISCOGS_TOKEN:
    _HEADERS["Authorization"] = f"Discogs token={DISCOGS_TOKEN}"

_ARTISTAS_IGNORADOS = {"various", "variousartists", "unknownartist", "none", "va"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS catalogo (
    discogs_id INTEGER PRIMARY KEY,
    sello_key  TEXT NOT NULL,
    nombre     TEXT,
    estado     TEXT NOT NULL,           -- pendiente | trayendo | ok | error
    total      INTEGER,
    paginas    INTEGER,
    error      TEXT,
    updated_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_catalogo_key ON catalogo(sello_key);
CREATE TABLE IF NOT EXISTS lanzamiento (
    discogs_id  INTEGER NOT NULL,       -- del sello
    release_id  INTEGER NOT NULL,
    artista     TEXT,
    artista_key TEXT,
    titulo      TEXT,
    anio        INTEGER,
    formato     TEXT,
    catno       TEXT,
    tipo        TEXT,
    PRIMARY KEY (discogs_id, release_id)
);
CREATE INDEX IF NOT EXISTS idx_lanzamiento_artista ON lanzamiento(artista_key);
"""


def _conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    return conn


# ── Descarga ─────────────────────────────────────────────────────────────


def _get(url: str, params: dict) -> dict:
    for intento in range(4):
        resp = requests.get(url, params=params, headers=_HEADERS, timeout=30)
        if resp.status_code == 429:
            time.sleep(30 * (intento + 1))
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError("Discogs sigue respondiendo 429 (demasiadas peticiones)")


def traer_catalogo(discogs_id: int, key: str, nombre: str) -> None:
    conn = _conn()
    try:
        conn.execute(
            """INSERT INTO catalogo (discogs_id, sello_key, nombre, estado, updated_at) VALUES (?,?,?,'trayendo',?)
               ON CONFLICT(discogs_id) DO UPDATE SET estado='trayendo', error=NULL, sello_key=excluded.sello_key""",
            (discogs_id, key, nombre, int(time.time())),
        )
        conn.commit()
        # Discogs da el catálogo de más antiguo a más nuevo: en un sello grande
        # se traen la primera página y las últimas, que es lo reciente.
        filas, total, paginas, pendientes, hechas = [], 0, 1, [1], 0
        while pendientes:
            pagina = pendientes.pop(0)
            data = _get(
                f"https://api.discogs.com/labels/{discogs_id}/releases",
                {"page": pagina, "per_page": 100},
            )
            hechas += 1
            if pagina == 1:
                pag = data.get("pagination", {})
                paginas = pag.get("pages", 1)
                total = pag.get("items", 0)
                ultimas = range(max(2, paginas - MAX_PAGINAS + 2), paginas + 1)
                pendientes = list(reversed(ultimas))
            for r in data.get("releases", []):
                artista = limpiar_nombre(r.get("artist") or "")
                filas.append(
                    (
                        discogs_id,
                        r.get("id"),
                        artista,
                        clave_artista(artista),
                        r.get("title"),
                        r.get("year") or None,
                        r.get("format"),
                        r.get("catno"),
                        r.get("type"),
                    )
                )
            time.sleep(_PAUSA)
        conn.execute("DELETE FROM lanzamiento WHERE discogs_id = ?", (discogs_id,))
        conn.executemany("INSERT OR IGNORE INTO lanzamiento VALUES (?,?,?,?,?,?,?,?,?)", filas)
        conn.execute(
            "UPDATE catalogo SET estado='ok', total=?, paginas=?, updated_at=? WHERE discogs_id=?",
            (total, hechas, int(time.time()), discogs_id),
        )
        conn.commit()
    except Exception as e:  # se guarda el error y la cola sigue
        conn.execute(
            "UPDATE catalogo SET estado='error', error=?, updated_at=? WHERE discogs_id=?",
            (str(e)[:300], int(time.time()), discogs_id),
        )
        conn.commit()
    finally:
        conn.close()


# ── Cola ─────────────────────────────────────────────────────────────────

_cola: "queue.Queue[tuple[int, str, str]]" = queue.Queue()
_en_cola: set[int] = set()
_actual: dict = {}
_hilo: threading.Thread | None = None
_hilo_lock = threading.Lock()


def _trabajador():
    while True:
        did, key, nombre = _cola.get()
        _actual.update({"discogs_id": did, "key": key, "name": nombre})
        try:
            traer_catalogo(did, key, nombre)
        finally:
            _en_cola.discard(did)
            _actual.clear()


def _arrancar():
    global _hilo
    with _hilo_lock:
        if _hilo is None or not _hilo.is_alive():
            _hilo = threading.Thread(target=_trabajador, daemon=True)
            _hilo.start()


def encolar(key: str, forzar: bool = False) -> dict:
    red = red_mod.RED.get()
    did = red_mod.discogs_id(red, key)
    if not did:
        return {"ok": False, "motivo": "No sé el id de Discogs de este sello"}
    nombre = (red["sellos"].get(key) or red["discogs"].get(key) or {}).get("name", key)
    est = estado_sello(key)
    if not forzar and est and est["estado"] == "ok" and time.time() - (est["updated_at"] or 0) < REFRESCO_DIAS * 86400:
        return {"ok": True, "motivo": "Ya estaba al día"}
    if did in _en_cola:
        return {"ok": True, "motivo": "Ya estaba en la cola"}
    conn = _conn()
    conn.execute(
        """INSERT INTO catalogo (discogs_id, sello_key, nombre, estado, updated_at) VALUES (?,?,?,'pendiente',?)
           ON CONFLICT(discogs_id) DO UPDATE SET estado='pendiente', sello_key=excluded.sello_key""",
        (did, key, nombre, int(time.time())),
    )
    conn.commit()
    conn.close()
    _en_cola.add(did)
    _cola.put((did, key, nombre))
    _arrancar()
    return {"ok": True, "motivo": "En cola"}


def top_sellos(n: int) -> list[str]:
    """Tus sellos independientes con más artistas tuyos (y escuchas)."""
    sellos = red_mod.lista_sellos()["sellos"]
    sellos = [s for s in sellos if not s["major"]]
    sellos.sort(key=lambda s: (-s["artist_count"], -s["plays"], -s["album_count"]))
    return [s["key"] for s in sellos[:n]]


def encolar_top(n: int) -> dict:
    res = [encolar(k) for k in top_sellos(n)]
    return {"en_cola": sum(1 for r in res if r.get("motivo") == "En cola"), "pedidos": len(res)}


def estado_sello(key: str) -> dict | None:
    conn = _conn()
    row = conn.execute(
        "SELECT * FROM catalogo WHERE sello_key = ? ORDER BY updated_at DESC LIMIT 1", (key,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def estado() -> dict:
    conn = _conn()
    por_estado = dict(conn.execute("SELECT estado, COUNT(*) FROM catalogo GROUP BY estado").fetchall())
    conn.close()
    return {"por_estado": por_estado, "en_cola": len(_en_cola), "actual": dict(_actual), "token": bool(DISCOGS_TOKEN)}


# ── Artistas por buscar ──────────────────────────────────────────────────


def _mios(red: dict) -> set[str]:
    return set(red["artistas_por_clave"])


def _es_mio(red: dict, nombre: str, clave: str) -> bool:
    """Tuyo, o colaboración con alguien tuyo («Ozmotic | Fennesz»)."""
    if clave in red["artistas_por_clave"]:
        return True
    return bool(red_mod.partes_artista(nombre) & red["partes_mias"])


def _parecido_a(red: dict, clave: str) -> list[str]:
    return sorted(red["parecidos"].get(clave, {}).values(), key=str.lower)


def artistas_de_sello(key: str) -> dict:
    """Artistas del catálogo de Discogs del sello que no tienes."""
    red = red_mod.RED.get()
    est = estado_sello(key)
    if not est or est["estado"] != "ok":
        return {"estado": est, "artistas": []}
    mios = _mios(red)
    conn = _conn()
    rows = conn.execute(
        "SELECT artista, artista_key, titulo, anio, formato, release_id, tipo FROM lanzamiento WHERE discogs_id = ?",
        (est["discogs_id"],),
    ).fetchall()
    conn.close()
    por: dict[str, dict] = {}
    for r in rows:
        k = r["artista_key"]
        if not k or k in _ARTISTAS_IGNORADOS or _es_mio(red, r["artista"], k):
            continue
        a = por.setdefault(
            k, {"name": limpiar_nombre(r["artista"]), "n": 0, "anios": [], "discos": [], "parecido_a": _parecido_a(red, k), "_t": set()}
        )
        # Las ediciones del mismo disco (CD, vinilo, reedición) cuentan una vez.
        titulo = clave_artista(r["titulo"] or "")
        if titulo in a["_t"]:
            continue
        a["_t"].add(titulo)
        a["n"] += 1
        if r["anio"]:
            a["anios"].append(r["anio"])
        if len(a["discos"]) < 6:
            a["discos"].append({"title": r["titulo"], "year": r["anio"], "format": r["formato"], "url": _url(r)})
    out = []
    for a in por.values():
        anios = a.pop("anios")
        a.pop("_t")
        a["desde"], a["hasta"] = (min(anios), max(anios)) if anios else (None, None)
        out.append(a)
    out.sort(key=lambda a: (-len(a["parecido_a"]), -a["n"], -(a["hasta"] or 0), a["name"].lower()))
    tuyos_aqui = len({r["artista_key"] for r in rows if r["artista_key"] in mios})
    return {"estado": est, "artistas": out, "tuyos_en_catalogo": tuyos_aqui}


def _url(r) -> str:
    tipo = "master" if r["tipo"] == "master" else "release"
    return f"https://www.discogs.com/{tipo}/{r['release_id']}"


def sugerencias_artistas(min_sellos: int = 1, desde: int | None = None, limite: int = 300) -> dict:
    """Artistas que no tienes, ordenados por en cuántos de tus sellos sacan."""
    red = red_mod.RED.get()
    mios = _mios(red)
    conn = _conn()
    catalogos = conn.execute("SELECT discogs_id, sello_key FROM catalogo WHERE estado = 'ok'").fetchall()
    rows = conn.execute(
        "SELECT discogs_id, artista, artista_key, titulo, anio, formato, release_id, tipo FROM lanzamiento"
    ).fetchall()
    conn.close()
    sello_de = {c["discogs_id"]: c["sello_key"] for c in catalogos}

    # Peso de cada sello: cuántos artistas tuyos tiene y cuánto lo escuchas.
    peso: dict[str, float] = {}
    for key in set(sello_de.values()):
        s = red["sellos"].get(key)
        if not s:
            peso[key] = 0.5
            continue
        plays = sum(red["artistas"][a]["plays"] for a in s["artistas"])
        peso[key] = 1 + len(s["artistas"]) ** 0.5 + (plays ** 0.25 if plays else 0)

    por: dict[str, dict] = {}
    for r in rows:
        k = r["artista_key"]
        key = sello_de.get(r["discogs_id"])
        if not key or not k or k in _ARTISTAS_IGNORADOS or _es_mio(red, r["artista"], k):
            continue
        if desde and (not r["anio"] or r["anio"] < desde):
            continue
        a = por.setdefault(
            k, {"name": limpiar_nombre(r["artista"]), "sellos": defaultdict(int), "n": 0, "hasta": None, "discos": [], "_t": set()}
        )
        titulo = clave_artista(r["titulo"] or "")
        if titulo in a["_t"]:
            continue
        a["_t"].add(titulo)
        a["sellos"][key] += 1
        a["n"] += 1
        if r["anio"]:
            a["hasta"] = max(a["hasta"] or 0, r["anio"])
        if len(a["discos"]) < 5:
            a["discos"].append({"title": r["titulo"], "year": r["anio"], "url": _url(r), "sello": key})

    out = []
    for k, a in por.items():
        if len(a["sellos"]) < min_sellos:
            continue
        sellos = [
            {
                "key": k,
                "name": (red["sellos"].get(k) or red["discogs"].get(k) or {}).get("name", k),
                "n": n,
            }
            for k, n in sorted(a["sellos"].items(), key=lambda kv: -kv[1])
        ]
        parecido = _parecido_a(red, k)
        score = sum(peso.get(s["key"], 0.5) for s in sellos) + 0.1 * min(a["n"], 20)
        # Que Last.fm lo dé como parecido a artistas tuyos pesa mucho.
        score += 3 * min(len(parecido), 4)
        out.append(
            {
                "name": a["name"],
                "n": a["n"],
                "hasta": a["hasta"],
                "sellos": sellos,
                "discos": a["discos"],
                "parecido_a": parecido,
                "score": round(score, 2),
            }
        )
    out.sort(key=lambda a: (-a["score"], -(a["hasta"] or 0), a["name"].lower()))
    return {"catalogos": len(catalogos), "artistas": out[:limite]}


def main():
    p = argparse.ArgumentParser(description="Trae de Discogs los catálogos de tus sellos")
    p.add_argument("--top", type=int, default=40, help="cuántos sellos (los que más artistas tuyos tienen)")
    p.add_argument("--forzar", action="store_true", help="volver a traer aunque estén al día")
    args = p.parse_args()
    red = red_mod.RED.get()
    for key in top_sellos(args.top):
        did = red_mod.discogs_id(red, key)
        est = estado_sello(key)
        if not did:
            print(f"· {key}: sin id de Discogs")
            continue
        if not args.forzar and est and est["estado"] == "ok" and time.time() - (est["updated_at"] or 0) < REFRESCO_DIAS * 86400:
            continue
        nombre = red["sellos"][key]["name"]
        print(f"→ {nombre} (Discogs {did})", flush=True)
        traer_catalogo(did, key, nombre)
        print(f"  {estado_sello(key)['estado']}", flush=True)


if __name__ == "__main__":
    main()
