// Calcular aplicación (RF-48; pedido del 26/12/2026): la cuenta, siempre redondeada para el lado seguro, la pantalla y el paso
// a la orden para el plaguero.
import { screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { cobertura, porHa, type Insumo } from "../src/util/cobertura";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, elegirLote } from "./abrir";
import { orden } from "./datos";
import { servidor } from "./preparar";

const glifosato = () => estadoSimulada().productos.find((p) => p.id === "pr-1")!;

describe("la cuenta", () => {
  const soja: Insumo = { tenes: "120", unidad: "bolsa", dosis: "60", por: "kg", contenido: "40" };

  it("semilla en kilos por ha: 120 bolsas de 40 kg a 60 kg/ha dan para 80 ha; para 110 faltan 45 bolsas", () => {
    expect(cobertura(soja, "110")).toEqual({ alcanza: "80.0", necesita: "165", falta: "45" });
    expect(cobertura(soja, "80")).toEqual({ alcanza: "80.0", necesita: "120", falta: "0" });
  });

  it("semilla en semillas por ha, y en bolsas por ha", () => {
    expect(cobertura({ tenes: "100", unidad: "bolsa", dosis: "65000", por: "semilla", contenido: "80000" }, "130")).toEqual({ alcanza: "123.0", necesita: "106", falta: "6" });
    expect(cobertura({ tenes: "100", unidad: "bolsa", dosis: "0.9", por: "bolsa" }, "120")).toEqual({ alcanza: "111.1", necesita: "108", falta: "8" });
  });

  it("litros: las ha se redondean para abajo y lo que falta para arriba", () => {
    expect(cobertura({ tenes: "10", unidad: "l", dosis: "3", por: "l" }, "4")).toEqual({ alcanza: "3.3", necesita: "12.00", falta: "2.00" });
    expect(cobertura({ tenes: "1", unidad: "l", dosis: "0.003", por: "l" }, "333.4")).toEqual({ alcanza: "333.3", necesita: "1.01", falta: "0.01" });
  });

  it("sin nada en stock no alcanza para ninguna; con un dato que falta o que no sirve, no hay cuenta", () => {
    expect(cobertura({ ...soja, tenes: "0" }, "10")).toEqual({ alcanza: "0.0", necesita: "15", falta: "15" });
    for (const malo of [{ dosis: "0" }, { dosis: "" }, { dosis: "-1" }, { tenes: "-4" }, { contenido: null }, { contenido: "0" }]) expect(cobertura({ ...soja, ...malo }, "10")).toBeNull();
    for (const ha of ["0", "", "-5", "abc"]) expect(cobertura(soja, ha)).toBeNull();
  });

  it("la dosis de la última vez sale de lo que se usó y las ha", () => {
    expect(porHa("300.000", "120.00")).toBe("2.5");
    expect(porHa("100", "3")).toBe("33.33");
    expect(porHa("100", "0")).toBeNull();
  });
});

