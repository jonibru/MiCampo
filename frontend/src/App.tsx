import { useEffect, useRef, useState } from "react";
import { Link, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useOrigen } from "./ui/volver";
import { GuardiaSalida } from "./ui/GuardiaSalida";
import { ErrorApi } from "./api/cliente";
import { Entrar } from "./pantallas/Entrar";
import { Campos } from "./pantallas/Campos";
import { Configurar } from "./pantallas/Configurar";
import { Historial } from "./pantallas/Historial";
import { Inicio } from "./pantallas/Inicio";
import { Labores } from "./pantallas/Labores";
import { CargarLabor } from "./pantallas/labores/CargarLabor";
import { DetalleLabor } from "./pantallas/labores/DetalleLabor";
import { Lluvias } from "./pantallas/Lluvias";
import { Productos } from "./pantallas/Productos";
import { Valores } from "./pantallas/Valores";
import { useSesion, useYo } from "./sesion";
import { Aviso, Cargando, Dialogo } from "./ui/comunes";
import { NOMBRE_CARGA, ProveedorCargaEnCurso, useCargaSinGuardar, type TipoCarga } from "./ui/cargaEnCurso";
import { Icono, type NombreIcono } from "./ui/iconos";

/** Barra de abajo (RF-43). `tambien`: rutas que dependen de esa sección y la dejan marcada. */
const SECCIONES: { ruta: string; texto: string; icono: NombreIcono; tambien: string[] }[] = [
  { ruta: "/configurar", texto: "Configurar", icono: "configurar", tambien: ["/campos", "/valores", "/productos"] },
  { ruta: "/inicio", texto: "Inicio", icono: "inicio", tambien: [] },
  { ruta: "/historial", texto: "Historial", icono: "historial", tambien: ["/labores", "/lluvias"] },
];

/** Lo que abre "Cargar datos". Compra se suma cuando exista su pantalla. */
const CARGAS: { tipo: TipoCarga; a: string; titulo: string; detalle: string; icono: NombreIcono }[] = [
  { tipo: "labor", a: "/labores/nueva", titulo: "Labor", detalle: "Siembra, pulverización, carpida", icono: "labor" },
  { tipo: "lluvia", a: "/lluvias", titulo: "Lluvia", detalle: "Milímetros del día", icono: "lluvia" },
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

  if (yo.isPending) return <CargandoCuenta />;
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
      <Route element={<Marco />}>
        <Route path="/inicio" element={<Inicio />} />
        <Route path="/historial" element={<Historial />} />
        <Route path="/configurar" element={<Configurar />} />
        <Route path="/labores" element={<Labores />} />
        <Route path="/labores/nueva" element={<CargarLabor />} />
        <Route path="/labores/:id" element={<DetalleLabor />} />
        <Route path="/lluvias" element={<Lluvias />} />
        <Route path="/campos" element={<Campos />} />
        <Route path="/valores" element={<Valores />} />
        <Route path="/productos" element={<Productos />} />
        <Route path="*" element={<Navigate to="/inicio" replace />} />
      </Route>
    </Routes>
  );
}

/**
 * Lo primero que se le pide al backend. Si estuvo sin uso, el servidor se duerme y tarda en despertarse (hasta un
 * minuto): pasado un rato, la pantalla lo dice en vez de quedar muda.
 */
function CargandoCuenta() {
  const [demora, setDemora] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setDemora(true), 5000);
    return () => clearTimeout(t);
  }, []);
  return <Cargando texto={demora ? "Conectando con el sistema… Si estuvo un rato sin uso, puede tardar hasta un minuto." : undefined} />;
}

