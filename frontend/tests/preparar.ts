import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, vi } from "vitest";
import { handlers, reiniciarSimulada } from "../src/api/simulada/handlers";
import { estadoInicial } from "../src/api/simulada/estado";

/** Fecha fija de los tests: jueves 3/12/2026, 15 h en Argentina. */
export const AHORA = new Date("2026-12-03T15:00:00-03:00");
export const HOY = "2026-12-03";

export const servidor = setupServer(...handlers);

beforeAll(() => servidor.listen());
beforeEach(() => {
  // Lo guardado en el celular (api/guardado.ts) no pasa de un test a otro.
  localStorage.clear();
  // Solo se finge la fecha: los temporizadores siguen reales para no trabar las promesas.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(AHORA);
  reiniciarSimulada(estadoInicial(HOY));
});
afterEach(() => {
  cleanup();
  servidor.resetHandlers();
  servidor.events.removeAllListeners();
  vi.useRealTimers();
});
afterAll(() => servidor.close());
