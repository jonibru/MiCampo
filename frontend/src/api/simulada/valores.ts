// API simulada: valores de referencia (docs/api-panel.md, "Valores de referencia"). Un cambio rige desde hoy.
import { http, HttpResponse } from "msw";
import type { EquipoOrden, ValoresReferencia } from "../tipos";
import { esObjeto, invalido, leerCuerpo, quienDe, sinPermiso } from "./comun";
import { TIPOS_LABOR, normalizarEscala, type EstadoSim, type ValorSim } from "./estado";
import { NOMBRE_EQUIPO, positivo } from "./ordenes";

export function valoresDe(estado: EstadoSim): ValoresReferencia {
  const de = (clave: string) => ({ valor: estado.valores[clave]?.valor ?? null, vigente_desde: estado.valores[clave]?.vigente_desde ?? null });
  return {
    servicios: TIPOS_LABOR.filter((t) => t.costeo === "por_ha").map((t) => ({
      tipo_labor: { codigo: t.codigo, nombre: t.nombre }, ...de(`servicio:${t.codigo}`),
    })),
    equipos: (Object.keys(NOMBRE_EQUIPO) as EquipoOrden[]).map((equipo) => ({
      equipo, nombre: NOMBRE_EQUIPO[equipo], tanque: estado.equipos[equipo]?.tanque ?? null, caldo: estado.equipos[equipo]?.caldo ?? null,
    })),
  };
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
      if (!esObjeto(cuerpo) || (cuerpo.valores !== undefined && !Array.isArray(cuerpo.valores))) return invalido("El pedido no es válido.");
      if (cuerpo.equipos !== undefined && !Array.isArray(cuerpo.equipos)) return invalido("Los equipos tienen que ir en una lista.", "equipos");
      const valores = cuerpo.valores ?? [], pedidos = cuerpo.equipos ?? [];
      if (valores.length + pedidos.length === 0) return invalido("No hay ningún valor para guardar.", "valores");
      const nuevos: Record<string, Pick<ValorSim, "valor">> = {};
      for (const [i, v] of valores.entries()) {
        const campo = `valores.${i}.valor`;
        if (!esObjeto(v)) return invalido("El pedido no es válido.");
        let clave: string;
        if (v.concepto === "servicio_labor" || v.concepto === "pulverizacion") {
          const tipo = TIPOS_LABOR.find((t) => t.codigo === v.tipo_labor);
          if (!tipo) return invalido("Ese tipo de labor no existe.", `valores.${i}.tipo_labor`);
          if (tipo.costeo !== "por_ha") return invalido("Ese tipo de labor no tiene precio por ha.", `valores.${i}.tipo_labor`);
          clave = `servicio:${tipo.codigo}`;
        } else if (v.concepto === "pago_dia_temporal") {
          return invalido("El pago por día de los temporales ya no se carga: la carpida manual va con su precio por ha.", `valores.${i}.concepto`);
        } else {
          return invalido("Ese valor de referencia no existe.", `valores.${i}.concepto`);
        }
        // Todo valor de referencia va en US$ (sin moneda también se acepta).
        if (!(v.moneda === undefined || v.moneda === null || v.moneda === "") && v.moneda !== "USD") return invalido("Este valor va en US$.", `valores.${i}.moneda`);
        if (v.valor === undefined || v.valor === null || (typeof v.valor === "string" && !v.valor.trim())) return invalido("Falta el valor.", campo);
        if (typeof v.valor !== "string") return invalido('El valor tiene que ir como texto, por ejemplo "12.5".', campo);
        const valor = normalizarEscala(v.valor, 4);
        if (valor === null) return invalido("El valor tiene que ser un número.", campo);
        if (valor.startsWith("-")) return invalido("El valor no puede ser negativo.", campo);
        nuevos[clave] = { valor };
      }
      const equipos: EstadoSim["equipos"] = {};
      for (const [i, x] of pedidos.entries()) {
        if (!esObjeto(x) || (x.equipo !== "mosquito" && x.equipo !== "dron")) return invalido("Ese equipo no existe.", `equipos.${i}.equipo`);
        const tanque = positivo(x.tanque, `equipos.${i}.tanque`, "el tanque", 2);
        if (tanque instanceof Response) return tanque;
        const caldo = positivo(x.caldo, `equipos.${i}.caldo`, "el caldo", 2);
        if (caldo instanceof Response) return caldo;
        equipos[x.equipo] = { tanque, caldo };
      }
      // Todo o nada: recién ahora, con todos validados, se guarda.
      for (const [clave, nuevo] of Object.entries(nuevos)) {
        const antes = estado.valores[clave];
        const anteriores = antes ? [...(antes.anteriores ?? []), { valor: antes.valor, vigente_desde: antes.vigente_desde }] : undefined;
        estado.valores[clave] = { ...nuevo, vigente_desde: estado.hoy, ...(anteriores ? { anteriores } : {}) };
      }
      Object.assign(estado.equipos, equipos);
      return HttpResponse.json(valoresDe(estado));
    }),
  ];
}
