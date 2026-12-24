import { useEffect, useState } from "react";
import { Link, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useOrigen } from "./ui/volver";
import { GuardiaSalida } from "./ui/GuardiaSalida";
import { PantallaConError } from "./ui/PantallaConError";
import { ErrorApi } from "./api/cliente";
import { falloSinDatos } from "./api/consultas";
import { DatosGuardados } from "./ui/DatosGuardados";
import { Entrar } from "./pantallas/Entrar";
import { CrearCuenta } from "./pantallas/CrearCuenta";
import { Campos } from "./pantallas/Campos";
import { CargarGasoil } from "./pantallas/CargarGasoil";
import { Compras } from "./pantallas/Compras";
import { CargarCompra } from "./pantallas/CargarCompra";
import { Gasoil } from "./pantallas/Gasoil";
import { Historial } from "./pantallas/Historial";
import { Inicio } from "./pantallas/Inicio";
import { CargarLabor } from "./pantallas/labores/CargarLabor";
import { DetalleLabor } from "./pantallas/labores/DetalleLabor";
import { Lluvias } from "./pantallas/Lluvias";
import { Mas } from "./pantallas/Mas";
import { PuntosLluvia } from "./pantallas/PuntosLluvia";
import { Productos } from "./pantallas/Productos";
import { Gastos } from "./pantallas/Gastos";
import { GastoCampana } from "./pantallas/GastoCampana";
import { GastoPeriodo } from "./pantallas/GastoPeriodo";
import { CargarOrden } from "./pantallas/ordenes/CargarOrden";
import { DetalleOrden } from "./pantallas/ordenes/DetalleOrden";
import { Ordenes } from "./pantallas/ordenes/Ordenes";
import { CargarSilobolsa } from "./pantallas/CargarSilobolsa";
import { DetalleSilobolsa } from "./pantallas/DetalleSilobolsa";
import { Silobolsas } from "./pantallas/Silobolsas";
import { Lotes } from "./pantallas/Lotes";
import { CalculadoraLote } from "./pantallas/margen/CalculadoraLote";
import { Calculadoras } from "./pantallas/margen/Calculadoras";
import { DetalleLote } from "./pantallas/DetalleLote";
import { Valores } from "./pantallas/Valores";
import { useSesion, useYo } from "./sesion";
import { Aviso, Cargando, Dialogo } from "./ui/comunes";
import { NOMBRE_CARGA, ProveedorCargaEnCurso, useCargaSinGuardar, type TipoCarga } from "./ui/cargaEnCurso";
import { Icono, type NombreIcono } from "./ui/iconos";
import logo from "./ui/logo-mi-campo.webp";

/**
 * Secciones (RF-43): la misma barra va abajo en el celular y a la izquierda en pantallas anchas.
 * `tambien`: rutas que dependen de esa sección y la dejan marcada.
 */
const SECCIONES: { ruta: string; texto: string; icono: NombreIcono; tambien: string[] }[] = [
  { ruta: "/inicio", texto: "Inicio", icono: "inicio", tambien: [] },
  { ruta: "/lotes", texto: "Lotes", icono: "lotes", tambien: [] },
  { ruta: "/historial", texto: "Historial", icono: "historial", tambien: ["/labores", "/lluvias"] },
  { ruta: "/mas", texto: "Más", icono: "puntos", tambien: ["/productos", "/valores", "/campos", "/puntos-lluvia", "/compras", "/gasoil", "/gastos", "/silobolsas", "/ordenes", "/cuanto-me-deja"] },
];

/** Lo que abre "Cargar". */
const CARGAS: { tipo: TipoCarga; a: string; titulo: string; detalle: string; icono: NombreIcono }[] = [
  { tipo: "labor", a: "/labores/nueva", titulo: "Labor", detalle: "Siembra, pulverización, carpida", icono: "labor" },
  { tipo: "orden", a: "/ordenes/nueva", titulo: "Orden para el plaguero", detalle: "Qué va en cada tachada, para mandarle", icono: "pulverizacion" },
  { tipo: "lluvia", a: "/lluvias", titulo: "Lluvia", detalle: "Milímetros del día", icono: "lluvia" },
  { tipo: "gasoil", a: "/gasoil/nuevo", titulo: "Gasoil que trajeron", detalle: "Litros que llegaron o retiraste", icono: "gasoil" },
  { tipo: "compra", a: "/compras/nueva", titulo: "Compra", detalle: "Insumos o gasoil que compraste", icono: "compra" },
  { tipo: "silobolsa", a: "/silobolsas/nueva", titulo: "Silobolsa", detalle: "Grano embolsado, en el lote o en la casa", icono: "silobolsa" },
];

/** Pantallas donde "Cargar" no va: la configuración y lo que se consulta desde Más. */
const SIN_CARGAR = ["/mas", "/productos", "/valores", "/campos", "/puntos-lluvia", "/compras", "/gasoil", "/gastos", "/silobolsas", "/ordenes", "/cuanto-me-deja"];

/** Pantallas con botones contra el borde derecho ("Anular", las flechas del mes): ahí "Cargar" es siempre un "+". */
const CARGAR_CHICO = ["/historial", "/lluvias"];

/** Verdadero cuando la pantalla ya bajó un poco: ahí "Cargar" se achica a un "+". */
function useBajando() {
  const [bajando, setBajando] = useState(false);
  useEffect(() => {
    const mirar = () => setBajando(window.scrollY > 40);
    mirar();
    window.addEventListener("scroll", mirar, { passive: true });
    return () => window.removeEventListener("scroll", mirar);
  }, []);
  return bajando;
}

