// Crear la cuenta con código de invitación y pedir el código del WhatsApp (docs/api-panel.md, "Cuenta"). No hay bot:
// para ver el WhatsApp activado hay que quitarle `telefono_por_verificar` al usuario (lo hacen los tests).
import { http, HttpResponse } from "msw";
import { TERMINOS_VERSION } from "../../terminos";
import { CUENTAS_PRUEBA, nuevoId, type EstadoSim } from "./estado";
import { error, esObjeto, horaArgentina, invalido, leerCuerpo, quienDe } from "./comun";

/** El token de una cuenta creada acá. El login simulado la reconoce preguntando /api/yo (auth/autenticacion.ts). */
export const tokenDe = (email: string) => `sim:${email}`;

const limpio = (codigo: string) => codigo.toUpperCase().replace(/[^0-9A-Z]/g, "");

export const handlersCuenta = (estado: () => EstadoSim) => [
  // Los mensajes y el orden son los de operaciones/cuenta.py. El teléfono se normaliza más simple que allá.
  http.post("*/api/cuenta", async ({ request }) => {
    const e = estado();
    const cuerpo = await leerCuerpo(request);
    if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
    const datos: Record<string, string> = {};
    for (const [campo, nombre] of [["codigo", "el código de invitación"], ["establecimiento", "el nombre del establecimiento"], ["nombre", "el nombre"], ["telefono", "el teléfono"], ["email", "el email"], ["clave", "la contraseña"]]) {
      const valor = cuerpo[campo];
      if (typeof valor !== "string" || !valor.trim()) return invalido(`Falta ${nombre}.`, campo);
      datos[campo] = campo === "clave" ? valor : valor.trim();
    }
    const digitos = datos.telefono.replace(/\D/g, "").replace(/^(549|54|0)/, "");
    if (digitos.length !== 10) return invalido("Escribí el número con el código de área, sin 0 ni 15. Por ejemplo: 3735 123456.", "telefono");
    const telefono = `+549${digitos}`;
    const email = datos.email.toLowerCase();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@.]{2,}$/.test(email)) return invalido("Ese email no parece completo.", "email");
    if (datos.clave.length < 8) return invalido("La contraseña tiene que tener 8 caracteres o más.", "clave");
    if (cuerpo.terminos_version !== TERMINOS_VERSION) return invalido("Los términos cambiaron. Cerrá y volvé a abrir la pantalla.", "terminos_version");

    const codigo = limpio(datos.codigo);
    if (e.invitaciones[codigo] !== "sin_usar") return invalido("Ese código no sirve: está mal escrito, ya se usó o venció. Revisalo o pedinos otro.", "codigo");
    if (Object.values(e.usuarios).some((u) => u.telefono === telefono)) return invalido("No podemos usar ese teléfono. Revisá el número o escribinos.", "telefono");
    if (email in CUENTAS_PRUEBA || e.tokens[tokenDe(email)]) return invalido("No podemos usar ese email. Revisalo o escribinos.", "email");

    const id = nuevoId();
    e.invitaciones[codigo] = "usada";
    e.usuarios[id] = {
      id, nombre: datos.nombre, rol: "dueno", activa: true, telefono, telefono_por_verificar: true,
      propio: { id: nuevoId(), nombre: datos.establecimiento },
    };
    e.tokens[tokenDe(email)] = id;
    return HttpResponse.json({ telefono }, { status: 201 });
  }),

  http.post("*/api/cuenta/codigo-telefono", ({ request }) => {
    const u = quienDe(estado(), request);
    if (u instanceof Response) return u;
    if (!u.telefono_por_verificar) return error(422, { error: "validacion", mensaje: "Tu WhatsApp ya está activado." });
    return HttpResponse.json({
      codigo: String(Math.floor(Math.random() * 1_000_000)).padStart(6, "0"),
      vence_en: horaArgentina(new Date(Date.now() + 30 * 60_000)),
      bot_telefono: "+15550001111",
    });
  }),
];
