/**
 * Términos de la prueba y consentimiento para guardar los audios (RF-23, RNF-04). Al cambiar una palabra, cambiar
 * también la versión, acá y en backend/micampo/operaciones/cuenta.py: con cada cuenta se guarda qué versión aceptó.
 * Dicen solo lo que el sistema hace hoy: los audios no se borran solos (decisión del 18/12/2026).
 */
export const TERMINOS_VERSION = "2026-12-18";

export const TERMINOS: { titulo: string; texto: string }[] = [
  {
    titulo: "Mi Campo está en prueba",
    texto: "Registra las labores, lluvias, compras, stock y costos de tu campo con lo que mandás por WhatsApp o cargás en el panel. Puede fallar o cambiar: revisá los números antes de decidir con ellos.",
  },
  {
    titulo: "Qué guardamos",
    texto: "Tu nombre, email y teléfono, los datos de tu establecimiento, y los mensajes y audios que le mandás al bot, con su transcripción.",
  },
  {
    titulo: "Para qué",
    texto: "Para cargar tus datos, responderte y corregir errores. No los vendemos ni los usamos para publicidad.",
  },
  {
    titulo: "Quién los ve",
    texto: "Vos, las personas de tu establecimiento y el equipo de Mi Campo cuando hace falta revisar o corregir algo. Para funcionar usamos servicios de otras empresas (WhatsApp, alojamiento, transcripción e inteligencia artificial), algunos fuera del país.",
  },
  {
    titulo: "Cuánto tiempo",
    texto: "Mientras dure la prueba. No se borran solos.",
  },
  {
    titulo: "Cómo pedir que se borren",
    texto: "Escribile a quien te dio el código de invitación. Borramos tu cuenta, tus mensajes y tus audios. En las copias de respaldo pueden quedar hasta 30 días más.",
  },
];
