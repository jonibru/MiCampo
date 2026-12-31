// Entrar, salir y acceso: rol por membresía (RF-28), baja que corta el acceso en el momento y caché que no
// sobrevive a la sesión (RB-18, HU-08).
import { act, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrirCarga, abrir, barra, salir } from "./abrir";
import { servidor } from "./preparar";

describe("entrar", () => {
  it("sin sesión pide email y contraseña", async () => {
    abrir(null);
    expect(await screen.findByRole("button", { name: "Entrar" })).toBeInTheDocument();
    expect(screen.queryByText("Lluvias")).not.toBeInTheDocument();
  });

  it("la contraseña se puede ver y volver a ocultar sin perder lo escrito", async () => {
    const { usuario } = abrir(null);
    const campo = await screen.findByLabelText("Contraseña");
    await usuario.type(campo, "una-clave-larga");
    expect(campo).toHaveAttribute("type", "password");
    await usuario.click(screen.getByRole("button", { name: "Ver la contraseña" }));
    expect(campo).toHaveAttribute("type", "text");
    expect(campo).toHaveValue("una-clave-larga");
    await usuario.click(screen.getByRole("button", { name: "Ver la contraseña" }));
    expect(campo).toHaveAttribute("type", "password");
  });

  it("con datos incompletos o equivocados no entra y lo dice", async () => {
    const { usuario } = abrir(null);
    await usuario.click(await screen.findByRole("button", { name: "Entrar" }));
    expect(screen.getByText("Completá el email y la contraseña.")).toBeInTheDocument();

    await usuario.type(screen.getByLabelText("Email"), "nadie@prueba.com");
    await usuario.type(screen.getByLabelText("Contraseña"), "una-clave-larga");
    await usuario.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByText("El email o la contraseña no coinciden.")).toBeInTheDocument();
  });

  it("al entrar ve el Inicio de su establecimiento, y en Más su cuenta", async () => {
    const { usuario } = abrir(null, "/");
    await usuario.click(await screen.findByRole("link", { name: "Iniciar sesión" }));
    await usuario.type(await screen.findByLabelText("Email"), "Encargado@Prueba.com ");
    await usuario.type(screen.getByLabelText("Contraseña"), "una-clave-larga");
    await usuario.click(screen.getByRole("button", { name: "Entrar" }));

    expect(await screen.findByRole("heading", { name: "La Esperanza" })).toBeInTheDocument();
    await usuario.click(barra().getByRole("link", { name: "Más" }));
    const cuenta = await screen.findByRole("region", { name: "Mi cuenta" });
    expect(within(cuenta).getByText("Pedro Gómez")).toBeInTheDocument();
    expect(within(cuenta).getByText("La Esperanza")).toBeInTheDocument();
  });
});

describe("acceso", () => {
  it("un usuario dado de baja no ve datos: le dice que su acceso se cortó y puede salir", async () => {
    const { usuario } = abrir("baja");
    expect(await screen.findByText("Tu usuario no tiene acceso a ningún establecimiento.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Lluvias" })).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Salir" }));
    expect(await screen.findByRole("button", { name: "Entrar" })).toBeInTheDocument();
  });

  it("si lo dan de baja mientras usa el panel, el próximo pedido le corta el acceso", async () => {
    const { usuario } = abrir("encargado");
    await screen.findByText(/Total del mes:/);
    estadoSimulada().usuarios["u-encargado"].activa = false;
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "10");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    // Pasa a la pantalla de acceso cortado: no quedan a la vista ni el formulario ni las lluvias.
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Lluvias" })).not.toBeInTheDocument());
    expect(screen.getByText("Tu usuario no tiene acceso a ningún establecimiento.")).toBeInTheDocument();
    expect(screen.queryByText(/Total del mes:/)).not.toBeInTheDocument();
    expect(estadoSimulada().lluvias).toHaveLength(3);
  });

  it("si la sesión vence, vuelve a pedir entrar y no deja datos guardados", async () => {
    const { consultas } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    servidor.use(http.get("*/api/lluvias", () =>
      HttpResponse.json({ error: "sin_sesion", mensaje: "Tu sesión venció. Volvé a entrar." }, { status: 401 })));
    // Como al volver a la pestaña con el dato vencido: se vuelve a pedir.
    await consultas.invalidateQueries({ queryKey: ["lluvias"] });
    expect(await screen.findByRole("button", { name: "Entrar" })).toBeInTheDocument();
    expect(consultas.getQueryCache().getAll()).toHaveLength(0);
  });
});

describe("otra cuenta en el mismo navegador (RNF-16, RB-18)", () => {
  it("si en otra pestaña entra otra persona, se borra lo guardado y no queda ni lo escrito en el formulario", async () => {
    const { usuario, consultas, auth } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    expect(consultas.getQueryData<{ rol: string }>(["yo"])?.rol).toBe("dueno");
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "33");

    // Supabase avisa el cambio de sesión a todas las pestañas: acá, el login de otra cuenta sin haber salido.
    await act(() => auth.entrar("encargado@prueba.com", "una-clave-larga"));

    await waitFor(() => expect(consultas.getQueryData<{ rol: string }>(["yo"])?.rol).toBe("encargado"));
    expect(await screen.findByLabelText("Milímetros")).toHaveValue("");
    await screen.findByText("Total del mes: 25 mm");
    // Lo que queda guardado es solo lo pedido con la sesión nueva.
    const yo = consultas.getQueryData<{ rol: string }>(["yo"]);
    expect(yo?.rol).toBe("encargado");
  });
});

describe("salir", () => {
  it("borra todo lo guardado: quien entra después no ve datos de la sesión anterior (RB-18)", async () => {
    const { usuario, consultas } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    expect(consultas.getQueryCache().getAll().length).toBeGreaterThan(0);

    await salir(usuario);
    await screen.findByRole("button", { name: "Entrar" });
    expect(consultas.getQueryCache().getAll()).toHaveLength(0);

    await usuario.type(screen.getByLabelText("Email"), "encargado@prueba.com");
    await usuario.type(screen.getByLabelText("Contraseña"), "una-clave-larga");
    await usuario.click(screen.getByRole("button", { name: "Entrar" }));
    await screen.findByRole("navigation", { name: "Secciones" });
    await usuario.click(barra().getByRole("link", { name: "Más" }));
    const cuenta = await screen.findByRole("region", { name: "Mi cuenta" });
    expect(within(cuenta).getByText("Pedro Gómez")).toBeInTheDocument();
    expect(screen.queryByText("Juan Pérez")).not.toBeInTheDocument();
  });
});
