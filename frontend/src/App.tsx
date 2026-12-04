import { NavLink, Navigate, Outlet, Route, Routes } from "react-router-dom";
import { ErrorApi } from "./api/cliente";
import { Entrar } from "./pantallas/Entrar";
import { Campos } from "./pantallas/Campos";
import { Labores } from "./pantallas/Labores";
import { Lluvias } from "./pantallas/Lluvias";
import { Valores } from "./pantallas/Valores";
import { useSesion, useYo } from "./sesion";
import { Aviso, Cargando } from "./ui/comunes";

/** Secciones de la navegación de abajo. Se suman a medida que se construye cada pantalla. */
const SECCIONES = [
  { ruta: "/labores", texto: "Labores" },
  { ruta: "/lluvias", texto: "Lluvias" },
  { ruta: "/campos", texto: "Campos" },
  { ruta: "/valores", texto: "Valores" },
];

export function App() {
  const { haySesion } = useSesion();
  if (haySesion === null) return <Cargando />;
  if (!haySesion) return <Entrar />;
  return <ConSesion />;
}

function ConSesion() {
  const yo = useYo();
  const { salir } = useSesion();

  if (yo.isPending) return <Cargando />;
  if (yo.isError) {
    const sinAcceso = yo.error instanceof ErrorApi && yo.error.codigo === "sin_acceso";
    return (
      <main className="centrado">
        <Aviso tipo="error">{sinAcceso ? yo.error.message : `No se pudo cargar tu cuenta. ${yo.error.message}`}</Aviso>
        {!sinAcceso && <button className="boton boton--principal" onClick={() => yo.refetch()}>Reintentar</button>}
        <button className="boton" style={{ marginTop: "0.75rem" }} onClick={() => void salir()}>Salir</button>
      </main>
    );
  }

  return (
    <Routes>
      <Route element={<Marco establecimiento={yo.data.establecimiento.nombre} rol={yo.data.rol} />}>
        <Route path="/labores" element={<Labores />} />
        <Route path="/lluvias" element={<Lluvias />} />
        <Route path="/campos" element={<Campos />} />
        <Route path="/valores" element={<Valores />} />
        <Route path="*" element={<Navigate to="/lluvias" replace />} />
      </Route>
    </Routes>
  );
}

function Marco({ establecimiento, rol }: { establecimiento: string; rol: "dueno" | "encargado" }) {
  const { salir } = useSesion();
  return (
    <div className="app">
      <header className="encabezado">
        <div>
          <div className="encabezado__nombre">{establecimiento}</div>
          <div className="encabezado__rol">{rol === "dueno" ? "Dueño" : "Encargado"}</div>
        </div>
        <button className="boton boton--chico" onClick={() => void salir()}>Salir</button>
      </header>
      <main className="contenido">
        <Outlet />
      </main>
      <nav className="nav" aria-label="Secciones">
        {SECCIONES.map((s) => (
          <NavLink key={s.ruta} to={s.ruta}>{s.texto}</NavLink>
        ))}
      </nav>
    </div>
  );
}
