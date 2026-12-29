# sellos-discograficos

Los sellos de tu colección de [music-fuzzy](https://github.com/volteret4/mfuz),
como una red: qué artistas tuyos comparten sello, qué sellos nuevos buscar
porque también los usan tus artistas y qué artistas nuevos buscar porque
sacan en sellos que oyes.

**[Instalación](#instalación)** · **[Uso](#uso)** · [Documentación](https://volteret4.github.io/docs/proyectos/sellos-discograficos/)

## Instalación

Necesitas Python 3, Node.js y la base `musica_local.sqlite` de music-fuzzy (o creada con `crear_musica_local.py` de [mapa_discos](https://github.com/volteret4/mapa_discos)).

```bash
git clone https://github.com/volteret4/sellos-discograficos.git && cd sellos-discograficos
```

Sigue con [Desarrollo local](#desarrollo-local) para probarlo en tu equipo. Para dejarlo en un servidor con Docker, lo más fácil es el [instalador de tumtumpa](https://github.com/volteret4/tumtumpa-web#instalación), donde es el módulo `sellos_discograficos`.

## Uso

Abre la web (puerto 8758 con tumtumpa) y entra en **Mis sellos**. Desde la ficha de un sello llegas a los que comparten artistas con él y a lo que te falta por buscar. La primera vez, pide las discografías desde **Sellos por buscar**: tarda alrededor de una hora.

## Vistas

- **Mis sellos**: lista de tus sellos (por artistas tuyos, conexiones,
  escuchas o discos; sin multinacionales por defecto) y la ficha de cada uno:
  - tus artistas en ese sello, sus discos y en qué otros sellos tuyos están;
  - **sellos tuyos conectados**: los que comparten artistas con este, y cuáles;
  - **sellos por buscar** desde este: donde también han sacado discos sus
    artistas y de los que no tienes nada;
  - **artistas por buscar** en este sello: su catálogo de Discogs menos lo
    que ya tienes (se trae con un botón, o con el cron);
  - lo que tus artistas han sacado aquí y no tienes.

  Buscar un artista abre su ficha: sus sellos en tu colección con los
  compañeros de cada uno, y los otros sellos por los que ha pasado.
- **Sellos por buscar**: todos los sellos de los que no tienes nada,
  ordenados por cuántos artistas tuyos han sacado ahí discos propios (las
  grafías y colaboraciones de un mismo artista cuentan una vez). Las
  remezclas/producciones cuentan menos, y los recopilatorios, CD de revistas,
  promos y reediciones tardías no cuentan salvo que se pidan.
- **Artistas por buscar**: artistas que no tienes, primero los que Last.fm da
  como parecidos a artistas tuyos y luego por en cuántos de tus sellos sacan
  (y en los que tienes más artistas y más escuchas). Las colaboraciones con
  artistas tuyos no salen.
- **Navegador**: el de siempre, Sellos/Productores/Masters → Artistas →
  Discos, con panel de detalle.

Las variantes de un mismo sello se juntan («Warp», «Warp Records» y
«http://warp.net/» son uno; ver `api/claves.py`), y los enlaces de la web son
`#/sello/<clave>` y `#/artista/<id>`, así que se pueden guardar y compartir.

## De dónde sale cada cosa

| Qué | Fuente |
|---|---|
| Tus sellos y artistas | `albums.label` de `musica_local.sqlite` |
| Sellos por los que han pasado tus artistas | `discogs_discography` (ya en la BD) + discografía de MusicBrainz (`api/mb.py`, caché en `data/discografias.db`) |
| Artistas de cada sello | catálogo del sello en Discogs (`api/catalogos.py`, caché en `data/catalogos.db`) |
| Escuchas | `lastfm_stats.db` del servicio scrobbles (`LASTFM_DB`, opcional) |

La discografía de Discogs de music-fuzzy da los discos normales como
«master», sin sello: solo trae sello en rarezas y ediciones sueltas. Por eso
hace falta MusicBrainz, que da el sello de cada edición y la fecha original
(para separar el sello original de las reediciones). La primera vez tarda
alrededor de una hora (una petición por segundo); se lanza desde «Sellos por
buscar» o con:

```bash
python -m api.mb              # artistas que falten o con más de 90 días
python -m api.catalogos --top 40   # catálogos de Discogs de tus 40 sellos principales
```

En tumtumpa los dos van en cron de ofelia (MusicBrainz cada noche, de 600 en
600; catálogos los domingos).

| Variable | Para qué |
|---|---|
| `DB_PATH` | `musica_local.sqlite` (solo lectura) |
| `DATA_DIR` | Cachés propias (por defecto `data/`) |
| `LASTFM_DB` | Opcional: `lastfm_stats.db` para ordenar por escuchas |
| `DISCOGS_TOKEN` | Recomendado: sin él Discogs va a menos de la mitad de velocidad |
| `CATALOGO_MAX_PAGINAS` | Páginas de 100 por catálogo (10; en sellos grandes, la primera y las más recientes) |
| `CATALOGO_REFRESCO_DIAS` / `MB_REFRESCO_DIAS` | Cuándo se vuelven a pedir (60 / 90) |

## Origen de los datos (navegador)

Lee **directamente y en modo solo lectura** la base de datos SQLite de
`music-fuzzy` (`musica_local.sqlite`). Sellos, Productores y Masters se
construyen en memoria (`api/text_groups.py`) a partir de los campos de texto
libre de `albums` (`label`, `producers`, `mastering_engineers`
respectivamente) — no hay tablas normalizadas para ninguna de las tres, ni
siquiera Sellos, aunque exista una tabla `labels`: esa tabla enlaza cada
álbum con *todos* los sellos que MusicBrainz asocia a nivel de release-group
(reediciones de medio mundo incluidas), no con el sello real de tu copia, así
que se usa solo como enriquecimiento opcional (bio/país/discogs) cuando el
nombre coincide, nunca para decidir a qué sello pertenece un disco. Sin
normalización de variantes del mismo nombre en ninguna de las tres — es una
primera versión.

**La copia más actualizada de `musica_local.sqlite` vive en este portátil**,
no en el servidor. Para que el contenedor en producción tenga datos frescos,
hay que copiar el archivo al servidor antes de levantar el servicio (ver
sección de despliegue más abajo) y repetirlo cada vez que quieras
refrescarlos — no hay sincronización automática todavía.

## Imágenes

Para cada sello/productor/master/artista/disco, en este orden:

1. Ruta local guardada en la BD (`artists.img_paths`, `albums.album_art_path`) —
   solo resuelve en local, donde esas rutas absolutas del portátil existen.
2. Caché en disco (`covers/<tipo>/<id>.jpg`) de una descarga anterior.
3. Descarga desde Discogs (usa `DISCOGS_TOKEN` si está configurado; si no,
   cae a la API pública de Discogs sin autenticar, con límite de tasa más
   bajo), Cover Art Archive (discos, vía MusicBrainz release id) o Last.fm
   (artistas, vía `LASTFM_API_KEY`), y la cachea.

En producción (Docker en el servidor) el paso 1 falla siempre —las rutas
absolutas del portátil no existen dentro del contenedor— y cae automáticamente
al 3, sin configuración adicional.

## Desarrollo local

```bash
# API
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
ln -s ~/gits/pollo/music-fuzzy/db/sqlite/musica_local.sqlite ./musica_local.sqlite
DB_PATH=./musica_local.sqlite COVERS_DIR=./covers DATA_DIR=./data uvicorn api.main:app --reload --port 8000

# Web (en otra terminal)
cd web
npm install
npm run dev
```

`DISCOGS_TOKEN` / `LASTFM_API_KEY` se leen del entorno si ya los tienes
exportados (ver `.env.example`).

## Instalación en un servidor con tumtumpa

```bash
# En el servidor, dentro de ~/contenedores/tumtumpa
git submodule add https://github.com/volteret4/sellos-discograficos.git services/sellos-discograficos

# Copiar la BD actualizada desde este portátil (repetir para refrescar datos)
rsync -avz ~/gits/pollo/music-fuzzy/db/sqlite/musica_local.sqlite \
  pepecono:~/contenedores/tumtumpa/services/sellos-discograficos/musica_local.sqlite

scripts/up.sh --profile sellos_discograficos up -d --build
# abre http://<servidor>:8758
```

Puertos: `8757` (API), `8758` (web).