/** Pantallas de carga: no marcan ninguna sección, porque cargar no es consultar. */
const RUTAS_DE_CARGA = ["/labores/nueva", "/gasoil/nuevo", "/compras/nueva", "/silobolsas/nueva", "/ordenes/nueva"];


export function App() {
  const { haySesion } = useSesion();
  if (haySesion === null) return <EsperaInicial />;
  if (!haySesion) {
    return (
      <Routes>
        <Route path="/crear-cuenta" element={<CrearCuenta />} />
        <Route path="*" element={<Entrar />} />
      </Routes>
    );
  }
  return <ConSesion />;
}

/**
 * Labores dejó de ser un listado aparte: es el Historial filtrado (crítica del 15/12, F6; decisión del 18/12/2026).
 * Los enlaces viejos, también el de la alerta de Inicio (?ver=costo-incompleto), siguen andando.
 */
function LaboresEnHistorial() {
  const { search, state } = useLocation();
  const ver = new URLSearchParams(search).get("ver");
  return <Navigate to={ver ? `/historial?ver=${encodeURIComponent(ver)}` : "/historial?tipo=labor"} state={state} replace />;
}

function ConSesion() {
  const yo = useYo();
  const { salir } = useSesion();

  if (yo.isPending) return <CargandoCuenta />;
  // Sin señal, con la cuenta guardada en el celular, se entra igual con lo guardado.
  if (falloSinDatos(yo)) {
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
        <Route path="/lotes" element={<Lotes />} />
        <Route path="/lotes/:id" element={<DetalleLote />} />
        <Route path="/mas" element={<Mas />} />
        <Route path="/configurar" element={<Navigate to="/mas" replace />} />
        <Route path="/gastos" element={<Gastos />} />
        <Route path="/gastos/periodo" element={<GastoPeriodo />} />
        <Route path="/gastos/campana/:cultivoId/:campana" element={<GastoCampana />} />
        <Route path="/gasoil" element={<Gasoil />} />
        <Route path="/gasoil/nuevo" element={<CargarGasoil />} />
        <Route path="/compras" element={<Compras />} />
        <Route path="/compras/nueva" element={<CargarCompra />} />
        <Route path="/silobolsas" element={<Silobolsas />} />
        <Route path="/silobolsas/nueva" element={<CargarSilobolsa />} />
        <Route path="/silobolsas/:id" element={<DetalleSilobolsa />} />
        <Route path="/cuanto-me-deja" element={<Calculadoras />} />
        <Route path="/cuanto-me-deja/:id" element={<CalculadoraLote />} />
        <Route path="/ordenes" element={<Ordenes />} />
        <Route path="/ordenes/nueva" element={<CargarOrden />} />
        <Route path="/ordenes/:id" element={<DetalleOrden />} />
        <Route path="/labores" element={<LaboresEnHistorial />} />
        <Route path="/labores/nueva" element={<CargarLabor />} />
        <Route path="/labores/:id" element={<DetalleLabor />} />
        <Route path="/lluvias" element={<Lluvias />} />
        <Route path="/campos" element={<Campos />} />
        <Route path="/puntos-lluvia" element={<PuntosLluvia />} />
        <Route path="/valores" element={<Valores />} />
        <Route path="/productos" element={<Productos />} />
        <Route path="*" element={<Navigate to="/inicio" replace />} />
      </Route>
    </Routes>
  );
}

function Cabecera() {
  return (
    <div className="cabecera">
      <div className="cabecera__adentro"><img src={logo} alt="Mi Campo" width={840} height={299} /></div>
    </div>
  );
}

/** Solo mientras se abre el panel. Cada sección conserva su propio Cargando. */
function EsperaInicial({ texto }: { texto?: string }) {
  return (
    <main className="espera-inicial">
      <Cabecera />
      <Cargando texto={texto} />
    </main>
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
  return <EsperaInicial texto={demora ? "Conectando con el sistema… Si estuvo un rato sin uso, puede tardar hasta un minuto." : undefined} />;
}

function Marco() {
  // La ruta acepta barra final y mayúsculas: la sección marcada también.
  const pathname = useLocation().pathname.replace(/\/+$/, "").toLowerCase();
  const [cargando, setCargando] = useState(false);
  const enCarga = RUTAS_DE_CARGA.includes(pathname);
  // "Cargar" solo donde tiene sentido: no mientras se carga algo, ni en Más y lo que cuelga de ahí, ni en un detalle.
  const conCargar = !enCarga && !SIN_CARGAR.some((r) => pathname === r || pathname.startsWith(`${r}/`)) && pathname.split("/").length <= 2;
  const chico = CARGAR_CHICO.includes(pathname);
  const compacto = useBajando() || chico;
  // Al cambiar de pantalla (por ejemplo, con el botón Atrás del celular) el menú de cargar no queda abierto.
  useEffect(() => setCargando(false), [pathname]);

  return (
    <ProveedorCargaEnCurso>
    <div className="app">
      <Cabecera />
      <main className="contenido">
        <DatosGuardados />
        {/* La clave hace que cada pantalla nueva entre con su animación (estilos.css, .pantalla-entra). */}
        <div key={pathname} className="pantalla-entra"><PantallaConError><Outlet /></PantallaConError></div>
      </main>
      {conCargar && (
        <button type="button" className={`cargar${compacto ? " cargar--compacto" : ""}${chico ? " cargar--chico" : ""}`} aria-label="Cargar datos" onClick={() => setCargando(true)}>
          <Icono nombre="mas" />
          <span className="cargar__texto" aria-hidden="true">Cargar</span>
        </button>
      )}
      <nav className="barra" aria-label="Secciones">
        {SECCIONES.map((s) => {
          const activa = !enCarga && [s.ruta, ...s.tambien].some((r) => pathname === r || pathname.startsWith(`${r}/`));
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
