# CLAUDE.md

Guía para trabajar en este repo.

## Qué es

Red de sellos de la colección de `music-fuzzy` (artistas que comparten
sello, sellos y artistas por buscar) y, en una pestaña aparte, el navegador
Sellos/Productores/Masters > Artistas > Discos. Ver README.md (vistas,
fuentes, despliegue).

## Red de sellos (`/api/red/...`, vistas por defecto de la web)

- `api/claves.py` — clave normalizada de sello (`clave_sello`: junta «Warp»,
  «Warp Records», «http://warp.net/»; "" si no es sello) y de artista
  (`clave_artista`), lista de multinacionales (`es_major`). La red agrupa
  por estas claves; el navegador antiguo sigue agrupando por texto exacto
  (`text_groups.py`), y no hay que mezclar las dos.
- `api/red.py` — índice en memoria (10 min) con tus sellos (`albums.label`),
  los sellos de la discografía de tus artistas (`discogs_discography` +
  `mb.lanzamientos()`, guardados bajo el nombre histórico `discogs`) y las
  escuchas por artista. Cada vínculo artista↔sello tiene un tipo: `propio`,
  `colaboracion` (remix/producción), `reedicion` (RE/RM, o >20 años tras el
  primer disco en Discogs; >2 años tras `first-release-date` en MusicBrainz)
  y `recopilatorio` (Comp/Promo/Mixed, apariciones). Transcripciones de radio
  y piratas no cuentan. Solo `propio`/`colaboracion` puntúan por defecto:
  si no, las sugerencias se llenan de sellos baratos de reediciones y de CD
  de revistas. Un disco suelto de Discogs **sin año** cuenta como reedición
  (los originales los da MusicBrainz), y el formato se parte por «,» y «+»
  («CD, Album, RE + CD, …»).
- Sugerencias de sellos: se cuentan **personas**, no ids (`_personas`: junta
  grafías y colaboraciones que comparten una parte del nombre, «Fennesz» y
  «Ozmotic | Fennesz»), y la puntuación se multiplica por la `calidad` del
  sello (parte de lo que tus artistas sacan ahí que es propio y no
  recopilatorio/reedición), para que Edel o Avex Trax no suban por tres
  discos sueltos.
- Fichas: un artista con varias grafías (mismo `clave_artista`) sale una vez
  con todo junto (`ids_por_clave`, `_mismo_artista`).
- Artistas por buscar: fuera los que son tuyos o colaboraciones con alguien
  tuyo (`partes_mias`); primero los que Last.fm da como parecidos a artistas
  tuyos (`artists.similar_artists` → `parecidos`; ojo, `artists.aliases`
  también guarda parecidos, no alias). Las ediciones de un mismo título
  cuentan una vez.
- `api/mb.py` — discografía con sellos de MusicBrainz por artista (hace falta
  porque los «master» de Discogs no traen sello), caché en
  `DATA_DIR/discografias.db`, 1 petición/s. Hilo en la web + CLI para ofelia.
- `api/catalogos.py` — catálogos de sellos en Discogs, caché en
  `DATA_DIR/catalogos.db`, cola en un hilo + CLI. Discogs da el catálogo de
  más antiguo a más nuevo: en sellos grandes se piden la primera página y
  las últimas.
- `musica_local.sqlite` sigue siendo de solo lectura: todo lo que se escribe
  va a `DATA_DIR`.
- Web: `App.jsx` es un router por `#` (`#/sello/<clave>`, `#/artista/<id>`,
  `#/sellos-por-buscar`, `#/artistas-por-buscar`, `#/navegador`). Vistas en
  `components/MisSellos.jsx`, `SellosPorBuscar.jsx`, `ArtistasPorBuscar.jsx`;
  piezas comunes en `components/ui.jsx`. El navegador antiguo es
  `components/Navegador.jsx`.

## Arquitectura

- `api/` — FastAPI, Python stdlib `sqlite3` en modo solo lectura (sin ORM).
  - `db.py` — conexión y helpers `query`/`query_one`.
  - `main.py` — todas las rutas: `/api/red/...` (red de sellos, ver arriba),
    `/api/groups/{kind}/...` (sellos/productores/masters del navegador),
    `/api/artists`, `/api/albums`, `/api/images/...`.
  - `text_groups.py` — `TextGroupIndex`, construye en memoria (caché TTL de
    5 min) el índice de un campo de texto libre de `albums` (`label`,
    `producers` o `mastering_engineers`) → slug → {artistas, discos}. Las
    tres agrupaciones ("kind": `labels`/`producers`/`masters`) comparten esta
    misma clase; no hay tablas `producers`/`masters` en la BD, y **`labels`
    tampoco se usa para agrupar** (solo como enriquecimiento opcional, ver
    más abajo).
  - `images.py` — resolución de imágenes: ruta local de la BD → caché en
    disco (`covers/<tipo>/<id>.*`) → Discogs/Cover Art Archive/Last.fm.
- `web/` — React 18 + Vite + Tailwind + `@tanstack/react-query`, servida por
  nginx en producción (`web/nginx.conf` proxea `/api/` al contenedor de la
  API). Navegador (`components/Navegador.jsx`): tres columnas (grupo →
  artistas → discos) + `DetailPanel` como panel lateral fijo a la derecha.
  `MODES` en `Navegador.jsx` es la única fuente de
  verdad de qué "kind" existen y qué campo de `albums` usan — añadir un
  cuarto filtro es, en principio, una entrada más ahí + en `INDEXES` del
  backend.

## Base de datos (navegador)

Lee `musica_local.sqlite` de `music-fuzzy` tal cual, sin copiarla ni
transformarla.

**Sellos/Productores/Masters se agrupan por texto libre de `albums`**
(`label`, `producers`, `mastering_engineers`), no por tablas normalizadas.
Esto fue una decisión deliberada: la tabla `labels` + `label_release_relationships`
existe y está bastante poblada, pero esa segunda tabla enlaza un álbum con
*todos* los sellos que MusicBrainz asocia al release-group entero (a veces
más de 50 filas por álbum — reediciones/prensajes de todo el mundo), no con
"el sello de tu copia concreta". Usarla como fuente de la agrupación
producía sellos que no coincidían con lo que el usuario tenía tageado
(incluso discos con `albums.label` vacío aparecían bajo un sello real). Se
descartó a favor de agrupar directamente por `albums.label`, igual que ya
se hacía con Productores.

`labels` (la tabla) se sigue usando, pero solo como **enriquecimiento
opcional**: si el nombre de sello derivado del texto hace *match* exacto
(case-insensitive) con `labels.name`, se añaden país/perfil/discogs_url/etc.
al detalle (ver `get_group` en `main.py`). Sin match, el sello solo tiene lo
que se puede derivar del propio texto (recuento de discos/artistas,
géneros). El mismo patrón de match-por-nombre se usa para Productores/Masters
contra la tabla `artists` (p.ej. Nils Frahm aparece tanto como artista como
mastering engineer).

Sellos NO trocea por comas (nombres de sello a veces llevan ", Inc" / ", S.L.");
Productores/Masters sí (listas de personas). Ver `text_groups.py::TextGroupIndex`.

`DB_PATH` apunta al archivo (por defecto `musica_local.sqlite` en el cwd).
En producción es un bind-mount de solo lectura del `.sqlite` copiado desde
el portátil (ver README) — no un symlink en vivo, porque el portátil y el
servidor son máquinas distintas.

## Convenciones

Sigue el patrón de `mixxx_info` (otro submodule de `tumtumpa`):
misma estructura API+web, mismo estilo Tailwind (`zinc` dark theme), mismo
patrón de `api.js` con funciones `fetchX()` planas (sin capa de abstracción
extra). No hay panel de configuración (⚙) tipo mixxx_info/dieta_sonora en
esta app — no se pidió y añade complejidad (auth, edición de .env en
caliente) que no aporta aquí; si se necesita en el futuro, revisar cómo lo
hacen esas apps antes de reinventarlo.

## Limitaciones conocidas (v1)

- Productores/Masters: sin normalización de variantes de nombre (p.ej.
  "Rollo" y "Rollo & Sister Bliss" son productores distintos). Si hace falta
  agruparlos, tocaría `TextGroupIndex._split`/`_slugify` en `text_groups.py`.
- Sellos: al no trocear por comas, un caso real como "Epic, Clean Slate" (dos
  sellos conjuntos) queda como un único grupo con ese nombre literal, en vez
  de partirse en dos. Se aceptó el trade-off para no romper razones sociales
  con coma ("Casablanca Records, Inc").
- Sin sincronización automática de la BD al servidor: hay que copiarla a mano
  (README → "Despliegue").
- Red: los alias de verdad (AFX = Aphex Twin) no se conocen: un alias de un
  artista tuyo puede salir como artista por buscar.
