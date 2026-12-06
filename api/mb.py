"""
Discografía con sellos de cada artista tuyo, de MusicBrainz.

La discografía de Discogs que guarda music-fuzzy da los discos normales como
«master», sin sello: solo trae sello en rarezas, recopilatorios y ediciones
sueltas. MusicBrainz sí da el sello de cada edición y la fecha del grupo de
lanzamientos, así que se puede separar el sello original de las reediciones.

Se guarda en `DATA_DIR/discografias.db`. Una petición por segundo como
mucho (norma de MusicBrainz); los ~2000 artistas tardan alrededor de una hora
la primera vez, y después solo se piden los nuevos y los de hace más de
`MB_REFRESCO_DIAS`.

    python -m api.mb              # los que falten o estén viejos
    python -m api.mb --max 300    # como mucho 300 artistas en esta pasada
"""
import argparse
import os
import sqlite3
import threading
import time
from pathlib import Path

import requests

from .db import query

DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))
DB = DATA_DIR / "discografias.db"
REFRESCO_DIAS = int(os.environ.get("MB_REFRESCO_DIAS", "90"))
_UA = {"User-Agent": "sellos_discograficos/0.2", "Accept": "application/json"}
_PAUSA = 1.1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS artista (
    artist_id  INTEGER PRIMARY KEY,     -- id de musica_local.sqlite
    mbid       TEXT,
    estado     TEXT NOT NULL,           -- ok | error
    total      INTEGER,
    error      TEXT,
    updated_at INTEGER
);
CREATE TABLE IF NOT EXISTS lanzamiento (
    artist_id    INTEGER NOT NULL,
    release_mbid TEXT NOT NULL,
    titulo       TEXT,
    fecha        TEXT,
    primera      TEXT,                  -- first-release-date del grupo
    tipo         TEXT,                  -- Album / EP / Single / Broadcast / Other
    secundarios  TEXT,                  -- Compilation, Live, Remix… separados por comas
    estado       TEXT,                  -- Official / Promotion / Bootleg
    sello        TEXT,
    sello_mbid   TEXT,
    catno        TEXT,
    PRIMARY KEY (artist_id, release_mbid, sello)
);
CREATE INDEX IF NOT EXISTS idx_mb_lanz_artista ON lanzamiento(artist_id);
"""


def _conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    return conn


def _get(params: dict) -> dict:
    for intento in range(5):
        resp = requests.get("https://musicbrainz.org/ws/2/release", params=params, headers=_UA, timeout=30)
        if resp.status_code in (429, 503):
            time.sleep(5 * (intento + 1))
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError(f"MusicBrainz sigue respondiendo {resp.status_code}")


def traer_artista(artist_id: int, mbid: str) -> int:
    conn = _conn()
    try:
        filas, offset, total = [], 0, None
        while total is None or offset < total:
            data = _get({"artist": mbid, "inc": "labels release-groups", "limit": 100, "offset": offset, "fmt": "json"})
            total = data.get("release-count", 0)
            releases = data.get("releases", [])
            for r in releases:
                rg = r.get("release-group") or {}
                base = (
                    artist_id,
                    r["id"],
                    r.get("title"),
                    r.get("date") or "",
                    rg.get("first-release-date") or "",
                    rg.get("primary-type") or "",
                    ",".join(rg.get("secondary-types") or []),
                    r.get("status") or "",
                )
                sellos = [li for li in r.get("label-info") or [] if li.get("label")]
                if not sellos:
                    continue
                for li in sellos:
                    filas.append(base + (li["label"].get("name"), li["label"].get("id"), li.get("catalog-number")))
            offset += len(releases) or 100
            time.sleep(_PAUSA)
        conn.execute("DELETE FROM lanzamiento WHERE artist_id = ?", (artist_id,))
        conn.executemany("INSERT OR IGNORE INTO lanzamiento VALUES (?,?,?,?,?,?,?,?,?,?,?)", filas)
        conn.execute(
            "INSERT OR REPLACE INTO artista VALUES (?,?,'ok',?,NULL,?)", (artist_id, mbid, total, int(time.time()))
        )
        conn.commit()
        return len(filas)
    except Exception as e:
        conn.execute(
            "INSERT OR REPLACE INTO artista VALUES (?,?,'error',NULL,?,?)", (artist_id, mbid, str(e)[:300], int(time.time()))
        )
        conn.commit()
        return 0
    finally:
        conn.close()


def pendientes() -> list[tuple[int, str]]:
    """Artistas tuyos con MBID que faltan o están viejos (primero los que faltan)."""
    conn = _conn()
    hechos = {r["artist_id"]: r["updated_at"] or 0 for r in conn.execute("SELECT artist_id, updated_at FROM artista")}
    conn.close()
    limite = time.time() - REFRESCO_DIAS * 86400
    out = []
    for r in query("SELECT id, mbid FROM artists WHERE mbid IS NOT NULL AND mbid != ''"):
        mbid = r["mbid"].strip().split(";")[0].split(",")[0].strip()
        if len(mbid) != 36:
            continue
        hecho = hechos.get(r["id"])
        if hecho is None or hecho < limite:
            out.append((hecho or 0, r["id"], mbid))
    out.sort()
    return [(aid, mbid) for _, aid, mbid in out]


def lanzamientos() -> list[sqlite3.Row]:
    if not DB.is_file():
        return []
    conn = _conn()
    rows = conn.execute("SELECT * FROM lanzamiento").fetchall()
    conn.close()
    return rows


# ── En segundo plano, desde la web ───────────────────────────────────────

_estado: dict = {"corriendo": False, "hechos": 0, "total": 0, "actual": None}
_lock = threading.Lock()


def _bucle(maximo: int | None):
    try:
        lista = pendientes()
        if maximo:
            lista = lista[:maximo]
        _estado.update(total=len(lista), hechos=0)
        for aid, mbid in lista:
            _estado["actual"] = aid
            traer_artista(aid, mbid)
            _estado["hechos"] += 1
    finally:
        _estado.update(corriendo=False, actual=None)


def arrancar(maximo: int | None = None) -> dict:
    with _lock:
        if not _estado["corriendo"]:
            _estado["corriendo"] = True
            threading.Thread(target=_bucle, args=(maximo,), daemon=True).start()
    return estado()


def estado() -> dict:
    conn = _conn()
    por_estado = dict(conn.execute("SELECT estado, COUNT(*) FROM artista GROUP BY estado").fetchall())
    conn.close()
    con_mbid = query("SELECT COUNT(*) AS n FROM artists WHERE mbid IS NOT NULL AND mbid != ''")[0]["n"]
    return {**_estado, "por_estado": por_estado, "con_mbid": con_mbid}


def main():
    p = argparse.ArgumentParser(description="Trae de MusicBrainz la discografía con sellos de tus artistas")
    p.add_argument("--max", type=int, default=None, help="como mucho tantos artistas en esta pasada")
    args = p.parse_args()
    lista = pendientes()
    if args.max:
        lista = lista[: args.max]
    print(f"{len(lista)} artistas por traer", flush=True)
    for i, (aid, mbid) in enumerate(lista, 1):
        n = traer_artista(aid, mbid)
        if i % 25 == 0 or i == len(lista):
            print(f"{i}/{len(lista)} (último: {aid}, {n} filas)", flush=True)


if __name__ == "__main__":
    main()
