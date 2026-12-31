// Mismos formatos que operaciones/cuenta.py. El servidor comprueba además la invitación y los datos repetidos.
export const VACIO = { codigo: "", establecimiento: "", nombre: "", telefono: "", email: "", clave: "" };
export type Campo = keyof typeof VACIO;
export type Errores = Partial<Record<Campo | "general", string>>;
export const CAMPOS = Object.keys(VACIO) as Campo[];

const FALTA: Record<Campo, string> = {
  codigo: "Falta el código de invitación.",
  establecimiento: "Escribí el nombre del establecimiento.",
  nombre: "Escribí tu nombre.",
  telefono: "Escribí tu celular con el código de área.",
  email: "Escribí tu correo electrónico.",
  clave: "Elegí una contraseña.",
};

/** WhatsApp argentino con o sin 0, 15 y prefijo de país. Otros países con + o 00. */
export function normalizarTelefono(valor: string): string | null {
  if (!/^\+?[\d\s().-]+$/.test(valor)) return null;
  let n = valor.replace(/\D/g, "");
  const internacional = valor.startsWith("+") || n.startsWith("00");
  n = n.replace(/^00/, "");
  if (internacional && !n.startsWith("54")) return /^[1-9]\d{7,14}$/.test(n) ? "+" + n : null;
  if (n.startsWith("54") && (internacional || n.length > 11)) {
    n = n.slice(2);
    if (n.length > 10) n = n.replace(/^9/, "");
  }
  n = n.replace(/^0/, "");
  if (n.length === 12) {
    const areas = n.startsWith("11") ? [2] : [3, 4];
    const area = areas.find((i) => n.startsWith("15", i));
    if (area) n = n.slice(0, area) + n.slice(area + 2);
  }
  return n.length === 10 ? "+549" + n : null;
}

export function validarCampo(campo: Campo, valor: string): string | undefined {
  const limpio = valor.trim();
  if (!/[^\s\p{Cf}\p{Cc}]/u.test(limpio)) return FALTA[campo];
  switch (campo) {
    case "codigo":
      if (!/^[23456789ABCDEFGHJKMNPQRSTWXYZ]{12}$/i.test(limpio.replace(/[\s-]/g, "")))
        return "Revisá las 12 letras y números del código.";
      break;
    case "nombre":
    case "establecimiento":
      if ([...limpio].length > 80) return "Usá hasta 80 caracteres.";
      if (!/\p{L}/u.test(limpio) && !(campo === "establecimiento" && /\d/.test(limpio)))
        return campo === "nombre" ? "Escribí tu nombre con letras." : "Incluí letras o números.";
      break;
    case "telefono":
      if (!normalizarTelefono(limpio)) return "Incluí el área, por ejemplo 3735 401122.";
      break;
    case "email":
      if (limpio.length > 254 || !/^[^\s@,;<>".]+(?:\.[^\s@,;<>".]+)*@(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$/i.test(limpio))
        return "Usá un correo como nombre@ejemplo.com.";
      break;
    case "clave":
      if ([...valor].length < 8) return "Usá 8 caracteres o más.";
      if (new TextEncoder().encode(valor).length > 72) return "Elegí una contraseña más corta.";
  }
}