function Marco() {
  // La ruta acepta barra final y mayúsculas: la sección marcada también.
  const pathname = useLocation().pathname.replace(/\/+$/, "").toLowerCase();
  const [cargando, setCargando] = useState(false);
  const bajando = useBajando();
  // Al cambiar de pantalla (por ejemplo, con el botón Atrás del celular) el menú de cargar no queda abierto.
  useEffect(() => setCargando(false), [pathname]);

  return (
    <ProveedorCargaEnCurso>
    <div className="app">
      <main className="contenido">
        {/* La clave hace que cada pantalla nueva entre con su animación (estilos.css, .pantalla-entra). */}
        <div key={pathname} className="pantalla-entra"><Outlet /></div>
      </main>
      <button type="button" className={`cargar${bajando ? " cargar--chico" : ""}`} aria-label="Cargar datos" onClick={() => setCargando(true)}>
        <Icono nombre="mas" />
        {!bajando && <span aria-hidden="true">Cargar datos</span>}
      </button>
      <nav className="barra" aria-label="Secciones">
        {SECCIONES.map((s) => {
          const activa = [s.ruta, ...s.tambien].some((r) => pathname === r || pathname.startsWith(`${r}/`));
          return (
            <Link key={s.ruta} to={s.ruta} aria-current={activa ? "page" : undefined}>
              <span className="barra__icono"><Icono nombre={s.icono} /></span>
              <span>{s.texto}</span>
            </Link>
          );
        })}
      </nav>
      {cargando && <CargarDatos alCerrar={() => setCargando(false)} />}
      <GuardiaSalida />
    </div>
    </ProveedorCargaEnCurso>
  );
}

function CargarDatos({ alCerrar }: { alCerrar: () => void }) {
  const navegar = useNavigate();
  const origen = useOrigen();
  const sinGuardar = useCargaSinGuardar();
  // Elegir otra carga con una a medias pregunta antes de descartarla.
  const [aDescartar, setADescartar] = useState<{ carga: (typeof CARGAS)[number]; perdida: TipoCarga } | null>(null);
  const ir = (c: (typeof CARGAS)[number]) => { alCerrar(); navegar(c.a, { state: origen(c.a) }); };

  if (aDescartar) {
    return (
      <Dialogo titulo={`¿Descartar ${NOMBRE_CARGA[aDescartar.perdida]} sin guardar?`} alCerrar={alCerrar}>
        <p style={{ marginTop: 0 }}>Tenés {NOMBRE_CARGA[aDescartar.perdida]} a medio cargar. Si seguís, se pierde lo escrito.</p>
        <div className="menu">
          <button type="button" className="boton boton--principal" onClick={alCerrar}>Seguir con {NOMBRE_CARGA[aDescartar.perdida]}</button>
          <button type="button" className="boton boton--peligro" style={{ width: "100%" }} onClick={() => ir(aDescartar.carga)}>
            Descartar y cargar {NOMBRE_CARGA[aDescartar.carga.tipo]}
          </button>
        </div>
      </Dialogo>
    );
  }

  return (
    <Dialogo titulo="¿Qué querés cargar?" alCerrar={alCerrar}>
      <ul className="menu">
        {CARGAS.map((c) => (
          <li key={c.a}>
            <button type="button" className="menu__opcion menu__opcion--claro" onClick={() => {
              const perdida = sinGuardar(c.tipo);
              if (perdida) setADescartar({ carga: c, perdida });
              else ir(c);
            }}>
              <span className="menu__circulo"><Icono nombre={c.icono} tamano={24} /></span>
              <span className="menu__textos">
                <span className="menu__titulo">{c.titulo}</span>
                <span className="menu__detalle">{c.detalle}</span>
              </span>
            </button>
          </li>
        ))}
        <li>
          <button type="button" className="boton" style={{ width: "100%" }} onClick={alCerrar}>Cancelar</button>
        </li>
      </ul>
    </Dialogo>
  );
}

/** El botón "Cargar datos" se achica a "+" mientras se baja y vuelve a crecer al subir (RF-43). */
function useBajando(): boolean {
  const [bajando, setBajando] = useState(false);
  const ultimo = useRef(0);
  useEffect(() => {
    const alMover = () => {
      const y = window.scrollY;
      if (Math.abs(y - ultimo.current) < 8) return;
      setBajando(y > ultimo.current && y > 40);
      ultimo.current = y;
    };
    window.addEventListener("scroll", alMover, { passive: true });
    return () => window.removeEventListener("scroll", alMover);
  }, []);
  return bajando;
}
