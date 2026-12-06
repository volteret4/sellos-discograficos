import { useEffect, useState } from "react";

// ── Rutas con # (enlazables, y atrás/adelante del navegador funcionan) ──
export function useHashRoute() {
  const leer = () => decodeURIComponent(location.hash.replace(/^#\/?/, "")).split("/");
  const [ruta, setRuta] = useState(leer);
  useEffect(() => {
    const on = () => setRuta(leer());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return ruta;
}

export const hrefSello = (key) => `#/sello/${encodeURIComponent(key)}`;
export const hrefArtista = (id) => `#/artista/${id}`;

export function SelloLink({ k, name, className = "" }) {
  return (
    <a href={hrefSello(k)} className={`text-amber-300 hover:text-amber-200 hover:underline ${className}`}>
      {name}
    </a>
  );
}

export function ArtistaLink({ id, name, className = "" }) {
  return (
    <a href={hrefArtista(id)} className={`text-sky-300 hover:text-sky-200 hover:underline ${className}`}>
      {name}
    </a>
  );
}

// Hueco para los iconos de ya-lo-tengo (owned-badges.js los pinta dentro).
export function Owned({ artist, album }) {
  if (!artist) return null;
  return (
    <span className="inline-flex shrink-0 align-middle" data-owned-artist={artist} data-owned-album={album || undefined}>
      <span data-owned-slot />
    </span>
  );
}

export function Seccion({ titulo, n, ayuda, children, acciones }) {
  return (
    <section className="mt-8">
      <div className="flex items-baseline gap-3 border-b border-zinc-800 pb-1 mb-3">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-zinc-300">
          {titulo}
          {n != null && <span className="ml-2 text-zinc-500 font-normal">{n}</span>}
        </h2>
        {ayuda && <span className="text-xs text-zinc-500">{ayuda}</span>}
        <div className="ml-auto">{acciones}</div>
      </div>
      {children}
    </section>
  );
}

export function Badge({ children, tono = "zinc", title }) {
  const tonos = {
    zinc: "bg-zinc-800 text-zinc-300",
    amber: "bg-amber-900/50 text-amber-200",
    sky: "bg-sky-900/50 text-sky-200",
    red: "bg-red-900/40 text-red-200",
    green: "bg-emerald-900/50 text-emerald-200",
  };
  return (
    <span title={title} className={`inline-block rounded px-1.5 py-0.5 text-[10px] uppercase tracking-wide ${tonos[tono]}`}>
      {children}
    </span>
  );
}

export function Externo({ href, children }) {
  if (!href) return null;
  return (
    <a href={href} target="_blank" rel="noreferrer" className="text-xs text-zinc-400 hover:text-zinc-100 underline underline-offset-2">
      {children}
    </a>
  );
}

// Dónde buscar algo que no tienes.
export function BuscarFuera({ q, artista, tipo = "artist" }) {
  const e = encodeURIComponent(q);
  return (
    <span className="inline-flex gap-2">
      <Externo href={`https://www.discogs.com/search/?q=${e}&type=${tipo === "label" ? "label" : "artist"}`}>Discogs</Externo>
      <Externo href={`https://bandcamp.com/search?q=${e}`}>Bandcamp</Externo>
      <Externo href={`https://www.youtube.com/results?search_query=${encodeURIComponent(artista ? `${q} ${artista}` : q)}`}>YouTube</Externo>
      {tipo !== "label" && <Externo href={`https://www.last.fm/music/${e}`}>Last.fm</Externo>}
    </span>
  );
}

export function DiscoLinea({ d, conSello }) {
  const texto = (
    <>
      {d.year ? <span className="text-zinc-500 tabular-nums mr-2">{String(d.year).slice(0, 4)}</span> : null}
      <span className="text-zinc-200">{d.title || d.name}</span>
      {d.format && <span className="text-zinc-600 ml-2 text-xs">{d.format}</span>}
      {conSello && d.sello && <span className="text-zinc-600 ml-2 text-xs">· {d.sello}</span>}
    </>
  );
  return (
    <li className="truncate text-xs leading-5">
      {d.url ? (
        <a href={d.url} target="_blank" rel="noreferrer" className="hover:underline">
          {texto}
        </a>
      ) : (
        texto
      )}
    </li>
  );
}

export function Escuchas({ n }) {
  if (!n) return null;
  return (
    <span className="text-[11px] text-zinc-500 tabular-nums" title="Escuchas (ListenBrainz/Last.fm)">
      ♪ {n.toLocaleString("es")}
    </span>
  );
}

export function Cargando({ q, texto = "Cargando…" }) {
  if (q.isLoading) return <p className="text-zinc-500 text-sm p-6">{texto}</p>;
  if (q.isError) return <p className="text-red-400 text-sm p-6">Error: {String(q.error?.message || q.error)}</p>;
  return null;
}

export function Toggle({ checked, onChange, children }) {
  return (
    <label className="inline-flex items-center gap-1.5 text-xs text-zinc-400 cursor-pointer select-none">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="accent-zinc-300" />
      {children}
    </label>
  );
}

export function Selector({ value, onChange, opciones }) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="bg-zinc-900 border border-zinc-800 rounded px-2 py-1 text-xs focus:outline-none focus:border-zinc-600"
    >
      {opciones.map(([v, l]) => (
        <option key={v} value={v}>
          {l}
        </option>
      ))}
    </select>
  );
}
