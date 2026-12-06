import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { fetchArtistasPorBuscar, fetchCatalogos, pedirCatalogosTop } from "../api.js";
import { BuscarFuera, Cargando, DiscoLinea, SelloLink, Selector } from "./ui.jsx";

const ESTADO_TEXTO = { ok: "traídos", pendiente: "en cola", trayendo: "trayéndose", error: "con error" };

export default function ArtistasPorBuscar() {
  const qc = useQueryClient();
  const [minSellos, setMinSellos] = useState("1");
  const [desde, setDesde] = useState("");
  const [q, setQ] = useState("");
  const [ver, setVer] = useState(80);

  const estadoQ = useQuery({
    queryKey: ["catalogos"],
    queryFn: fetchCatalogos,
    refetchInterval: (query) => (query.state.data?.en_cola > 0 ? 5000 : false),
  });
  const trabajando = estadoQ.data?.en_cola > 0;

  const query = useQuery({
    queryKey: ["artistas-por-buscar", minSellos, desde],
    queryFn: () => fetchArtistasPorBuscar({ minSellos, desde }),
    // Mientras entran catálogos, la lista va creciendo.
    refetchInterval: trabajando ? 15000 : false,
  });

  const pedir = useMutation({
    mutationFn: () => pedirCatalogosTop(30),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["catalogos"] }),
  });

  const lista = useMemo(() => {
    const ql = q.trim().toLowerCase();
    return (query.data?.artistas || []).filter(
      (a) => !ql || a.name.toLowerCase().includes(ql) || a.sellos.some((s) => s.name.toLowerCase().includes(ql))
    );
  }, [query.data, q]);

  const est = estadoQ.data;
  const resumen = est
    ? Object.entries(est.por_estado)
        .map(([k, n]) => `${n} ${ESTADO_TEXTO[k] || k}`)
        .join(" · ") || "ningún catálogo traído todavía"
    : "";

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-5xl mx-auto p-6">
        <h1 className="text-xl font-semibold text-zinc-50">Artistas por buscar</h1>
        <p className="mt-1 text-sm text-zinc-400">
          Artistas que no tienes y que sacan discos en tus sellos, según los catálogos de Discogs. Primero los que Last.fm da
          como parecidos a artistas tuyos, luego los que aparecen en más sellos tuyos y en los sellos donde tienes más
          artistas y más escuchas. Las colaboraciones con artistas tuyos no salen.
        </p>

        <div className="mt-4 rounded border border-zinc-800 p-3 text-xs text-zinc-400 flex flex-wrap items-center gap-3">
          <span>
            Catálogos: {resumen}
            {est?.actual?.name && <> — ahora: {est.actual.name}</>}
          </span>
          {est && !est.token && <span className="text-amber-300">Sin DISCOGS_TOKEN: va a menos de la mitad de velocidad.</span>}
          <button
            onClick={() => pedir.mutate()}
            disabled={pedir.isPending || trabajando}
            className="ml-auto rounded border border-zinc-700 px-2 py-0.5 text-zinc-300 hover:bg-zinc-800 disabled:opacity-50"
          >
            Traer los catálogos de mis 30 sellos principales
          </button>
          <span className="w-full text-zinc-500">
            También puedes traer el de un sello concreto desde su ficha en «Mis sellos». Los catálogos se guardan y se
            refrescan a los 60 días.
          </span>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-4 border-y border-zinc-800 py-2">
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Filtrar por artista o sello…"
            className="bg-zinc-900 border border-zinc-800 rounded px-2 py-1 text-xs w-56 focus:outline-none focus:border-zinc-600"
          />
          <Selector
            value={minSellos}
            onChange={setMinSellos}
            opciones={[
              ["1", "En 1 sello tuyo o más"],
              ["2", "En 2 sellos tuyos o más"],
              ["3", "En 3 sellos tuyos o más"],
            ]}
          />
          <Selector
            value={desde}
            onChange={setDesde}
            opciones={[
              ["", "Cualquier año"],
              ["2020", "Desde 2020"],
              ["2015", "Desde 2015"],
              ["2010", "Desde 2010"],
              ["2000", "Desde 2000"],
            ]}
          />
          <span className="ml-auto text-xs text-zinc-500">
            {lista.length} artistas · {query.data?.catalogos ?? 0} catálogos
          </span>
        </div>

        <Cargando q={query} />
        <ul className="mt-4 divide-y divide-zinc-900">
          {lista.slice(0, ver).map((a) => (
            <li key={a.name} className="py-2.5">
              <div className="flex flex-wrap items-baseline gap-2">
                <span className="text-zinc-50 font-medium">{a.name}</span>
                <span className="text-xs text-zinc-500">
                  {a.n} {a.n === 1 ? "lanzamiento" : "lanzamientos"}
                  {a.hasta && <> · último {a.hasta}</>}
                </span>
                <span className="text-xs text-zinc-400">
                  en{" "}
                  {a.sellos.map((s, i) => (
                    <span key={s.key}>
                      {i > 0 && ", "}
                      <SelloLink k={s.key} name={s.name} />
                    </span>
                  ))}
                </span>
                <span className="ml-auto">
                  <BuscarFuera q={a.name} />
                </span>
              </div>
              {a.parecido_a?.length > 0 && (
                <div className="text-xs text-emerald-300/80">Parecido a {a.parecido_a.slice(0, 6).join(", ")}</div>
              )}
              <ul className="ml-3">
                {a.discos.slice(0, 3).map((d, i) => (
                  <DiscoLinea key={i} d={d} />
                ))}
              </ul>
            </li>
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