describe("la pantalla", () => {
  // La pulverización que ya está cargada usó 300 l: quedan 500.
  beforeEach(() => { glifosato().stock = "800.000"; });
  const insumo = (nombre = "Glifosato 66%") => screen.getByRole("group", { name: nombre });
  const dosis = (nombre?: string) => within(insumo(nombre)).getByRole("textbox");
  const crear = () => screen.getByRole("button", { name: "Crear orden de trabajo" });
  const elegir = async (u: ReturnType<typeof abrir>["usuario"], id: string) =>
    u.selectOptions(await screen.findByLabelText(/^(Elegí un producto|Agregar otro producto)$/), id);

  it("desde un lote trae sus ha, y la mezcla de la última pulverización con su dosis", async () => {
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    await usuario.click(await screen.findByRole("link", { name: "Calcular aplicación" }));
    expect(await screen.findByLabelText("Hectáreas a hacer")).toHaveValue("120");
    // El lote ya está dicho arriba: no se vuelve a elegir.
    expect(screen.getByText(/^Lote 1 · /)).toBeInTheDocument();
    expect(screen.queryByLabelText("Lote")).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: /^Usar la mezcla de la última pulverización \(Lote 1, / }));
    expect(dosis()).toHaveValue("2,5");
    expect(insumo()).toHaveTextContent(/Lleva300\sl/);
    expect(insumo()).toHaveTextContent(/Tenés 500\sl$/);
    expect(document.querySelector(".pantalla__volver")).toHaveTextContent("Lote");
  });

  it("sin lote se escriben las ha; si falta producto lo dice, sin frenar", async () => {
    const { usuario } = abrir("encargado", "/aplicacion");
    await usuario.type(await screen.findByLabelText("Hectáreas a hacer"), "250");
    await elegir(usuario, "pr-1");
    expect(insumo()).toHaveTextContent(/Lleva625\sl/);
    expect(insumo()).toHaveTextContent(/Tenés 500\sl · faltan 125\sl/);
    expect(crear()).toBeEnabled();
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Sacar Glifosato 66%" }));
    expect(screen.queryByRole("button", { name: "Crear orden de trabajo" })).not.toBeInTheDocument();
  });

  it("elegir el lote pone sus ha", async () => {
    const { usuario } = abrir("dueno", "/aplicacion");
    await usuario.selectOptions(await screen.findByLabelText("Lote"), "lo-2");
    expect(screen.getByLabelText("Hectáreas a hacer")).toHaveValue("80");
  });

  it("la orden pendiente de otro lote se avisa y no se resta", async () => {
    orden();
    const { usuario } = abrir("dueno", "/aplicacion?lote=lo-1");
    await elegir(usuario, "pr-1");
    expect(insumo()).toHaveTextContent(/Tenés 500\slHay 200\sl en otra orden pendiente$/);
    expect(insumo()).not.toHaveTextContent("faltan");
  });

  it("con varias órdenes suma; las hechas no cuentan", async () => {
    orden();
    orden({ id: "or-2", numero: 2, lote_id: "lo-3", ha: "10" });
    orden({ id: "or-3", numero: 3, labor_id: "la-1" });
    const { usuario } = abrir("dueno", "/aplicacion?lote=lo-1");
    await elegir(usuario, "pr-1");
    expect(insumo()).toHaveTextContent(/Hay 225\sl en otras 2 órdenes pendientes$/);
  });

  it("si la orden pendiente es de este lote, lo dice distinto para no armarla dos veces", async () => {
    orden();
    const { usuario } = abrir("dueno", "/aplicacion?lote=lo-2");
    await elegir(usuario, "pr-1");
    expect(insumo()).toHaveTextContent(/Este lote ya tiene una orden pendiente con 200\sl$/);
    expect(insumo()).not.toHaveTextContent("otra orden");
  });

  it("con el stock en negativo lo dice y calcula igual", async () => {
    glifosato().stock = "290.000";
    const { usuario } = abrir("dueno", "/aplicacion?lote=lo-1");
    await elegir(usuario, "pr-1");
    expect(insumo()).toHaveTextContent(/El stock figura en -10\sl: falta cargar una compra/);
    expect(insumo()).toHaveTextContent(/Lleva300\sl/);
  });

  it("una semilla se puede calcular en bolsas, en kilos o en semillas por ha, sin orden para el plaguero", async () => {
    estadoSimulada().productos.push({
      id: "pr-soja", catalogo_id: null, nombre: "Soja DM 46i20", categoria: "semilla", unidad: "bolsa", cultivo_id: "cu-1", kg_por_bolsa: "40.00", semillas_por_bolsa: null, precio: null, stock: "120.000",
    });
    const { usuario } = abrir("dueno", "/aplicacion");
    await usuario.type(await screen.findByLabelText("Hectáreas a hacer"), "110");
    await elegir(usuario, "pr-soja");
    // Las semillas por bolsa no se saben: esa manera no se ofrece.
    expect(within(within(insumo("Soja DM 46i20")).getByRole("group")).getAllByRole("button").map((b) => b.textContent)).toEqual(["bolsas/ha", "kg/ha"]);
    await usuario.click(within(insumo("Soja DM 46i20")).getByRole("button", { name: "kg/ha" }));
    await usuario.type(dosis("Soja DM 46i20"), "60");
    expect(insumo("Soja DM 46i20")).toHaveTextContent(/Lleva165\sbolsas/);
    expect(insumo("Soja DM 46i20")).toHaveTextContent(/Tenés 120\sbolsas · faltan 45\sbolsas/);
    expect(screen.queryByRole("button", { name: "Crear orden de trabajo" })).not.toBeInTheDocument();
    expect(screen.getByText(/lleva solo productos en litros o en kilos/)).toBeInTheDocument();
  });

  it("es una cuenta: no manda nada a guardar", async () => {
    const escrituras: string[] = [];
    servidor.events.on("request:start", ({ request }) => { if (request.method !== "GET") escrituras.push(request.url); });
    const { usuario } = abrir("dueno", "/aplicacion?lote=lo-1");
    await elegir(usuario, "pr-1");
    await usuario.click(crear());
    await screen.findByRole("heading", { level: 1, name: "Orden para el plaguero" });
    expect(escrituras).toEqual([]);
    expect(glifosato().stock).toBe("800.000");
  });

  it("la dirección de antes (¿Para cuántas ha alcanza?) lleva acá, con el mismo lote", async () => {
    abrir("dueno", "/cobertura?lote=lo-1");
    expect(await screen.findByRole("heading", { level: 1, name: "Calcular aplicación" })).toBeInTheDocument();
    expect(await screen.findByLabelText("Hectáreas a hacer")).toHaveValue("120");
  });

  describe("Crear orden de trabajo", () => {
    it("pide lo que falta antes de seguir", async () => {
      const { usuario } = abrir("dueno", "/aplicacion");
      await elegir(usuario, "pr-2");
      await usuario.click(crear());
      expect(screen.getByText("Escribí las ha.")).toBeInTheDocument();
      expect(screen.getByText("Escribí la dosis.")).toBeInTheDocument();
      await usuario.type(dosis("Urea granulada"), "0");
      expect(screen.getByText("Tiene que ser más que cero.")).toBeInTheDocument();
      expect(screen.getByRole("heading", { level: 1, name: "Calcular aplicación" })).toBeInTheDocument();
    });

    it("pasa el lote, las ha y los productos con su dosis: queda guardarla", async () => {
      estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" };
      const { usuario } = abrir("dueno", "/aplicacion?lote=lo-1");
      await usuario.clear(await screen.findByLabelText("Hectáreas a hacer"));
      await usuario.type(screen.getByLabelText("Hectáreas a hacer"), "100");
      await elegir(usuario, "pr-1");
      await elegir(usuario, "pr-2");
      await usuario.type(dosis("Urea granulada"), "3,");
      await usuario.click(crear());
      await waitFor(() => expect(screen.getByLabelText("Lote")).toHaveValue("lo-1"));
      expect(screen.getByLabelText("Hectáreas")).toHaveValue("100");
      await waitFor(() => expect(screen.getByLabelText("Tanque en litros")).toHaveValue("3000"));
      await usuario.click(screen.getByRole("button", { name: "Guardar orden" }));
      expect(await screen.findByRole("heading", { level: 1, name: "Orden 001" })).toBeInTheDocument();
      expect(estadoSimulada().ordenes[0]).toMatchObject({ lote_id: "lo-1", ha: "100", insumos: [{ producto_id: "pr-1", dosis_ha: "2.5" }, { producto_id: "pr-2", dosis_ha: "3" }] });
    });

    it("volver de la orden sin tocarla no pregunta nada y encuentra la cuenta como estaba", async () => {
      const { usuario } = abrir("dueno", "/lotes/lo-1");
      await usuario.click(await screen.findByRole("link", { name: "Calcular aplicación" }));
      await elegir(usuario, "pr-1");
      await usuario.clear(dosis());
      await usuario.type(dosis(), "3");
      await usuario.click(crear());
      await screen.findByRole("heading", { level: 1, name: "Orden para el plaguero" });
      await usuario.click(await screen.findByRole("link", { name: "Calcular aplicación" }));
      expect(await screen.findByRole("group", { name: "Glifosato 66%" })).toHaveTextContent(/Lleva360\sl/);
      expect(dosis()).toHaveValue("3");
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(document.querySelector(".pantalla__volver")).toHaveTextContent("Lote");
    });

    it("sin lote, las ha calculadas quedan al elegirlo; al cambiarlo por otro van las suyas", async () => {
      const { usuario } = abrir("dueno", "/aplicacion");
      await usuario.type(await screen.findByLabelText("Hectáreas a hacer"), "35");
      await elegir(usuario, "pr-1");
      await usuario.click(crear());
      await elegirLote(usuario, "lo-2");
      expect(screen.getByLabelText("Hectáreas")).toHaveValue("35");
      await elegirLote(usuario, "lo-1");
      expect(screen.getByLabelText("Hectáreas")).toHaveValue("120");
    });
  });

  it("Cargar una orden estando en un lote la abre con ese lote elegido", async () => {
    const { usuario } = abrir("dueno", "/lotes/lo-2");
    await screen.findByRole("heading", { level: 1, name: /Lote 2/ });
    await usuario.click(screen.getByRole("button", { name: "Cargar datos" }));
    await usuario.click(screen.getByRole("button", { name: /^Orden para el plaguero/ }));
    await waitFor(() => expect(screen.getByLabelText("Lote")).toHaveValue("lo-2"));
    expect(screen.getByLabelText("Hectáreas")).toHaveValue("80");
  });
});
