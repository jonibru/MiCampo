// Crear la cuenta con código de invitación y activar el WhatsApp desde Inicio (RF-23, RNF-04, RNF-19).
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { INVITACION_PRUEBA } from "../src/api/simulada/estado";
import { TERMINOS, TERMINOS_VERSION } from "../src/terminos";
import { abrir } from "./abrir";
import { AHORA, servidor } from "./preparar";

const DATOS: Record<string, string> = {
  "Correo electrónico": "juana@prueba.com",
  "Nombre y apellido": "Juana Pérez",
  "Celular (WhatsApp)": "3735 401122",
  "Establecimiento": "La Nueva",
  Contraseña: "una-clave-larga",
  "Código de invitación": INVITACION_PRUEBA,
};

type Usuario = ReturnType<typeof abrir>["usuario"];

async function completar(usuario: Usuario, cambios: Record<string, string> = {}) {
  for (const [campo, valor] of Object.entries({ ...DATOS, ...cambios })) {
    const entrada = screen.getByLabelText(campo);
    await usuario.clear(entrada);
    if (valor) await usuario.type(entrada, valor);
  }
}
const crear = (usuario: Usuario) => usuario.click(screen.getByRole("button", { name: "Crear cuenta" }));

async function conCuentaNueva() {
  const vista = abrir(null, "/crear-cuenta");
  await screen.findByRole("heading", { name: "Crear cuenta" });
  await completar(vista.usuario);
  await crear(vista.usuario);
  await screen.findByRole("region", { name: "Falta activar tu WhatsApp" });
  return vista;
}
const nueva = () => Object.values(estadoSimulada().usuarios).find((u) => u.nombre === "Juana Pérez")!;

