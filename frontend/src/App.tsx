import { useEffect, useState, type ReactNode } from "react";
import { Link, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useOrigen } from "./ui/volver";
import { GuardiaSalida } from "./ui/GuardiaSalida";
import { PantallaConError } from "./ui/PantallaConError";
import { falloSinDatos } from "./api/consultas";
import { DatosGuardados } from "./ui/DatosGuardados";
import { Entrar } from "./pantallas/Entrar";
import { CrearCuenta } from "./pantallas/CrearCuenta";
import { Analisis } from "./pantallas/Analisis";
import { Buscador } from "./pantallas/Buscador";
import { Campos } from "./pantallas/Campos";
import { CargarGasoil } from "./pantallas/CargarGasoil";
import { Compras } from "./pantallas/Compras";
import { CargarCompra } from "./pantallas/CargarCompra";
import { Aplicacion } from "./pantallas/Aplicacion";
import { Gasoil } from "./pantallas/Gasoil";
import { Historial } from "./pantallas/Historial";
import { Inicio } from "./pantallas/Inicio";
import { CargarLabor } from "./pantallas/labores/CargarLabor";
import { DetalleLabor } from "./pantallas/labores/DetalleLabor";
import { EditarLabor } from "./pantallas/labores/EditarLabor";
import { Lluvias } from "./pantallas/Lluvias";
import { DetalleZona } from "./pantallas/lluvias/DetalleZona";
import { Mas } from "./pantallas/Mas";
import { PuntosLluvia } from "./pantallas/PuntosLluvia";
import { Stock } from "./pantallas/Stock";
import { Granos } from "./pantallas/Granos";
import { SacarGrano } from "./pantallas/SacarGrano";
import { Gastos } from "./pantallas/Gastos";
import { GastoCampana } from "./pantallas/GastoCampana";
import { GastoPeriodo } from "./pantallas/GastoPeriodo";
import { DetalleOrden } from "./pantallas/ordenes/DetalleOrden";
import { Ordenes } from "./pantallas/ordenes/Ordenes";
import { CargarCosecha } from "./pantallas/CargarCosecha";
import { CargarSilobolsa } from "./pantallas/CargarSilobolsa";
import { CargarUso } from "./pantallas/CargarUso";
import { DetalleSilobolsa } from "./pantallas/DetalleSilobolsa";
import { Silobolsas } from "./pantallas/Silobolsas";
import { Lotes } from "./pantallas/Lotes";
import { CalculadoraLote } from "./pantallas/margen/CalculadoraLote";
import { Calculadoras } from "./pantallas/margen/Calculadoras";
import { Cuentas } from "./pantallas/margen/Cuentas";
import { CuentaCerrada } from "./pantallas/margen/CuentaCerrada";
import { DetalleLote } from "./pantallas/DetalleLote";
import { Valores } from "./pantallas/Valores";
import { esSinAcceso, puedeVerTodo, useSesion, useYo } from "./sesion";
import { Aviso, Dialogo } from "./ui/comunes";
import { CARGAS, type Carga } from "./ui/cargas";
import { Chimango } from "./ui/Chimango";
import { NOMBRE_CARGA, ProveedorCargaEnCurso, useCargaSinGuardar, type TipoCarga } from "./ui/cargaEnCurso";
import { Icono, type NombreIcono } from "./ui/iconos";
import { useCompu } from "./ui/pantalla";
import logo from "./ui/logo-mi-campo.webp";

interface Seccion { ruta: string; texto: string; icono: NombreIcono; tambien: string[] }

/** Lo que se abre desde Más. */
const DE_MAS = ["/productos", "/valores", "/campos", "/puntos-lluvia", "/compras", "/gasoil", "/silobolsas", "/granos", "/ordenes"];
const INICIO: Seccion = { ruta: "/inicio", texto: "Inicio", icono: "inicio", tambien: [] };
const LOTES: Seccion = { ruta: "/lotes", texto: "Lotes", icono: "lotes", tambien: ["/aplicacion"] };
const HISTORIAL: Seccion = { ruta: "/historial", texto: "Historial", icono: "historial", tambien: ["/labores"] };
/** Cuentas de rendimiento, la calculadora y lo que deja cada lote: solo para quien ve todo (RB-18). */
const CALCULADORA: Seccion = { ruta: "/cuanto-me-deja", texto: "Cuentas de rendimiento", icono: "calculadora", tambien: [] };
/**
 * Secciones (RF-43, rediseño del 24/12/2026). En el celular, cuatro abajo con "Cargar" en el medio; en la compu hay lugar
 * para más y van arriba, en una fila. `tambien`: rutas que dependen de esa sección y la dejan marcada.
 */
