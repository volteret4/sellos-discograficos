const BASE = "/api";

async function _json(res) {
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

// kind: "labels" | "producers" | "masters"

export function fetchGroups(kind, q = "") {
  const qs = new URLSearchParams();
  if (q) qs.set("q", q);
  return fetch(`${BASE}/groups/${kind}?${qs}`).then(_json);
}

export function fetchGroup(kind, slug) {
  return fetch(`${BASE}/groups/${kind}/${encodeURIComponent(slug)}`).then(_json);
}

export function fetchGroupArtists(kind, slug) {
  return fetch(`${BASE}/groups/${kind}/${encodeURIComponent(slug)}/artists`).then(_json);
}

export function fetchGroupArtistAlbums(kind, slug, artistId) {
  return fetch(`${BASE}/groups/${kind}/${encodeURIComponent(slug)}/artists/${artistId}/albums`).then(_json);
}

export function fetchArtists(q = "") {
  const qs = new URLSearchParams();
  if (q) qs.set("q", q);
  return fetch(`${BASE}/artists?${qs}`).then(_json);
}

export function fetchArtist(id) {
  return fetch(`${BASE}/artists/${id}`).then(_json);
}

export function fetchArtistAlbums(id) {
  return fetch(`${BASE}/artists/${id}/albums`).then(_json);
}

export function fetchAlbum(id) {
  return fetch(`${BASE}/albums/${id}`).then(_json);
}

export function imageUrl(kind, id) {
  if (kind === "artist" || kind === "album") return `${BASE}/images/${kind}/${id}`;
  return `${BASE}/images/group/${kind}/${encodeURIComponent(id)}`;
}

// ── Red de sellos ─────────────────────────────────────────────────────────

export function fetchRedSellos() {
  return fetch(`${BASE}/red/sellos`).then(_json);
}

export function fetchRedSello(key) {
  return fetch(`${BASE}/red/sellos/${encodeURIComponent(key)}`).then(_json);
}

export function pedirCatalogo(key, forzar = false) {
  return fetch(`${BASE}/red/sellos/${encodeURIComponent(key)}/catalogo?forzar=${forzar}`, { method: "POST" }).then(_json);
}

export function fetchRedArtistas(q) {
  return fetch(`${BASE}/red/artistas?q=${encodeURIComponent(q)}`).then(_json);
}

export function fetchRedArtista(id) {
  return fetch(`${BASE}/red/artistas/${id}`).then(_json);
}

export function fetchSellosPorBuscar({ majors, recopilatorios, minArtistas }) {
  const qs = new URLSearchParams({ majors, recopilatorios, min_artistas: minArtistas });
  return fetch(`${BASE}/red/sellos-por-buscar?${qs}`).then(_json);
}

export function fetchArtistasPorBuscar({ minSellos, desde }) {
  const qs = new URLSearchParams({ min_sellos: minSellos });
  if (desde) qs.set("desde", desde);
  return fetch(`${BASE}/red/artistas-por-buscar?${qs}`).then(_json);
}

export function fetchCatalogos() {
  return fetch(`${BASE}/red/catalogos`).then(_json);
}

export function pedirCatalogosTop(n = 30) {
  return fetch(`${BASE}/red/catalogos/top?n=${n}`, { method: "POST" }).then(_json);
}

export function fetchMusicBrainz() {
  return fetch(`${BASE}/red/musicbrainz`).then(_json);
}

export function arrancarMusicBrainz() {
  return fetch(`${BASE}/red/musicbrainz`, { method: "POST" }).then(_json);
}