describe("Crear cuenta", () => {
  it("sin sesión se ve directo el ingreso, y de ahí se va a crear la cuenta y se vuelve", async () => {
    const { usuario } = abrir(null, "/");
    expect(await screen.findByRole("heading", { level: 1, name: "Ingresar" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByLabelText("Contraseña")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Entrar" })).toBeInTheDocument();
    expect(screen.getByText(/¿Tenés una invitación\?/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: "Crear cuenta" }));
    const formulario = screen.getByRole("form", { name: "Crear cuenta" });
    expect([...formulario.querySelectorAll("label")].map((l) => l.textContent)).toEqual(Object.keys(DATOS));
    await usuario.click(screen.getByRole("link", { name: "Volver al ingreso" }));
    expect(screen.getByRole("heading", { name: "Ingresar" })).toBeInTheDocument();
  });

  it("se llega desde Entrar y se vuelve", async () => {
    const { usuario } = abrir(null, "/inicio");
    await usuario.click(await screen.findByRole("link", { name: "Crear cuenta" }));
    expect(screen.getByRole("heading", { name: "Crear cuenta" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: "Entrar" }));
    expect(screen.getByRole("button", { name: "Entrar" })).toBeInTheDocument();
  });

  it("manda los datos con la versión de los términos y entra a Inicio en su establecimiento", async () => {
    let cuerpo: unknown;
    servidor.events.on("request:start", async ({ request }) => {
      if (request.url.endsWith("/api/cuenta")) cuerpo = await request.clone().json();
    });
    await conCuentaNueva();
    expect(cuerpo).toEqual({
      codigo: INVITACION_PRUEBA, establecimiento: "La Nueva", nombre: "Juana Pérez", telefono: "3735 401122",
      email: "juana@prueba.com", clave: "una-clave-larga", terminos_version: TERMINOS_VERSION,
    });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("La Nueva");
    expect(screen.queryByText("La Esperanza")).not.toBeInTheDocument();
  });

  it("marca todo lo que falta junto y no manda nada", async () => {
    let pedidos = 0;
    servidor.events.on("request:start", ({ request }) => { if (request.url.endsWith("/api/cuenta")) pedidos++; });
    const { usuario } = abrir(null, "/crear-cuenta");
    await screen.findByRole("heading", { name: "Crear cuenta" });
    await crear(usuario);
    for (const campo of Object.keys(DATOS)) expect(screen.getByLabelText(campo)).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Código de invitación")).toHaveAccessibleDescription("Falta el código de invitación.");
    expect(screen.getByLabelText("Correo electrónico")).toHaveFocus();
    await completar(usuario, { Contraseña: "corta" });
    await crear(usuario);
    expect(screen.getByLabelText("Contraseña")).toHaveAccessibleDescription(/8 caracteres o más/);
    expect(pedidos).toBe(0);
  });

  it("señala formatos inválidos juntos y al corregir no cambia el foco ni gasta la invitación", async () => {
    const { usuario } = abrir(null, "/crear-cuenta");
    await screen.findByRole("heading", { name: "Crear cuenta" });
    await completar(usuario, {
      "Código de invitación": "123", Establecimiento: "---", "Nombre y apellido": "123",
      "Celular (WhatsApp)": "401122", "Correo electrónico": "ana@ejemplo..com", Contraseña: "á".repeat(37),
    });
    await crear(usuario);
    for (const campo of Object.keys(DATOS)) expect(screen.getByLabelText(campo)).toHaveAttribute("aria-invalid", "true");
    const correo = screen.getByLabelText("Correo electrónico");
    await usuario.clear(correo);
    await usuario.type(correo, "ana+campo@ejemplo.com.ar");
    expect(correo).toHaveAttribute("aria-invalid", "false");
    expect(correo).toHaveFocus();
    expect(screen.getByLabelText("Contraseña")).toHaveAccessibleDescription(/más corta/);
    await completar(usuario, { "Código de invitación": "camp 7878 wxyz", "Celular (WhatsApp)": "03735 15-401122" });
    await crear(usuario);
    const activar = await screen.findByRole("region", { name: "Falta activar tu WhatsApp" });
    await waitFor(() => expect(activar).toHaveTextContent("+54 9 3735401122"));
  });

  it.each([
    ["un código que no sirve", { "Código de invitación": "AAAA-BBBB-CCCC" }, "Código de invitación", /Ese código no sirve/],
    ["un teléfono de otra persona", { "Celular (WhatsApp)": "3735 400002" }, "Celular (WhatsApp)", /No podemos usar ese teléfono/],
    ["un email de otra persona", { "Correo electrónico": "dueno@prueba.com" }, "Correo electrónico", /No podemos usar ese email/],
  ])("con %s marca el campo y conserva lo escrito", async (_caso, cambio, campo, mensaje) => {
    estadoSimulada().usuarios["u-encargado"].telefono = "+5493735400002";
    const { usuario } = abrir(null, "/crear-cuenta");
    await screen.findByRole("heading", { name: "Crear cuenta" });
    await completar(usuario, cambio);
    await crear(usuario);
    await waitFor(() => expect(screen.getByLabelText(campo)).toHaveAccessibleDescription(mensaje));
    expect(screen.getByLabelText("Nombre y apellido")).toHaveValue("Juana Pérez");
    expect(screen.getByLabelText("Contraseña")).toHaveValue("una-clave-larga");
    expect(screen.getByRole("button", { name: "Crear cuenta" })).toBeEnabled();
  });

  it("un código ya usado no crea otra cuenta", async () => {
    estadoSimulada().invitaciones[INVITACION_PRUEBA.replaceAll("-", "")] = "usada";
    const { usuario } = abrir(null, "/crear-cuenta");
    await screen.findByRole("heading", { name: "Crear cuenta" });
    await completar(usuario);
    await crear(usuario);
    expect(await screen.findByText(/Ese código no sirve/)).toBeInTheDocument();
    expect(nueva()).toBeUndefined();
  });

  it("si se corta la conexión no asegura que falló: manda a probar entrar", async () => {
    servidor.use(http.post("*/api/cuenta", () => HttpResponse.error()));
    const { usuario } = abrir(null, "/crear-cuenta");
    await screen.findByRole("heading", { name: "Crear cuenta" });
    await completar(usuario);
    await crear(usuario);
    expect(await screen.findByRole("alert")).toHaveTextContent(/no sabemos si la cuenta se creó\. Probá entrar/);
  });

  it.each([[429, "demasiados_pedidos", "Hubo demasiados intentos."], [503, "no_disponible", "Tu código sigue sirviendo."]])(
    "muestra el mensaje del backend ante un %i", async (estado, error, mensaje) => {
      servidor.use(http.post("*/api/cuenta", () => HttpResponse.json({ error, mensaje }, { status: estado })));
      const { usuario } = abrir(null, "/crear-cuenta");
      await screen.findByRole("heading", { name: "Crear cuenta" });
      await completar(usuario);
      await crear(usuario);
      expect(await screen.findByRole("alert")).toHaveTextContent(mensaje);
    });

  it("si la cuenta se creó y no se pudo entrar, lo dice", async () => {
    const { usuario, auth } = abrir(null, "/crear-cuenta");
    auth.entrar = () => Promise.reject(new Error("sin señal"));
    await screen.findByRole("heading", { name: "Crear cuenta" });
    await completar(usuario);
    await crear(usuario);
    expect(await screen.findByText(/Tu cuenta ya está lista/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: "Entrar" }));
    expect(screen.getByRole("button", { name: "Entrar" })).toBeInTheDocument();
  });

  it("dos toques seguidos mandan un solo pedido", async () => {
    let pedidos = 0;
    servidor.events.on("request:start", ({ request }) => { if (request.url.endsWith("/api/cuenta")) pedidos++; });
    const { usuario } = abrir(null, "/crear-cuenta");
    await screen.findByRole("heading", { name: "Crear cuenta" });
    await completar(usuario);
    await usuario.dblClick(screen.getByRole("button", { name: "Crear cuenta" }));
    await screen.findByRole("region", { name: "Falta activar tu WhatsApp" });
    expect(pedidos).toBe(1);
  });

  it("los términos se leen ahí mismo, sin casilla, y la contraseña se puede ver", async () => {
    const { usuario } = abrir(null, "/crear-cuenta");
    await screen.findByRole("heading", { name: "Crear cuenta" });
    expect(screen.getByText(/aceptás los términos y que guardemos tus audios/)).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    const leer = screen.getByRole("button", { name: "Leer los términos" });
    expect(leer).toHaveAttribute("aria-expanded", "false");
    await usuario.click(leer);
    expect(leer).toHaveAttribute("aria-expanded", "true");
    for (const t of TERMINOS) expect(screen.getByText(t.texto)).toBeInTheDocument();

    expect(screen.getByLabelText("Contraseña")).toHaveAttribute("type", "password");
    await usuario.click(screen.getByRole("button", { name: "Ver la contraseña" }));
    expect(screen.getByLabelText("Contraseña")).toHaveAttribute("type", "text");
  });

  it("con la sesión abierta va a Inicio", async () => {
    abrir("dueno", "/crear-cuenta");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("La Esperanza");
  });
});

describe("Activar el WhatsApp", () => {
  const tarjeta = () => screen.getByRole("region", { name: "Falta activar tu WhatsApp" });

  it("muestra el código, desde qué teléfono mandarlo y el enlace a WhatsApp; el resto de Inicio se usa", async () => {
    await conCuentaNueva();
    const codigo = (await within(tarjeta()).findByLabelText(/^Código /)).textContent!.replace(/\D/g, "");
    expect(codigo).toHaveLength(6);
    expect(tarjeta()).toHaveTextContent("desde el +54 9 3735401122");
    expect(tarjeta()).toHaveTextContent("Vence en 30 minutos");
    expect(within(tarjeta()).getByRole("link", { name: "Abrir WhatsApp" })).toHaveAttribute("href", `https://wa.me/15550001111?text=${codigo}`);
    expect(await screen.findByRole("region", { name: "Estado productivo" })).toBeInTheDocument();
  });

  it("cuando el bot lo recibe, la tarjeta se va sola y lo confirma", async () => {
    await conCuentaNueva();
    nueva().telefono_por_verificar = false;
    expect(await screen.findByText(/tu WhatsApp quedó activado/, {}, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Falta activar tu WhatsApp" })).not.toBeInTheDocument();
  });

  it("un código vencido no se muestra, y Código nuevo trae otro", async () => {
    const codigos = ["111111", "222222"];
    servidor.use(http.post("*/api/cuenta/codigo-telefono", () => HttpResponse.json({
      codigo: codigos.shift(), vence_en: new Date(Date.now() + (codigos.length ? -1000 : 1_800_000)).toISOString(), bot_telefono: null,
    })));
    const { usuario } = await conCuentaNueva();
    expect(await within(tarjeta()).findByText(/El código venció/)).toBeInTheDocument();
    expect(tarjeta()).not.toHaveTextContent("111 111");
    await usuario.click(within(tarjeta()).getByRole("button", { name: "Código nuevo" }));
    expect(await within(tarjeta()).findByText("222 222")).toBeInTheDocument();
    // Sin el número del bot configurado no hay enlace, pero el código se ve igual.
    expect(within(tarjeta()).queryByRole("link")).not.toBeInTheDocument();
  });

  it("al volver a Inicio muestra el mismo código mientras sirva", async () => {
    let pedidos = 0;
    servidor.events.on("request:start", ({ request }) => { if (request.url.endsWith("/codigo-telefono")) pedidos++; });
    const { usuario } = await conCuentaNueva();
    const antes = (await within(tarjeta()).findByLabelText(/^Código /)).textContent;
    await usuario.click(screen.getByRole("link", { name: "Lotes" }));
    vi.setSystemTime(new Date(AHORA.getTime() + 20 * 60_000));
    await usuario.click(screen.getByRole("link", { name: "Inicio" }));
    expect((await within(tarjeta()).findByLabelText(/^Código /)).textContent).toBe(antes);
    expect(tarjeta()).toHaveTextContent("Vence en 10 minutos");
    expect(pedidos).toBe(1);
  });

  it("si no se pudo traer el código se puede reintentar", async () => {
    servidor.use(http.post("*/api/cuenta/codigo-telefono", () => HttpResponse.json({ error: "demasiados_pedidos", mensaje: "x" }, { status: 429 }), { once: true }));
    const { usuario } = await conCuentaNueva();
    await usuario.click(await within(tarjeta()).findByRole("button", { name: "Reintentar" }));
    expect(await within(tarjeta()).findByLabelText(/^Código /)).toBeInTheDocument();
  });

  it.each(["dueno", "encargado"] as const)("quien ya estaba (%s) no ve la tarjeta ni pide código", async (como) => {
    let pedidos = 0;
    servidor.events.on("request:start", ({ request }) => { if (request.url.endsWith("/codigo-telefono")) pedidos++; });
    abrir(como, "/inicio");
    expect(await screen.findByRole("region", { name: "Estado productivo" })).toBeInTheDocument();
    expect(screen.queryByText(/activar tu WhatsApp/)).not.toBeInTheDocument();
    expect(pedidos).toBe(0);
  });
});
