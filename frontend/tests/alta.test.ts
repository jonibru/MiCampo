import { describe, expect, it } from "vitest";
import { normalizarTelefono, validarCampo } from "../src/auth/alta";

describe("Formatos del alta (RF-23)", () => {
  it.each([
    ["03735 15 401122", "+5493735401122"], ["+54 9 3735 40-1122", "+5493735401122"],
    ["011 15 1512-3456", "+5491115123456"], ["351 15 512 3456", "+5493515123456"],
    ["+595 981 123456", "+595981123456"], ["001 (555) 000-1111", "+15550001111"],
  ])("acepta el celular %s", (escrito, normalizado) => {
    expect(normalizarTelefono(escrito)).toBe(normalizado);
    expect(validarCampo("telefono", escrito)).toBeUndefined();
  });

  it.each([
    ["nombre", "\u200b"], ["nombre", "M".repeat(81)], ["establecimiento", "C".repeat(81)],
    ["email", "a.@b.com"], ["email", "a@-b.com"], ["email", "a".repeat(250) + "@b.com"],
    ["clave", " \u200b".repeat(5)], ["clave", "á".repeat(37)], ["clave", "🌱".repeat(4)],
    ["telefono", "+1 555"], ["telefono", "11+12345678"], ["codigo", "CAMP!7878!WXYZ"],
  ] as const)("rechaza %s inválido", (campo, valor) => {
    expect(validarCampo(campo, valor)).toBeTruthy();
  });

  it("respeta tildes, apóstrofes, establecimientos numéricos y los límites inclusivos", () => {
    expect(validarCampo("nombre", "María O'Connor")).toBeUndefined();
    expect(validarCampo("establecimiento", "25")).toBeUndefined();
    expect(validarCampo("establecimiento", "Ñ".repeat(80))).toBeUndefined();
    expect(validarCampo("clave", "á".repeat(36))).toBeUndefined();
  });
});
