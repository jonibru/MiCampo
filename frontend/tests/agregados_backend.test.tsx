// Agregados del backend aceptados el 3/12/2026 (docs/api-panel.md): 503 no_disponible, nombre "Administrador" en las
// cargas del administrador (RF-42), 401 antes que 422 y cuenta de Supabase sin usuario de Mi Campo.
import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { abrirCarga, abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

const NO_DISPONIBLE = { error: "no_disponible", mensaje: "El sistema no está disponible en este momento. Probá de nuevo en un rato." };

function unaLluvia(nombre: string | null) {
  return {
    desde: "2026-12-01", hasta: "2026-12-31", total_mm: "5.0",
    lluvias: [{ id: "x", fecha: HOY, mm: "5.0", origen: "panel", creado_por: { id: "adm", nombre },
      creado_en: "2026-12-03T10:00:00-03:00", puede_anular: false }],
  };
}

describe("503 no_disponible", () => {
  it("al leer se reintenta solo y, si se arregla, muestra los datos", async () => {
    let veces = 0;
    // La pantalla también pide las del último año, para los totales: acá se cuenta solo el mes del calendario.
    servidor.use(http.get("*/api/lluvias", ({ request }) => (
      new URL(request.url).searchParams.get("hasta") === "2026-12-31" && ++veces === 1 ? HttpResponse.json(NO_DISPONIBLE, { status: 503 }) : undefined)));
    abrir("dueno");
    expect(await screen.findByText(/Total del mes/, {}, { timeout: 4000 })).toBeInTheDocument();
    expect(veces).toBe(2);
  });

  it("si sigue sin responder, muestra el mensaje del backend con Reintentar", async () => {
    servidor.use(http.get("*/api/lluvias", () => HttpResponse.json(NO_DISPONIBLE, { status: 503 })));
    abrir("dueno");
    const calendario = within(await screen.findByRole("region", { name: "diciembre 2026" }));
    expect(await calendario.findByText(new RegExp(NO_DISPONIBLE.mensaje.slice(0, 30)), {}, { timeout: 6000 })).toBeInTheDocument();
    expect(calendario.getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  it("al guardar no se reintenta solo: muestra el mensaje y la carga no se manda de nuevo", async () => {
    let posts = 0;
    servidor.use(http.post("*/api/lluvias", () => {
      posts++;
      return HttpResponse.json(NO_DISPONIBLE, { status: 503 });
    }));
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "4");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByText(NO_DISPONIBLE.mensaje)).toBeInTheDocument();
    expect(posts).toBe(1);
  });
});

describe("quién cargó", () => {
  it("las cargas del administrador muestran 'Administrador' (RF-42)", async () => {
    servidor.use(http.get("*/api/lluvias", () => HttpResponse.json(unaLluvia("Administrador"))));
    const { usuario } = abrir("dueno", "/historial");
    await usuario.click(await screen.findByRole("button", { name: /Calendario de lluvias/i }));
    expect(await screen.findByText("Administrador · en el panel")).toBeInTheDocument();
  });

  it("si la persona ya no es visible (nombre null), dice 'otra persona'", async () => {
    servidor.use(http.get("*/api/lluvias", () => HttpResponse.json(unaLluvia(null))));
    const { usuario } = abrir("dueno", "/historial");
    await usuario.click(await screen.findByRole("button", { name: /Calendario de lluvias/i }));
    expect(await screen.findByText("otra persona · en el panel")).toBeInTheDocument();
  });
});

describe("sesión antes que validación", () => {
  it("la simulada, como el backend, responde 401 sin sesión aunque el cuerpo sea inválido", async () => {
    const r = await fetch("http://localhost/api/lluvias", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    expect(r.status).toBe(401);
    expect(await r.json()).toMatchObject({ error: "sin_sesion" });
  });

  it("una cuenta de Supabase sin usuario de Mi Campo ve el aviso de acceso, sin datos", async () => {
    servidor.use(http.get("*/api/yo", () =>
      HttpResponse.json({ error: "sin_acceso", mensaje: "Tu usuario no tiene acceso a ningún establecimiento." }, { status: 403 })));
    abrir("dueno");
    expect(await screen.findByText("Tu usuario no tiene acceso a ningún establecimiento.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Lluvias" })).not.toBeInTheDocument();
  });
});
