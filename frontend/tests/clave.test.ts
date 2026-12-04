// La clave contra duplicados tiene que poder armarse también por http en la red local (celular en desarrollo), donde
// el navegador no ofrece crypto.randomUUID (RNF-01).
import { afterEach, describe, expect, it, vi } from "vitest";
import { nuevaClave } from "../src/api/cliente";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

describe("nuevaClave", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("es un UUID v4 y no se repite", () => {
    expect(nuevaClave()).toMatch(UUID);
    expect(nuevaClave()).not.toBe(nuevaClave());
  });

  it("sin crypto.randomUUID (http en la red local) arma un UUID v4 igual", () => {
    vi.stubGlobal("crypto", { getRandomValues: crypto.getRandomValues.bind(crypto) });
    const claves = new Set(Array.from({ length: 50 }, nuevaClave));
    expect(claves.size).toBe(50);
    for (const c of claves) expect(c).toMatch(UUID);
  });
});
