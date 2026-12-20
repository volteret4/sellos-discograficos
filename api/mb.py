"""
Discografía con sellos de cada artista tuyo, de MusicBrainz.

La discografía de Discogs que guarda music-fuzzy da los discos normales como
«master», sin sello: solo trae sello en rarezas, recopilatorios y ediciones
sueltas. MusicBrainz sí da el sello de cada edición y la fecha del grupo de
lanzamientos, así que se puede separar el sello original de las reediciones.

Se guarda en `DATA_DIR/discografias.db`. Una petición por segundo como
mucho (norma de MusicBrainz); los ~2000 artistas tardan alrededor de una hora
la primera vez, y después solo se piden los nuevos y los de hace más de
`MB_REFRESCO_DIAS` (los que dieron error, a los `MB_REINTENTO_DIAS`).

Se saltan los artistas «especiales» de MusicBrainz (Various Artists,
[unknown], [traditional]…) y los que tienen más de `MB_MAX_LANZAMIENTOS`
ediciones (quedan como `omitido`): Various Artists tiene más de 300 000 y
bloqueaba la pasada entera durante horas.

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
MB_WS = os.environ.get("MB_BASE_URL", "http://127.0.0.1:8800/ws/2")  # mb_proxy (~/gits/pollo/mb_proxy)

DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))
DB = DATA_DIR / "discografias.db"
REFRESCO_DIAS = int(os.environ.get("MB_REFRESCO_DIAS", "90"))
REINTENTO_DIAS = int(os.environ.get("MB_REINTENTO_DIAS", "7"))
MAX_LANZAMIENTOS = int(os.environ.get("MB_MAX_LANZAMIENTOS", "3000"))
# Artistas de propósito especial de MusicBrainz: agrupan ediciones de miles de
# artistas distintos, no son una discografía.
# https://musicbrainz.org/doc/Style/Unknown_and_untitled/Special_purpose_artist
ESPECIALES = {
    "89ad4ac3-39f7-470e-963a-56509c546377",  # Various Artists
    "125ec42a-7229-4250-afc5-e057484327fe",  # [unknown]
    "f731ccc4-e22a-43af-a747-64213329e088",  # [anonymous]
    "33cf029c-63b0-41a0-9855-be2a3665fb3b",  # [data]
    "314e1c25-dde7-4e4d-b2f4-0a7b9f7c56dc",  # [dialogue]
    "eec63d3c-3b81-4ad4-b1e4-7c147d4d2b61",  # [no artist]
    "9be7f096-97ec-4615-8957-8d40b5dcbc41",  # [traditional]
    "a0ef7e1d-44ff-4039-9435-7d5fefdeecc9",  # [theatre]
    "80a8851f-444c-4539-892b-ad2a49292aa9",  # [language instruction]
}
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
        try:
            resp = requests.get(MB_WS + "/release", params=params, headers=_UA, timeout=600)
        except (requests.ConnectionError, requests.Timeout):
            if intento == 4:
                raise
            time.sleep(5 * (intento + 1))
            continue
        if resp.status_code in (429, 500, 502, 503, 504):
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
            if total > MAX_LANZAMIENTOS:
                conn.execute(
                    "INSERT OR REPLACE INTO artista VALUES (?,?,'omitido',?,?,?)",
                    (artist_id, mbid, total, f"{total} ediciones (más de {MAX_LANZAMIENTOS})", int(time.time())),
                )
                conn.commit()
                return 0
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
    hechos = {
        r["artist_id"]: (r["updated_at"] or 0, r["estado"])
        for r in conn.execute("SELECT artist_id, updated_at, estado FROM artista")
    }
    conn.close()
    ahora = time.time()
    out = []
    for r in query("SELECT id, mbid FROM artists WHERE mbid IS NOT NULL AND mbid != ''"):
        mbid = r["mbid"].strip().split(";")[0].split(",")[0].strip()
        if len(mbid) != 36 or mbid.lower() in ESPECIALES:
            continue
        hecho, est = hechos.get(r["id"], (0, None))
        dias = REINTENTO_DIAS if est == "error" else REFRESCO_DIAS
        if est is None or hecho < ahora - dias * 86400:
            out.append((hecho, r["id"], mbid))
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
