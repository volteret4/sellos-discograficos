import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { fetchRedSellos, fetchRedSello, fetchRedArtistas, fetchRedArtista, pedirCatalogo } from "../api.js";
import {
  ArtistaLink,
  Badge,
  BuscarFuera,
  Cargando,
  DiscoLinea,
  Escuchas,
  Externo,
  Owned,
  Seccion,
  SelloLink,
  Selector,
  Toggle,
  hrefArtista,
  hrefSello,
} from "./ui.jsx";

const ORDEN = [
  ["artist_count", "Más artistas tuyos"],
  ["hermanos", "Más conectados"],
  ["plays", "Más escuchados"],
  ["album_count", "Más discos"],
  ["name", "Alfabético"],
];

export default function MisSellos({ sello, artista }) {
  return (
    <div className="h-full flex">
      <Lista seleccionado={sello} />
      <div className="flex-1 min-w-0 overflow-y-auto">
        {sello ? <FichaSello k={sello} /> : artista ? <FichaArtista id={artista} /> : <Inicio />}
      </div>
    </div>
  );
}

// ── Lista de la izquierda ────────────────────────────────────────────────

function Lista({ seleccionado }) {
  const [q, setQ] = useState("");
  const [orden, setOrden] = useState("artist_count");
  const [sinMajors, setSinMajors] = useState(true);
  const [conectados, setConectados] = useState(false);
  const sellosQ = useQuery({ queryKey: ["red-sellos"], queryFn: fetchRedSellos, staleTime: 300_000 });
  const artistasQ = useQuery({
    queryKey: ["red-artistas", q],
    queryFn: () => fetchRedArtistas(q),
    enabled: q.trim().length >= 2,
  });

  const conEscuchas = sellosQ.data?.con_escuchas;
  const opciones = conEscuchas ? ORDEN : ORDEN.filter(([v]) => v !== "plays");

  const sellos = useMemo(() => {
    const ql = q.trim().toLowerCase();
    let arr = (sellosQ.data?.sellos || []).filter(
      (s) => (!ql || s.name.toLowerCase().includes(ql)) && (!sinMajors || !s.major) && (!conectados || s.artist_count >= 2)
    );
    arr = [...arr].sort((a, b) => {
      if (orden !== "name") {
        const d = (b[orden] || 0) - (a[orden] || 0);
        if (d) return d;
      }
      return a.name.localeCompare(b.name, "es", { sensitivity: "base" });
    });
    return arr;
  }, [sellosQ.data, q, orden, sinMajors, conectados]);

  const selRef = useRef(null);
  useEffect(() => selRef.current?.scrollIntoView({ block: "nearest" }), [seleccionado, sellos.length]);

  return (
    <aside className="w-80 shrink-0 border-r border-zinc-800 flex flex-col">
      <div className="p-3 border-b border-zinc-800 space-y-2">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Buscar sello o artista…"
          className="w-full bg-zinc-900 border border-zinc-800 rounded px-2 py-1.5 text-sm focus:outline-none focus:border-zinc-600"
        />
        <div className="flex items-center gap-2">
          <Selector value={orden} onChange={setOrden} opciones={opciones} />
          <span className="text-xs text-zinc-500 ml-auto">{sellos.length} sellos</span>
        </div>
        <div className="flex flex-col gap-1">
          <Toggle checked={conectados} onChange={setConectados}>
            Solo con 2 artistas tuyos o más
          </Toggle>
          <Toggle checked={sinMajors} onChange={setSinMajors}>
            Ocultar multinacionales
          </Toggle>
        </div>
      </div>
      <div className="flex-1 overflow-y-auto">
        {artistasQ.data?.length > 0 && (
          <div className="border-b border-zinc-800">
            <div className="px-3 pt-2 text-[10px] uppercase tracking-wide text-zinc-500">Artistas</div>
            {artistasQ.data.slice(0, 8).map((a) => (
              <a key={a.id} href={hrefArtista(a.id)} className="block px-3 py-1.5 hover:bg-zinc-900">
                <span className="text-sky-300">{a.name}</span>
                <span className="text-xs text-zinc-500 ml-2">{a.sellos} sellos</span>
              </a>
            ))}
            <div className="px-3 pt-2 text-[10px] uppercase tracking-wide text-zinc-500">Sellos</div>
          </div>
        )}
        {sellosQ.isLoading && <p className="text-zinc-500 text-xs p-3">Cargando… (la primera vez tarda unos segundos)</p>}
        {sellos.map((s) => {
          const activo = s.key === seleccionado;
          return (
            <a
              key={s.key}
              ref={activo ? selRef : null}
              href={hrefSello(s.key)}
              className={`block px-3 py-2 border-b border-zinc-900 hover:bg-zinc-900 ${activo ? "bg-zinc-800 border-l-2 border-l-amber-300" : ""}`}
            >
              <div className="flex items-center gap-2 min-w-0">
                <span className="truncate text-zinc-100">{s.name}</span>
                {s.major && <Badge>major</Badge>}
              </div>
              <div className="text-xs text-zinc-500">
                {s.artist_count} {s.artist_count === 1 ? "artista" : "artistas"} · {s.album_count} discos
                {s.hermanos > 0 && <> · {s.hermanos} conectados</>}
                {conEscuchas && s.plays > 0 && <> · ♪ {s.plays.toLocaleString("es")}</>}
              </div>
            </a>
          );
        })}
      </div>
    </aside>
  );
}

