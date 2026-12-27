import { createContext, Fragment, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { QueryClientProvider, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import type { Autenticacion } from "./auth/autenticacion";
import { crearCliente, ErrorApi, type Cliente } from "./api/cliente";
import { FRESCURA } from "./api/consultas";
import { borrarCopia, borrarGuardado, claveDeCorte, cortarAcceso, corteDeAcceso, devolverAcceso, guardar, restaurar } from "./api/guardado";
import type { Yo } from "./api/tipos";

interface ContextoSesion {
  auth: Autenticacion;
  api: Cliente;
  /** null mientras se averigua si hay sesión guardada. */
  haySesion: boolean | null;
  salir: () => Promise<void>;
  /** Algo respondió sin_acceso y /api/yo todavía no contestó: no se muestra nada. */
  verificando: boolean;
  /** GET /api/yo: la única respuesta que puede levantar un corte de acceso. */
  pedirYo: () => Promise<Yo>;
  /** Anota cómo está la sesión ahora; la función que devuelve dice si desde entonces no cambió (ver useMarcarSesion). */
  marcar: () => () => boolean;
}

const Contexto = createContext<ContextoSesion | null>(null);

export function useSesion(): ContextoSesion {
  const c = useContext(Contexto);
  if (!c) throw new Error("useSesion fuera de <ProveedorSesion>");
  return c;
}

export function useApi(): Cliente {
  return useSesion().api;
}

interface Props {
  auth: Autenticacion;
  consultas: QueryClient;
  baseUrl?: string;
  children: ReactNode;
}

export function ProveedorSesion({ auth, consultas, baseUrl, children }: Props) {
  // Quién tiene la sesión: undefined mientras se averigua, null sin sesión.
  const [usuario, setUsuario] = useState<string | null | undefined>(undefined);
  const anterior = useRef<string | null | undefined>(undefined);
  // Cuántas veces cambió quién está en esta pestaña: separa salir y volver a entrar con la misma cuenta.
  const cambios = useRef(0);
  const haySesion = usuario === undefined ? null : usuario !== null;
  // En una ref además del estado: lo leen respuestas que llegan entre un dibujo y otro.
  const porVerificar = useRef(false);
  const [verificando, setVerificando] = useState(false);
  const verificar = useCallback((si: boolean) => {
    porVerificar.current = si;
    setVerificando(si);
  }, []);
  const turnoYo = useRef(0);
  // Cambia con cada corte de acceso y cada cambio de cuenta: lo pedido antes ya no vale.
  const epoca = useRef(0);
  const marcar = useCallback(() => {
    const persona = anterior.current;
    const antes = epoca.current;
    const corte = persona ? corteDeAcceso(persona) : null;
    // La marca del celular avisa de un corte de otra pestaña aunque todavía no haya llegado su aviso.
    return () => epoca.current === antes && (!persona || corteDeAcceso(persona) === corte);
  }, []);

  /**
   * Tapa ya lo que se ve y le pregunta a /api/yo. Si confirma la baja o no puede contestar, se borra de la memoria; si
   * dice que tiene acceso, se destapa.
   */
  const cortar = useCallback(() => {
    epoca.current++;
    verificar(true);
    void consultas.invalidateQueries({ queryKey: ["yo"] });
  }, [consultas, verificar]);

  useEffect(() => {
    let vigente = true;
    const cambiar = (u: string | null) => {
      // Si cambia la persona (salió, o en otra pestaña entró otra cuenta), se borra todo lo guardado: nadie ve datos
      // de la sesión anterior (RB-18, RNF-16).
      if (anterior.current !== undefined && anterior.current !== u) {
        consultas.clear();
        epoca.current++;
        verificar(false);
      }
      // Lo guardado en el celular: el de esta persona vuelve a la caché antes de mostrar nada; sin sesión, se borra.
      if (anterior.current !== u) {
        cambios.current++;
        if (u) restaurar(consultas, u);
        else borrarGuardado();
      }
      anterior.current = u;
      setUsuario(u);
    };
    auth.usuario().then((u) => vigente && anterior.current === undefined && cambiar(u));
    const dejar = auth.escuchar((u) => vigente && cambiar(u));
    return () => {
      vigente = false;
      dejar();
    };
  }, [auth, consultas, verificar]);

  // Otra pestaña se enteró de una baja: acá también se saca todo y se pregunta, sin esperar a pedir algo.
  useEffect(() => {
    if (!usuario) return;
    // Solo cuando la marca aparece. Si cada reescritura avisara, dos pestañas dadas de baja se contestarían sin fin.
    const alMarcar = (e: StorageEvent) => {
      if (e.key !== claveDeCorte(usuario) || !e.newValue || e.oldValue) return;
      borrarCopia(usuario); // por si esta pestaña guardó lo de antes mientras el aviso venía en camino
      cortar();
    };
    window.addEventListener("storage", alMarcar);
    return () => window.removeEventListener("storage", alMarcar);
  }, [usuario, cortar]);

  // Lo que llega se guarda en el celular, un momento después (varias respuestas juntas se guardan una vez) y
  // enseguida si la app pasa a segundo plano, que es cuando el celular puede cerrarla.
  useEffect(() => {
    if (!usuario) return;
    let espera: ReturnType<typeof setTimeout> | undefined;
    const ahora = () => {
      clearTimeout(espera);
      espera = undefined;
      // Mientras se verifica el acceso, lo que hay en memoria puede ser de antes (de otro establecimiento).
      if (!porVerificar.current) guardar(consultas, usuario);
    };
    const programar = () => {
      if (espera === undefined) espera = setTimeout(ahora, 1000);
    };
    let cuenta = cuentaDe(consultas.getQueryData<Yo>(["yo"]));
    const dejar = consultas.getQueryCache().subscribe((evento) => {
      if (evento.type === "removed") return programar();
      if (evento.type !== "updated") return;
      const { query, action } = evento;
      const esYo = query.queryKey[0] === "yo";
      if (esYo) {
        // La baja la confirma /api/yo. Si la avisó otro pedido y /api/yo no puede contestar (sin señal), vale igual.
        const baja = action.type === "error" && esSinAcceso(action.error);
        if (baja) {
          epoca.current++;
          cortarAcceso(usuario);
        }
        const sinRespuesta = action.type === "error" || action.type === "failed" || query.state.fetchStatus === "paused";
        const enDuda = porVerificar.current || corteDeAcceso(usuario) !== null;
        if (baja || (sinRespuesta && enDuda)) return olvidar(consultas);
      }
      if (action.type !== "success") return;
      // Si /api/yo dice otro establecimiento u otro permiso que lo guardado (se cambió desde otro aparato), lo demás
      // era de antes: se descarta y se pide de nuevo (RB-18, RNF-16).
      if (esYo) {
        const nueva = cuentaDe(query.state.data as Yo | undefined);
        if (cuenta !== undefined && nueva !== cuenta) void consultas.resetQueries({ predicate: (q) => q.queryKey[0] !== "yo" });
        cuenta = nueva;
      }
      programar();
    });
    const alOcultar = () => document.visibilityState === "hidden" && espera !== undefined && ahora();
    document.addEventListener("visibilitychange", alOcultar);
    return () => {
      dejar();
      document.removeEventListener("visibilitychange", alOcultar);
      clearTimeout(espera);
    };
  }, [consultas, usuario]);

  const { api, salir } = useMemo(() => {
    const salir = async () => {
      borrarGuardado();
      consultas.clear();
      await auth.salir();
    };
    // El cliente es de quien tiene la sesión ahora, y cada pedido, del ingreso que hay al hacerlo.
    const api = crearCliente({
      baseUrl,
      obtenerToken: () => auth.token(),
      renovar: () => auth.renovar(),
      originar: () => {
        const cambiosAlOriginar = cambios.current;
        // Sin nada guardado (o si el navegador no deja guardar) el ingreso lo dice la primera credencial.
        let ingreso = auth.sesionAhora()?.ingreso;
        return (credencial) => {
          if (cambios.current !== cambiosAlOriginar) return false;
          ingreso ??= credencial?.ingreso;
          // Se mira también lo guardado: el aviso de lo que hizo otra pestaña puede no haber llegado.
          return [credencial, auth.sesionAhora()].every((s) => !s || (s.usuario === usuario && s.ingreso === ingreso));
        };
      },
      alPerderSesion: () => void salir(),
      // Lo guardado se borra ya y la pantalla se tapa. /api/yo dice después si fue una baja (queda el aviso) o no.
      alPerderAcceso: () => {
        if (!usuario) return;
        cortarAcceso(usuario);
        if (anterior.current === usuario) cortar();
      },
    });
    return { api, salir };
  }, [auth, consultas, baseUrl, usuario, cortar]);

  const valor = useMemo<ContextoSesion>(() => {
    const pedirYo = async (): Promise<Yo> => {
      const turno = ++turnoYo.current;
      const corte = usuario ? corteDeAcceso(usuario) : null;
      const yo = await api.pedir<Yo>("GET", "/api/yo");
      // Reemplazado por un pedido más nuevo o por otra cuenta: esta respuesta no se usa.
      if (!usuario || turno !== turnoYo.current || anterior.current !== usuario) return yo;
      // Hubo un corte mientras estaba en camino: contesta con lo de antes, así que se pregunta de nuevo.
      if (corteDeAcceso(usuario) !== corte) return pedirYo();
      devolverAcceso(usuario);
      verificar(false);
      return yo;
    };
    return { auth, api, haySesion, salir, verificando, pedirYo, marcar };
  }, [auth, api, salir, haySesion, usuario, verificando, verificar, marcar]);

  return (
    <QueryClientProvider client={consultas}>
      <Contexto.Provider value={valor}>
        {/* La clave por persona rearma toda la pantalla al cambiar de cuenta: no queda ni lo escrito en un formulario. */}
        <Fragment key={usuario ?? "sin-sesion"}>{children}</Fragment>
      </Contexto.Provider>
    </QueryClientProvider>
  );
}

export function esSinAcceso(error: unknown): boolean {
  return error instanceof ErrorApi && error.codigo === "sin_acceso";
}

/**
 * Saca de la memoria todo lo que se había visto. La consulta de /api/yo queda, sin sus datos, para que la pantalla
 * muestre su error en vez de entrar con lo de antes (RB-18, RNF-16).
 */
function olvidar(consultas: QueryClient): void {
  consultas.removeQueries({ predicate: (q) => q.queryKey[0] !== "yo" });
  const yo = consultas.getQueryCache().find({ queryKey: ["yo"] });
  if (yo?.state.data !== undefined) {
    yo.setState({ data: undefined, dataUpdatedAt: 0, status: yo.state.status === "error" ? "error" : "pending" });
  }
}

/** El establecimiento y lo que puede ver la persona: si cambia, lo guardado de antes no sirve. */
function cuentaDe(yo: Yo | undefined): string | undefined {
  return yo && `${yo.establecimiento.id}|${yo.visibilidad}|${!!yo.muestra_iva}`;
}

/**
 * Quién soy: usuario, establecimiento, rol y qué puedo ver (GET /api/yo). Con `cada`, se vuelve a pedir cada tantos ms
 * mientras la pantalla está a la vista (solo para esperar que el bot active el WhatsApp).
 */
export function useYo(cada?: number) {
  const { haySesion, pedirYo } = useSesion();
  return useQuery({
    queryKey: ["yo"],
    queryFn: pedirYo,
    enabled: haySesion === true,
    staleTime: FRESCURA.configuracion,
    refetchInterval: cada ?? false,
  });
}

/**
 * Para las cargas que escriben en la caché con la respuesta: `onMutate` anota cómo estaba la sesión y `onSuccess` la
 * usa solo si sigue igual. Una respuesta de otra cuenta, o de antes de un corte de acceso, no se usa (RB-18, RNF-16).
 */
export function useMarcarSesion(): () => { vigente: () => boolean } {
  const { marcar } = useSesion();
  return () => ({ vigente: marcar() });
}

/** Una respuesta que no se usa igual pudo cambiar el sistema: si hay una cuenta a la vista, se le pregunta cómo quedó. */
function repreguntarCuenta(consultas: QueryClient): void {
  if (consultas.getQueryData(["yo"]) !== undefined) void consultas.invalidateQueries({ queryKey: ["yo"] });
}

/**
 * Pasa a otro establecimiento propio (RF-28; POST /api/yo/establecimiento). Lo de antes se descarta: nada del
 * establecimiento anterior queda a la vista (RNF-16) y lo que está en pantalla se vuelve a pedir.
 */
export function useCambiarEstablecimiento() {
  const api = useApi();
  const consultas = useQueryClient();
  const marcarSesion = useMarcarSesion();
  return useMutation({
    mutationFn: (id: string) => api.pedir<Yo>("POST", "/api/yo/establecimiento", { establecimiento_id: id }),
    onMutate: marcarSesion,
    onSuccess: async (yo, _id, antes) => {
      if (!antes.vigente()) return repreguntarCuenta(consultas);
      consultas.setQueryData(["yo"], yo);
      await consultas.resetQueries({ predicate: (q) => q.queryKey[0] !== "yo" });
    },
  });
}

/**
 * Prende o apaga el IVA de insumos y gasoil para todo el establecimiento, en el panel y en el bot (solo el dueño). Al
 * cambiar /api/yo se vuelve a pedir todo lo demás (cuentaDe): ninguna pantalla queda con el IVA de antes.
 */
export function useMostrarIva() {
  const api = useApi();
  const consultas = useQueryClient();
  const marcarSesion = useMarcarSesion();
  return useMutation({
    mutationFn: (muestra: boolean) => api.pedir<{ muestra_iva: boolean }>("PUT", "/api/configuracion/iva", { muestra_iva: muestra }),
    onMutate: marcarSesion,
    onSuccess: ({ muestra_iva }, _muestra, antes) => {
      if (!antes.vigente()) return repreguntarCuenta(consultas);
      consultas.setQueryData<Yo>(["yo"], (yo) => yo && { ...yo, muestra_iva });
    },
  });
}

/** Qué importes puede ver la persona (RB-18, HU-08). Para usar en cualquier pantalla con plata. */
export function puedeVerCostos(yo: Yo): boolean {
  return yo.visibilidad === "costos" || yo.visibilidad === "todo";
}

export function puedeVerTodo(yo: Yo): boolean {
  return yo.visibilidad === "todo";
}
