// API simulada: valores de referencia (docs/api-panel.md, "Valores de referencia"). Un cambio rige desde hoy.
import { http, HttpResponse } from "msw";
import type { ValoresReferencia } from "../tipos";
import { esObjeto, invalido, leerCuerpo, quienDe, sinPermiso } from "./comun";
import { aBig, aTexto, mulDiv, pot10 } from "./decimal";
import { TC_SIM, TIPOS_LABOR, normalizarEscala, type EstadoSim, type ValorSim } from "./estado";

export function valoresDe(estado: EstadoSim): ValoresReferencia {
  const de = (clave: string) => ({ valor: estado.valores[clave]?.valor ?? null, vigente_desde: estado.valores[clave]?.vigente_desde ?? null });
  return {
    servicios: TIPOS_LABOR.filter((t) => t.costeo === "por_ha").map((t) => ({
      tipo_labor: { codigo: t.codigo, nombre: t.nombre }, ...de(`servicio:${t.codigo}`),
    })),
    pago_dia_temporal: pagoDia(estado.valores.pago_dia_temporal),
  };
}

function pagoDia(v: ValorSim | undefined): ValoresReferencia["pago_dia_temporal"] {
  if (!v) return { valor: null, moneda: null, valor_usd: null, tipo_cambio: null, vigente_desde: null };
  const o = v.original ?? { valor: v.valor, moneda: "USD" as const, tipo_cambio: null };
  return { valor: o.valor, moneda: o.moneda, valor_usd: v.valor, tipo_cambio: o.tipo_cambio, vigente_desde: v.vigente_desde };
}

export function handlersValores(obtener: () => EstadoSim) {
  return [
    http.get("*/api/valores-referencia", ({ request }) => {
      const estado = obtener();
      const u = quienDe(estado, request);
      if (u instanceof Response) return u;
      // Los ve también el encargado, aunque no tenga costos habilitados (HU-08).
      return HttpResponse.json(valoresDe(estado));
    }),

    http.post("*/api/valores-referencia", async ({ request }) => {
      const estado = obtener();
      const u = quienDe(estado, request);
      if (u instanceof Response) return u;
      if (u.rol !== "dueno") return sinPermiso("Solo el dueño puede cambiar los valores de referencia.");
      const cuerpo = await leerCuerpo(request);
      if (!esObjeto(cuerpo) || !Array.isArray(cuerpo.valores)) return invalido("El pedido no es válido.");
      if (cuerpo.valores.length === 0) return invalido("No hay ningún valor para guardar.", "valores");
      const nuevos: Record<string, Pick<ValorSim, "valor" | "original">> = {};
      for (const [i, v] of cuerpo.valores.entries()) {
        const campo = `valores.${i}.valor`;
        if (!esObjeto(v)) return invalido("El pedido no es válido.");
        let clave: string;
        if (v.concepto === "servicio_labor" || v.concepto === "pulverizacion") {
          const tipo = TIPOS_LABOR.find((t) => t.codigo === v.tipo_labor);
          if (!tipo) return invalido("Ese tipo de labor no existe.", `valores.${i}.tipo_labor`);
          if (tipo.costeo !== "por_ha") return invalido("Ese tipo de labor no tiene precio por ha.", `valores.${i}.tipo_labor`);
          clave = `servicio:${tipo.codigo}`;
        } else if (v.concepto === "pago_dia_temporal") {
          clave = v.concepto;
        } else {
          return invalido("Ese valor de referencia no existe.", `valores.${i}.concepto`);
        }
        // La moneda va solo en el pago por día: ARS por defecto, o USD (docs/api-panel.md).
        // Sin moneda (ausente, null o vacía) es pesos, igual que en los temporales de una labor.
        const sinMoneda = v.moneda === undefined || v.moneda === null || v.moneda === "";
        if (clave !== "pago_dia_temporal" && !sinMoneda && v.moneda !== "USD") return invalido("Este valor va en US$.", `valores.${i}.moneda`);
        const moneda = sinMoneda ? "ARS" : v.moneda;
        if (clave === "pago_dia_temporal" && moneda !== "ARS" && moneda !== "USD") return invalido("Elegí la moneda del valor.", `valores.${i}.moneda`);
        // Solo en pesos (decisión del 4/12/2026).
        if (clave === "pago_dia_temporal" && moneda === "USD") return invalido("El pago de los temporales va en pesos.", `valores.${i}.moneda`);
        if (v.valor === undefined || v.valor === null || (typeof v.valor === "string" && !v.valor.trim())) return invalido("Falta el valor.", campo);
        if (typeof v.valor !== "string") return invalido('El valor tiene que ir como texto, por ejemplo "12.5".', campo);
        const valor = normalizarEscala(v.valor, 4);
        if (valor === null) return invalido("El valor tiene que ser un número.", campo);
        if (valor.startsWith("-")) return invalido("El valor no puede ser negativo.", campo);
        if (clave === "pago_dia_temporal" && moneda === "ARS") {
          // En pesos se pasa a US$ con el tipo de cambio actual y queda fijo (decisión del 4/12/2026).
          const usd = aTexto(mulDiv(aBig(valor, 4)!, pot10(4), aBig(TC_SIM, 4)!), 4);
          nuevos[clave] = { valor: usd, original: { valor, moneda: "ARS", tipo_cambio: TC_SIM } };
        } else if (clave === "pago_dia_temporal") {
          nuevos[clave] = { valor, original: { valor, moneda: "USD", tipo_cambio: null } };
        } else {
          nuevos[clave] = { valor };
        }
      }
      // Todo o nada: recién ahora, con todos validados, se guarda.
      for (const [clave, nuevo] of Object.entries(nuevos)) {
        const antes = estado.valores[clave];
        const anteriores = antes ? [...(antes.anteriores ?? []), { valor: antes.valor, vigente_desde: antes.vigente_desde }] : undefined;
        estado.valores[clave] = { ...nuevo, vigente_desde: estado.hoy, ...(anteriores ? { anteriores } : {}) };
      }
      return HttpResponse.json(valoresDe(estado));
    }),
  ];
}