// ── Sin nada elegido ─────────────────────────────────────────────────────

function Inicio() {
  const sellosQ = useQuery({ queryKey: ["red-sellos"], queryFn: fetchRedSellos, staleTime: 300_000 });
  const top = useMemo(
    () =>
      [...(sellosQ.data?.sellos || [])]
        .filter((s) => !s.major && s.artist_count >= 2)
        .sort((a, b) => b.artist_count - a.artist_count || b.hermanos - a.hermanos)
        .slice(0, 24),
    [sellosQ.data]
  );
  return (
    <div className="max-w-4xl mx-auto p-8">
      <h1 className="text-xl font-semibold text-zinc-50">Tus sellos</h1>
      <p className="mt-2 text-zinc-400 leading-relaxed">
        Elige un sello para ver qué artistas tuyos comparte, con qué otros sellos tuyos está conectado a través de ellos, por qué
        sellos que no tienes han pasado esos artistas y qué otros artistas de su catálogo no tienes. Busca un artista para ver
        por qué sellos se mueve.
      </p>
      <p className="mt-2 text-zinc-500 text-xs">
        Las variantes de un mismo sello («Warp», «Warp Records», «warp.net») se cuentan juntas.
      </p>
      <Seccion titulo="Los sellos independientes donde más artistas tuyos coinciden">
        <div className="grid grid-cols-2 md:grid-cols-3 gap-2">
          {top.map((s) => (
            <a key={s.key} href={hrefSello(s.key)} className="rounded border border-zinc-800 px-3 py-2 hover:bg-zinc-900">
              <div className="text-amber-300 truncate">{s.name}</div>
              <div className="text-xs text-zinc-500">
                {s.artist_count} artistas · {s.hermanos} sellos conectados
              </div>
            </a>
          ))}
        </div>
      </Seccion>
    </div>
  );
}

// ── Ficha de sello ───────────────────────────────────────────────────────

