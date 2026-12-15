// Hooks del gasto (RN-15, RN-18, RF-39, RB-18): piden lo que corresponde, no piden sin permiso ni sin datos, y dejan ver el 422.
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { useGastoCampana, useGastoEstablecimiento, useGastoLote, useGastoPeriodo } from "../src/api/gastos";
import { crearClienteConsultas } from "../src/api/consultas";
import { ErrorApi } from "../src/api/cliente";
import { autenticacionSimulada } from "../src/auth/autenticacion";
import { CUENTAS_PRUEBA } from "../src/api/simulada/estado";
import { ProveedorSesion } from "../src/sesion";
import { servidor } from "./preparar";

function envoltorio(token: string) {
  const auth = autenticacionSimulada(CUENTAS_PRUEBA, token);
  const consultas = crearClienteConsultas();
  return ({ children }: { children: ReactNode }) => (
    <ProveedorSesion auth={auth} consultas={consultas}><MemoryRouter>{children}</MemoryRouter></ProveedorSesion>
  );
}

function pedidos() {
  const vistos: string[] = [];
  servidor.events.on("request:start", ({ request }) => { const u = new URL(request.url); vistos.push(u.pathname + u.search); });
  return vistos;
}

describe("hooks del gasto", () => {
  it("el gasto del lote trae el ciclo con sus pendientes", async () => {
    const { result } = renderHook(() => useGastoLote("lo-1", true), { wrapper: envoltorio("sim-dueno") });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.ciclos[0]).toMatchObject({ total_usd: "2700.00" });
    expect(result.current.data?.ciclos[0].pendientes).toHaveLength(1);
  });

  it("la campaña trae los ciclos del grano", async () => {
    const { result } = renderHook(() => useGastoCampana("cu-1", 2026, true), { wrapper: envoltorio("sim-dueno") });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toMatchObject({ nombre: "Soja 2026/27", total_usd: "2700.00" });
  });

  it("el establecimiento sin campaña pide la actual", async () => {
    const vistos = pedidos();
    const { result } = renderHook(() => useGastoEstablecimiento(null, true), { wrapper: envoltorio("sim-dueno") });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(vistos).toContain("/api/establecimiento/gasto");
    expect(result.current.data?.nombre).toBe("2026/27");
  });

  it("el período manda desde, hasta y lote, y deja afuera lo vacío", async () => {
    const vistos = pedidos();
    const { result } = renderHook(() => useGastoPeriodo({ desde: "2026-11-01", hasta: "", loteId: "lo-1" }, true), { wrapper: envoltorio("sim-dueno") });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(vistos).toContain("/api/gasto?desde=2026-11-01&lote_id=lo-1");
  });

  it("un período inválido deja el error 422 con su mensaje y el campo, sin reintentar", async () => {
    const { result } = renderHook(() => useGastoPeriodo({ desde: "2026-12-02", hasta: "2026-12-01" }, true), { wrapper: envoltorio("sim-dueno") });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error).toBeInstanceOf(ErrorApi);
    expect((result.current.error as ErrorApi).message).toBe("La fecha desde no puede ser posterior a la fecha hasta.");
    expect((result.current.error as ErrorApi).campo).toBe("desde");
  });

  it("sin permiso de costos (encargado sin costos) no se pide nada (RB-18)", async () => {
    const vistos = pedidos();
    const { result } = renderHook(() => ({
      a: useGastoLote("lo-1", false), b: useGastoCampana("cu-1", 2026, false), c: useGastoEstablecimiento(null, false), d: useGastoPeriodo({ desde: "2026-11-01" }, false),
    }), { wrapper: envoltorio("sim-encargado") });
    await new Promise((r) => setTimeout(r, 50));
    expect(vistos.filter((p) => p.includes("gasto"))).toEqual([]);
    expect(result.current.a.fetchStatus).toBe("idle");
  });

  it("si igual se pide, el backend responde 403 sin_permiso", async () => {
    const { result } = renderHook(() => useGastoEstablecimiento(null, true), { wrapper: envoltorio("sim-encargado") });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect((result.current.error as ErrorApi).message).toBe("No tenés permiso para ver costos. Pedile al dueño que te los habilite.");
  });

  it("la campaña no se pide sin cultivo ni año, ni el período sin fecha desde", async () => {
    const vistos = pedidos();
    renderHook(() => ({ a: useGastoCampana(null, 2026, true), b: useGastoCampana("cu-1", null, true), c: useGastoPeriodo({ desde: "" }, true) }), { wrapper: envoltorio("sim-dueno") });
    await new Promise((r) => setTimeout(r, 50));
    expect(vistos.filter((p) => p.includes("gasto"))).toEqual([]);
  });
});
