import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { arrancarMusicBrainz, fetchMusicBrainz, fetchSellosPorBuscar } from "../api.js";
import { Cargando, Selector, Toggle } from "./ui.jsx";
import { SugeridoLinea } from "./MisSellos.jsx";

export default function SellosPorBuscar() {
  const [majors, setMajors] = useState(false);
  const [recopilatorios, setRecopilatorios] = useState(false);
  const [minArtistas, setMinArtistas] = useState("2");
  const [soloPropios, setSoloPropios] = useState(false);
  const [q, setQ] = useState("");
  const [ver, setVer] = useState(80);

  const query = useQuery({
    queryKey: ["sellos-por-buscar", majors, recopilatorios, minArtistas],
    queryFn: () => fetchSellosPorBuscar({ majors, recopilatorios, minArtistas }),
    staleTime: 300_000,
  });

  const lista = useMemo(() => {
    const ql = q.trim().toLowerCase();
    return (query.data || []).filter(
      (x) =>
        (!soloPropios || x.propios.length > 0) &&
        (!ql ||
          x.name.toLowerCase().includes(ql) ||
          [...x.propios, ...x.colaboraciones].some((a) => a.name.toLowerCase().includes(ql)))
    );
  }, [query.data, q, soloPropios]);

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-5xl mx-auto p-6">
        <h1 className="text-xl font-semibold text-zinc-50">Sellos por buscar</h1>
        <p className="mt-1 text-sm text-zinc-400">
          Sellos de los que no tienes nada pero por los que han pasado tus artistas, según su discografía en Discogs y MusicBrainz. Primero los
          que reúnen más artistas tuyos con discos propios; las remezclas y producciones cuentan menos. Los recopilatorios, CD de
          revistas, promos y reediciones tardías quedan fuera salvo que los pidas.
        </p>
        <EstadoMusicBrainz />
        <div className="mt-4 flex flex-wrap items-center gap-4 border-y border-zinc-800 py-2">
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Filtrar por sello o artista…"
            className="bg-zinc-900 border border-zinc-800 rounded px-2 py-1 text-xs w-56 focus:outline-none focus:border-zinc-600"
          />
          <label className="text-xs text-zinc-400 flex items-center gap-1.5">
            Mínimo
            <Selector
              value={minArtistas}
              onChange={setMinArtistas}
              opciones={[
                ["1", "1 artista tuyo"],
                ["2", "2 artistas tuyos"],
                ["3", "3 artistas tuyos"],
                ["5", "5 artistas tuyos"],
              ]}
            />
          </label>
          <Toggle checked={soloPropios} onChange={setSoloPropios}>
            Con discos propios (no solo remezclas)
          </Toggle>
          <Toggle checked={recopilatorios} onChange={setRecopilatorios}>
            Contar recopilatorios y reediciones
          </Toggle>
          <Toggle checked={majors} onChange={setMajors}>
            Incluir multinacionales
          </Toggle>
          <span className="ml-auto text-xs text-zinc-500">{lista.length} sellos</span>
        </div>
        <Cargando q={query} texto="Calculando… (la primera vez tarda unos segundos)" />
        <ul className="mt-4 space-y-2">
          {lista.slice(0, ver).map((x) => (
            <SugeridoLinea key={x.key} x={x} />
          ))}
        </ul>
        {lista.length > ver && (
          <button onClick={() => setVer(ver + 100)} className="mt-4 text-xs text-zinc-400 hover:text-zinc-100">
            Ver más ({lista.length - ver} quedan)
          </button>
        )}
      </div>
    </div>
  );
}

function EstadoMusicBrainz() {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["musicbrainz"],
    queryFn: fetchMusicBrainz,
    refetchInterval: (query) => (query.state.data?.corriendo ? 10000 : false),
  });
  const arrancar = useMutation({
    mutationFn: arrancarMusicBrainz,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["musicbrainz"] }),
  });
  const e = q.data;
  if (!e) return null;
  const ok = e.por_estado?.ok || 0;
  const faltan = Math.max(0, e.con_mbid - ok);
  return (
    <div className="mt-4 rounded border border-zinc-800 p-3 text-xs text-zinc-400 flex flex-wrap items-center gap-3">
      <span>
        Discografías de MusicBrainz: {ok.toLocaleString("es")} de {e.con_mbid.toLocaleString("es")} artistas
        {e.corriendo && (
          <>
            {" "}
            — trayendo {e.hechos}/{e.total} (una por segundo; la lista se rehace cada 10 min)
          </>
        )}
      </span>
      {!e.corriendo && faltan > 0 && (
        <button
          onClick={() => arrancar.mutate()}
          disabled={arrancar.isPending}
          className="ml-auto rounded border border-zinc-700 px-2 py-0.5 text-zinc-300 hover:bg-zinc-800"
        >
          Traer las {faltan.toLocaleString("es")} que faltan (~{Math.ceil((faltan * 1.5) / 60)} min)
        </button>
      )}
      {faltan > 0 && (
        <span className="w-full text-zinc-500">
          Sin ellas solo se ven los sellos de rarezas y ediciones sueltas de Discogs: los discos normales de Discogs no
          traen sello.
        </span>
      )}
    </div>
  );
}