function FichaSello({ k }) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["red-sello", k],
    queryFn: () => fetchRedSello(k),
    // Mientras se trae el catálogo de Discogs, mirar cada 5 s cómo va.
    refetchInterval: (query) => {
      const e = query.state.data?.catalogo?.estado?.estado;
      return e === "pendiente" || e === "trayendo" ? 5000 : false;
    },
  });
  const [verSugeridos, setVerSugeridos] = useState(12);

  if (!q.data) return <Cargando q={q} />;
  const s = q.data;
  const discogsUrl = s.discogs_id ? `https://www.discogs.com/label/${s.discogs_id}` : null;
  const fuera = s.discogs_artistas.filter((a) => !a.ya_en_tu_coleccion);

  return (
    <div className="max-w-5xl p-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold text-zinc-50">{s.name}</h1>
        {s.major && <Badge>multinacional</Badge>}
        {!s.tuyo && <Badge tono="amber">no tienes nada suyo</Badge>}
      </div>
      <div className="mt-1 text-sm text-zinc-400">
        {s.tuyo ? (
          <>
            {s.artist_count} artistas tuyos · {s.album_count} discos
          </>
        ) : (
          <>{s.discogs_artistas.length} artistas tuyos han sacado algo aquí</>
        )}
        {s.plays > 0 && <> · ♪ {s.plays.toLocaleString("es")} escuchas</>}
        {s.country && <> · {s.country}</>}
        {s.founded_year && <> · desde {s.founded_year}</>}
        {s.parent_label && <> · de {s.parent_label}</>}
      </div>
      {s.variantes.length > 1 && (
        <div className="mt-1 text-xs text-zinc-500">Agrupa: {s.variantes.join(" · ")}</div>
      )}
      {s.generos.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {s.generos.map((g) => (
            <Badge key={g}>{g}</Badge>
          ))}
        </div>
      )}
      <div className="mt-2 flex gap-3">
        <Externo href={discogsUrl}>Discogs</Externo>
        <Externo href={s.mb_id && `https://musicbrainz.org/label/${s.mb_id}`}>MusicBrainz</Externo>
        <Externo href={s.official_website}>Web</Externo>
        <Externo href={s.bandcamp_url}>Bandcamp</Externo>
        <Externo href={s.wikipedia_url}>Wikipedia</Externo>
        {!discogsUrl && <BuscarFuera q={s.name} tipo="label" />}
      </div>
      {s.profile && <p className="mt-3 text-sm text-zinc-400 line-clamp-4 whitespace-pre-line">{s.profile}</p>}

      {s.tuyo && (
        <Seccion titulo="Tus artistas en este sello" n={s.artistas.length} ayuda="y en qué otros sellos tuyos están">
          <div className="grid md:grid-cols-2 gap-3">
            {s.artistas.map((a) => (
              <div key={a.id} className="rounded border border-zinc-800 p-3">
                <div className="flex items-center gap-2">
                  <ArtistaLink id={a.id} name={a.name} className="font-medium" />
                  <Owned artist={a.name} />
                  <span className="ml-auto">
                    <Escuchas n={a.plays} />
                  </span>
                </div>
                <ul className="mt-1">
                  {a.discos.map((d) => (
                    <li key={d.id} className="text-xs leading-5 truncate flex items-center gap-1">
                      <span className="text-zinc-500 tabular-nums">{(d.year || "").slice(0, 4)}</span>
                      <span className="text-zinc-300 truncate">{d.name}</span>
                      <Owned artist={a.name} album={d.name} />
                    </li>
                  ))}
                </ul>
                {a.otros_sellos.length > 0 && (
                  <div className="mt-2 text-xs text-zinc-500">
                    También en{" "}
                    {a.otros_sellos.map((o, i) => (
                      <span key={o.key}>
                        {i > 0 && ", "}
                        <SelloLink k={o.key} name={o.name} />
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        </Seccion>
      )}

      {s.hermanos.length > 0 && (
        <Seccion titulo="Sellos tuyos conectados" n={s.hermanos.length} ayuda="comparten artistas con este">
          <table className="w-full text-sm">
            <tbody>
              {s.hermanos.map((h) => (
                <tr key={h.key} className="border-b border-zinc-900 align-top">
                  <td className="py-1.5 pr-3 w-56">
                    <SelloLink k={h.key} name={h.name} />
                  </td>
                  <td className="py-1.5 pr-3 w-8 text-zinc-500 tabular-nums text-right">{h.artistas.length}</td>
                  <td className="py-1.5 text-xs text-zinc-400">
                    {h.artistas.map((a, i) => (
                      <span key={a.id}>
                        {i > 0 && ", "}
                        <ArtistaLink id={a.id} name={a.name} />
                      </span>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Seccion>
      )}

      {s.tuyo && (
        <Seccion
          titulo="Sellos por buscar"
          n={s.sugeridos.length}
          ayuda="donde también han sacado discos los artistas de este sello, y no tienes nada"
        >
          {s.sugeridos.length === 0 && <p className="text-xs text-zinc-500">Discogs no da ningún otro sello de estos artistas.</p>}
          <ul className="space-y-1.5">
            {s.sugeridos.slice(0, verSugeridos).map((x) => (
              <SugeridoLinea key={x.key} x={x} />
            ))}
          </ul>
          {s.sugeridos.length > verSugeridos && (
            <button onClick={() => setVerSugeridos(999)} className="mt-2 text-xs text-zinc-400 hover:text-zinc-100">
              Ver los {s.sugeridos.length}
            </button>
          )}
        </Seccion>
      )}

      <Catalogo s={s} onPedido={() => qc.invalidateQueries({ queryKey: ["red-sello", k] })} />

      {fuera.length > 0 && (
        <Seccion
          titulo={s.tuyo ? "Más de tus artistas aquí, según Discogs y MusicBrainz" : "Tus artistas que han sacado aquí"}
          n={fuera.length}
          ayuda={s.tuyo ? "discos en este sello que no tienes" : null}
        >
          <ul className="space-y-2">
            {fuera.map((a) => (
              <li key={a.id}>
                <div className="flex items-center gap-2">
                  <ArtistaLink id={a.id} name={a.name} />
                  {Object.keys(a.tipos).map((t) => (
                    <Badge key={t} tono={t === "propio" ? "green" : "zinc"}>
                      {TIPO_TEXTO[t]}
                    </Badge>
                  ))}
                  <Escuchas n={a.plays} />
                </div>
                <ul className="ml-3">
                  {Object.values(a.tipos)
                    .flatMap((t) => t.discos)
                    .slice(0, 4)
                    .map((d, i) => (
                      <DiscoLinea key={i} d={d} />
                    ))}
                </ul>
              </li>
            ))}
          </ul>
        </Seccion>
      )}
    </div>
  );
}

export const TIPO_TEXTO = {
  propio: "disco propio",
  colaboracion: "remezcla/producción",
  reedicion: "reedición",
  recopilatorio: "recopilatorio",
};

export function SugeridoLinea({ x, detalle = false }) {
  const [abierto, setAbierto] = useState(detalle);
  const todos = [...x.propios, ...x.colaboraciones, ...x.recopilatorios];
  return (
    <li className="text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <button onClick={() => setAbierto(!abierto)} className="text-zinc-500 w-3 text-xs">
          {abierto ? "▾" : "▸"}
        </button>
        <SelloLink k={x.key} name={x.name} />
        {x.major && <Badge>major</Badge>}
        <span className="text-xs text-zinc-400">
          {x.propios.map((a, i) => (
            <span key={a.id} title={a.tambien?.length ? `También: ${a.tambien.join(", ")}` : undefined}>
              {i > 0 && ", "}
              <ArtistaLink id={a.id} name={a.name} />
              {a.tambien?.length > 0 && <span className="text-zinc-600">+</span>}
            </span>
          ))}
          {x.colaboraciones.length > 0 && (
            <span className="text-zinc-500">
              {x.propios.length > 0 && " · "}remezclas/producción de{" "}
              {x.colaboraciones.map((a, i) => (
                <span key={a.id}>
                  {i > 0 && ", "}
                  <ArtistaLink id={a.id} name={a.name} />
                </span>
              ))}
            </span>
          )}
          {x.recopilatorios.length > 0 && <span className="text-zinc-600"> · {x.recopilatorios.length} en recopilatorios/reediciones</span>}
        </span>
        {x.calidad != null && x.calidad < 0.4 && (
          <Badge title="De lo que tus artistas sacan aquí, la mayoría son recopilatorios o reediciones">sobre todo recopilatorios</Badge>
        )}
        <span className="ml-auto inline-flex gap-2">
          <Externo
            href={
              x.discogs_id
                ? `https://www.discogs.com/label/${x.discogs_id}`
                : `https://www.discogs.com/search/?q=${encodeURIComponent(x.name)}&type=label`
            }
          >
            Discogs
          </Externo>
          <Externo href={x.mb_id && `https://musicbrainz.org/label/${x.mb_id}`}>MusicBrainz</Externo>
          <Externo href={`https://bandcamp.com/search?q=${encodeURIComponent(x.name)}`}>Bandcamp</Externo>
        </span>
      </div>
      {abierto && (
        <div className="ml-5 mt-1 grid md:grid-cols-2 gap-x-6">
          {todos.map((a) => (
            <div key={a.id} className="mb-1">
              <div className="text-xs text-zinc-400">
                {a.name}
                {a.tambien?.length > 0 && <span className="text-zinc-600"> (y {a.tambien.join(", ")})</span>}
              </div>
              <ul>
                {(a.discos || []).slice(0, 4).map((d, i) => (
                  <DiscoLinea key={i} d={d} />
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </li>
  );
}

// ── Artistas del catálogo de Discogs que no tienes ───────────────────────

function Catalogo({ s, onPedido }) {
  const [ver, setVer] = useState(40);
  const pedir = useMutation({ mutationFn: (forzar) => pedirCatalogo(s.key, forzar), onSuccess: onPedido });
  const cat = s.catalogo || {};
  const est = cat.estado;
  const estado = est?.estado;
  const cargando = estado === "pendiente" || estado === "trayendo";

  let ayuda;
  if (!s.discogs_id) ayuda = "no sé su id de Discogs";
  else if (!est) ayuda = "el catálogo de Discogs aún no se ha traído";
  else if (cargando) ayuda = estado === "pendiente" ? "en cola…" : "trayendo de Discogs…";
  else if (estado === "error") ayuda = `error: ${est.error}`;
  else
    ayuda = `de ${est.total?.toLocaleString("es")} lanzamientos en Discogs${
      est.paginas && est.total > est.paginas * 100 ? ` (vistos ${est.paginas * 100}: los primeros y los más recientes)` : ""
    }; ${cat.tuyos_en_catalogo} artistas ya los tienes`;

  return (
    <Seccion
      titulo="Artistas por buscar en este sello"
      n={estado === "ok" ? cat.artistas.length : null}
      ayuda={ayuda}
      acciones={
        s.discogs_id &&
        !cargando && (
          <button
            onClick={() => pedir.mutate(estado === "ok")}
            disabled={pedir.isPending}
            className="text-xs rounded border border-zinc-700 px-2 py-0.5 text-zinc-300 hover:bg-zinc-800"
          >
            {estado === "ok" ? "Actualizar" : "Traer catálogo de Discogs"}
          </button>
        )
      }
    >
      {estado === "ok" && (
        <>
          <ul className="grid md:grid-cols-2 gap-x-6 gap-y-2">
            {cat.artistas.slice(0, ver).map((a) => (
              <li key={a.name} className="min-w-0">
                <div className="flex items-baseline gap-2 min-w-0">
                  <span className="text-zinc-100 truncate">{a.name}</span>
                  <span className="text-xs text-zinc-500 shrink-0">
                    {a.n} {a.n === 1 ? "lanzamiento" : "lanzamientos"}
                    {a.desde && <> · {a.desde === a.hasta ? a.desde : `${a.desde}–${a.hasta}`}</>}
                  </span>
                </div>
                {a.parecido_a?.length > 0 && (
                  <div className="text-xs text-emerald-300/80 truncate">Parecido a {a.parecido_a.slice(0, 5).join(", ")}</div>
                )}
                <ul>
                  {a.discos.slice(0, 3).map((d, i) => (
                    <DiscoLinea key={i} d={d} />
                  ))}
                </ul>
                <BuscarFuera q={a.name} />
              </li>
            ))}
          </ul>
          {cat.artistas.length > ver && (
            <button onClick={() => setVer(ver + 80)} className="mt-3 text-xs text-zinc-400 hover:text-zinc-100">
              Ver más ({cat.artistas.length - ver} quedan)
            </button>
          )}
        </>
      )}
    </Seccion>
  );
}

// ── Ficha de artista ─────────────────────────────────────────────────────

function FichaArtista({ id }) {
  const q = useQuery({ queryKey: ["red-artista", id], queryFn: () => fetchRedArtista(id) });
  const [verRecop, setVerRecop] = useState(false);
  if (!q.data) return <Cargando q={q} />;
  const a = q.data;
  const principales = a.discogs_sellos.filter((x) => x.tipo === "propio" || x.tipo === "colaboracion");
  const recop = a.discogs_sellos.filter((x) => x.tipo !== "propio" && x.tipo !== "colaboracion");
  return (
    <div className="max-w-5xl p-6">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold text-zinc-50">{a.name}</h1>
        <Owned artist={a.name} />
        <Escuchas n={a.plays} />
      </div>
      {a.tambien?.length > 0 && (
        <div className="mt-1 text-xs text-zinc-500">También en tu colección como: {a.tambien.join(" · ")}</div>
      )}

      <Seccion titulo="Sus sellos en tu colección" n={a.sellos.length} ayuda="y qué otros artistas tuyos están en cada uno">
        {a.sellos.length === 0 && <p className="text-xs text-zinc-500">Ningún disco suyo tuyo tiene el sello puesto.</p>}
        <div className="grid md:grid-cols-2 gap-3">
          {a.sellos.map((s) => (
            <div key={s.key} className="rounded border border-zinc-800 p-3">
              <SelloLink k={s.key} name={s.name} className="font-medium" />
              <ul className="mt-1">
                {s.discos.map((d) => (
                  <li key={d.id} className="text-xs leading-5 truncate">
                    <span className="text-zinc-500 tabular-nums mr-2">{(d.year || "").slice(0, 4)}</span>
                    <span className="text-zinc-300">{d.name}</span>
                  </li>
                ))}
              </ul>
              {s.companeros.length > 0 && (
                <div className="mt-2 text-xs text-zinc-500">
                  Con{" "}
                  {s.companeros.slice(0, 15).map((c, i) => (
                    <span key={c.id}>
                      {i > 0 && ", "}
                      <ArtistaLink id={c.id} name={c.name} />
                    </span>
                  ))}
                  {s.companeros.length > 15 && <> y {s.companeros.length - 15} más</>}
                </div>
              )}
            </div>
          ))}
        </div>
      </Seccion>

      <Seccion titulo="Otros sellos por los que ha pasado" n={principales.length} ayuda="según su discografía en Discogs y MusicBrainz">
        <SellosDiscogs lista={principales} />
        {recop.length > 0 && (
          <>
            <button onClick={() => setVerRecop(!verRecop)} className="mt-3 text-xs text-zinc-400 hover:text-zinc-100">
              {verRecop ? "Ocultar" : "Ver"} {recop.length} sellos de reediciones y recopilatorios
            </button>
            {verRecop && <SellosDiscogs lista={recop} />}
          </>
        )}
      </Seccion>
    </div>
  );
}

function SellosDiscogs({ lista }) {
  return (
    <ul className="space-y-2 mt-2">
      {lista.map((x) => (
        <li key={x.key}>
          <div className="flex flex-wrap items-center gap-2">
            <SelloLink k={x.key} name={x.name} />
            {x.tuyo ? <Badge tono="green">ya tienes este sello</Badge> : <Badge tono="amber">por buscar</Badge>}
            {x.major && <Badge>major</Badge>}
            <Badge>{TIPO_TEXTO[x.tipo]}</Badge>
            {x.otros_tuyos > 0 && <span className="text-xs text-zinc-500">+{x.otros_tuyos} artistas tuyos más</span>}
          </div>
          <ul className="ml-3">
            {x.discos.slice(0, 3).map((d, i) => (
              <DiscoLinea key={i} d={d} />
            ))}
          </ul>
        </li>
      ))}
    </ul>
  );
}
