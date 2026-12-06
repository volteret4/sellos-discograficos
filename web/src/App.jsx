import Navegador from "./components/Navegador.jsx";
import MisSellos from "./components/MisSellos.jsx";
import SellosPorBuscar from "./components/SellosPorBuscar.jsx";
import ArtistasPorBuscar from "./components/ArtistasPorBuscar.jsx";
import { useHashRoute } from "./components/ui.jsx";

const PESTANAS = [
  { ruta: "sello", href: "#/sello", texto: "Mis sellos", activa: (r) => r === "sello" || r === "artista" || r === "" },
  { ruta: "sellos-por-buscar", href: "#/sellos-por-buscar", texto: "Sellos por buscar" },
  { ruta: "artistas-por-buscar", href: "#/artistas-por-buscar", texto: "Artistas por buscar" },
  { ruta: "navegador", href: "#/navegador", texto: "Navegador (productores, masters)" },
];

export default function App() {
  const [seccion = "", arg] = useHashRoute();

  let vista;
  if (seccion === "sellos-por-buscar") vista = <SellosPorBuscar />;
  else if (seccion === "artistas-por-buscar") vista = <ArtistasPorBuscar />;
  else if (seccion === "navegador") vista = <Navegador />;
  else vista = <MisSellos sello={seccion === "sello" ? arg : null} artista={seccion === "artista" ? Number(arg) : null} />;

  return (
    <div className="h-screen flex flex-col">
      <header className="flex items-center gap-6 px-4 py-2.5 border-b border-zinc-800 shrink-0">
        <a href="#/sello" className="font-semibold text-zinc-50">
          Sellos
        </a>
        <nav className="flex gap-1">
          {PESTANAS.map((p) => {
            const activa = p.activa ? p.activa(seccion) : seccion === p.ruta;
            return (
              <a
                key={p.ruta}
                href={p.href}
                className={`px-3 py-1 rounded text-xs ${activa ? "bg-zinc-100 text-zinc-900" : "text-zinc-400 hover:text-zinc-100 hover:bg-zinc-900"}`}
              >
                {p.texto}
              </a>
            );
          })}
        </nav>
      </header>
      <main className="flex-1 min-h-0">{vista}</main>
    </div>
  );
}