const SECCIONES_CELULAR: Seccion[] = [
  INICIO, LOTES, HISTORIAL,
  { ruta: "/mas", texto: "Más", icono: "puntos", tambien: [...DE_MAS, "/lluvias", "/analisis", "/gastos", "/cuanto-me-deja"] },
];
const SECCIONES_COMPU: Seccion[] = [
  INICIO, LOTES, HISTORIAL,
  { ruta: "/lluvias", texto: "Lluvias", icono: "lluvia", tambien: [] },
  CALCULADORA,
  { ruta: "/mas", texto: "Más", icono: "puntos", tambien: [...DE_MAS, "/analisis", "/gastos"] },
];
/** "Cargar" va en el medio de la barra del celular, después de Lotes. */
const LUGAR_DE_CARGAR = 2;

/** Pantallas de carga: no marcan ninguna sección, porque cargar no es consultar. */
const RUTAS_DE_CARGA = ["/labores/nueva", "/gasoil/nuevo", "/compras/nueva", "/silobolsas/nueva", "/cosecha/nueva", "/granos/sacar", "/usos/nuevo", "/ordenes/nueva"];

export function App() {
  const { haySesion } = useSesion();
  if (haySesion === null) return <EsperaInicial />;
  if (!haySesion) {
    return (
      <Routes>
        <Route path="/crear-cuenta" element={<CrearCuenta />} />
        {/* Todo lo demás pide ingresar en la misma dirección: al entrar se sigue al destino. */}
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

/** «¿Para cuántas ha alcanza?» pasó a ser Calcular aplicación (26/12/2026): los enlaces guardados siguen andando. */
function AplicacionDeAntes() {
  const { search, state } = useLocation();
  return <Navigate to={`/aplicacion${search}`} state={state} replace />;
}

function ConSesion() {
  const yo = useYo();
  const { salir, verificando } = useSesion();

  if (yo.isPending) return <CargandoCuenta />;
  // Sin señal, con la cuenta guardada en el celular, se entra igual con lo guardado.
  if (falloSinDatos(yo)) {
    const sinAcceso = esSinAcceso(yo.error);
    return (
      <main className="centrado">
        <Aviso tipo="error">{sinAcceso ? yo.error.message : `No se pudo cargar tu cuenta. ${yo.error.message}`}</Aviso>
        {!sinAcceso && <button className="boton boton--principal" onClick={() => yo.refetch()}>Reintentar</button>}
        <button className="boton" style={{ marginTop: "0.75rem" }} onClick={() => void salir()}>Salir</button>
      </main>
    );
  }

  // Mientras se verifica el acceso, las pantallas quedan tapadas pero armadas: desarmarlas volvería a pedir lo que
  // dio sin_acceso, y cortaría de nuevo sin fin.
  const rutas = (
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
        <Route path="/cosecha/nueva" element={<CargarCosecha />} />
        <Route path="/granos" element={<Granos />} />
        <Route path="/granos/sacar" element={<SacarGrano />} />
        <Route path="/silobolsas" element={<Silobolsas />} />
        <Route path="/silobolsas/nueva" element={<CargarSilobolsa />} />
        <Route path="/silobolsas/:id" element={<DetalleSilobolsa />} />
        <Route path="/cuanto-me-deja" element={<Cuentas />} />
        <Route path="/cuanto-me-deja/sembrados" element={<Calculadoras />} />
        <Route path="/usos/nuevo" element={<CargarUso />} />
        <Route path="/cuanto-me-deja/:id" element={<CalculadoraLote />} />
        <Route path="/cuanto-me-deja/cerrado/:ciclo" element={<CuentaCerrada />} />
        <Route path="/ordenes" element={<Ordenes />} />
        <Route path="/ordenes/nueva" element={<Aplicacion orden />} />
        <Route path="/ordenes/:id" element={<DetalleOrden />} />
        <Route path="/labores" element={<LaboresEnHistorial />} />
        <Route path="/labores/nueva" element={<CargarLabor />} />
        <Route path="/labores/:id" element={<DetalleLabor />} />
        <Route path="/labores/:id/editar" element={<EditarLabor />} />
        <Route path="/lluvias" element={<Lluvias />} />
        <Route path="/lluvias/zona/:id" element={<DetalleZona />} />
        <Route path="/aplicacion" element={<Aplicacion />} />
        <Route path="/cobertura" element={<AplicacionDeAntes />} />
        <Route path="/analisis" element={<Analisis />} />
        <Route path="/campos" element={<Campos />} />
        <Route path="/puntos-lluvia" element={<PuntosLluvia />} />
        <Route path="/valores" element={<Valores />} />
        <Route path="/productos" element={<Stock />} />
        <Route path="*" element={<Navigate to="/inicio" replace />} />
      </Route>
    </Routes>
  );
  return (
    <>
      {verificando && <CargandoCuenta />}
      <div style={{ display: verificando ? "none" : "contents" }}>{rutas}</div>
    </>
  );
}

/** La franja con el logo y la lupa del buscador; en la compu lleva además las secciones (`children`). */
function Cabecera({ children, alBuscar }: { children?: ReactNode; alBuscar?: () => void }) {
  const compu = useCompu();
  return (
    <div className="cabecera">
      <div className="cabecera__adentro">
        <img src={logo} alt="Mi Campo" width={840} height={299} />
        {alBuscar && (
          <button type="button" className="lupa" aria-label="Buscar" aria-haspopup="dialog" aria-keyshortcuts="Control+K" onClick={alBuscar}>
            <Icono nombre="buscar" tamano={compu ? 20 : 26} />
            {compu && <span aria-hidden="true">Buscar</span>}
          </button>
        )}
        {children}
      </div>
    </div>
  );
}

/** Solo mientras se abre el panel. Adentro de cada pantalla se espera con renglones grises (Cargando). */
function EsperaInicial({ texto }: { texto?: string }) {
  return (
    <main className="espera-inicial">
      <Cabecera />
      <div className="espera-inicial__centro" role="status"><Chimango /><span>{texto ?? "Cargando…"}</span></div>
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
  const { pathname: ruta, search } = useLocation();
  const pathname = ruta.replace(/\/+$/, "").toLowerCase();
  const compu = useCompu();
  const yo = useYo();
  const verMargen = !!yo.data && puedeVerTodo(yo.data);
  const [cargando, setCargando] = useState(false);
  const [buscando, setBuscando] = useState(false);
  const enCarga = RUTAS_DE_CARGA.includes(pathname);
  // Al cambiar de pantalla (por ejemplo, con el botón Atrás del celular) el menú de cargar no queda abierto.
  useEffect(() => { setCargando(false); setBuscando(false); }, [pathname]);
  // Ctrl+K (o Cmd+K) abre el buscador, salvo que haya otro diálogo a la vista.
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== "k" || !(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return;
      e.preventDefault();
      if (!document.querySelector("[role=dialog]")) setBuscando(true);
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, []);
  // El producto que se eligió en el buscador va en la dirección: si ya se estaba en Stock, la pantalla arranca de nuevo con ese.
  const producto = new URLSearchParams(search).get("producto") ?? "";

  const enlace = (s: Seccion) => {
    const activa = !enCarga && [s.ruta, ...s.tambien].some((r) => pathname === r || pathname.startsWith(`${r}/`));
    return (
      <Link key={s.ruta} to={s.ruta} aria-current={activa ? "page" : undefined}>
        <Icono nombre={s.icono} tamano={compu ? 20 : 24} />
        <span>{s.texto}</span>
      </Link>
    );
  };
  // Siempre a mano, también en medio de otra carga: antes de descartarla, pregunta.
  const cargar = (
    <button key="cargar" type="button" className="cargar" aria-label="Cargar datos" onClick={() => setCargando(true)}>
      <Icono nombre="mas" tamano={compu ? 20 : 24} />
      <span aria-hidden="true">Cargar</span>
    </button>
  );

  return (
    <ProveedorCargaEnCurso>
    <div className="app">
      <Cabecera alBuscar={() => setBuscando(true)}>
        {compu && <nav className="barra" aria-label="Secciones">{SECCIONES_COMPU.filter((s) => s !== CALCULADORA || verMargen).map(enlace)}{cargar}</nav>}
      </Cabecera>
      <main className="contenido">
        <DatosGuardados />
        {/* La clave hace que cada pantalla nueva entre con su animación (estilos.css, .pantalla-entra). */}
        <div key={`${pathname} ${producto}`} className="pantalla-entra"><PantallaConError><Outlet /></PantallaConError></div>
      </main>
      {!compu && (
        <nav className="barra" aria-label="Secciones">
          {SECCIONES_CELULAR.slice(0, LUGAR_DE_CARGAR).map(enlace)}
          {cargar}
          {SECCIONES_CELULAR.slice(LUGAR_DE_CARGAR).map(enlace)}
        </nav>
      )}
      {cargando && <CargarDatos alCerrar={() => setCargando(false)} />}
      {buscando && <Buscador alCerrar={() => setBuscando(false)} />}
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
  const [aDescartar, setADescartar] = useState<{ carga: Carga; perdida: TipoCarga } | null>(null);
  // Desde un lote, la orden y la cosecha ya van con ese lote elegido.
  const { pathname } = useLocation();
  const lote = pathname.match(/^\/lotes\/([^/]+)/)?.[1];
  const ir = (c: Carga) => {
    alCerrar();
    // En Calcular aplicación la orden se crea ahí mismo: irse a otra perdería la cuenta.
    if (c.tipo === "orden" && pathname === "/aplicacion") return;
    navegar((c.tipo === "orden" || c.tipo === "cosecha") && lote ? `${c.a}?lote=${lote}` : c.a, { state: origen(c.a) });
  };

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
            <button type="button" className="menu__opcion" onClick={() => {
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
