// ¿Para cuántas ha alcanza? (pedido del 24/12/2026): la cuenta, siempre redondeada para el lado seguro, y la pantalla.
import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { cobertura, porHa, type Insumo } from "../src/util/cobertura";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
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
  const resultado = () => within(screen.getByRole("region", { name: "Resultado" }));
  // La pulverización que ya está cargada usó 300 l: quedan 500.
  beforeEach(() => { glifosato().stock = "800.000"; });

  it("desde un lote trae sus ha, y la mezcla de la última pulverización con su dosis", async () => {
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    await usuario.click(await screen.findByRole("link", { name: "Calcular insumos para 120 ha" }));
    expect(await screen.findByLabelText("Hectáreas")).toHaveValue("120");
    expect(resultado().getByText("Elegí con qué lo vas a hacer.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: /^Usar la mezcla de la última pulverización \(Lote 1, / }));
    const glifo = within(screen.getByRole("group", { name: "Glifosato 66%" }));
    expect(glifo.getAllByRole("textbox").map((x) => (x as HTMLInputElement).value)).toEqual(["500", "2,5"]);
    expect(resultado().getByText("Alcanza para todo")).toBeInTheDocument();
    expect(resultado().getByText("Con lo que hay llegás hasta 200 ha.")).toBeInTheDocument();
  });

  it("si no alcanza dice para cuántas da, qué se termina primero y cuánto falta", async () => {
    const { usuario } = abrir("encargado", "/cobertura");
    await usuario.type(await screen.findByLabelText("Hectáreas"), "250");
    await usuario.selectOptions(screen.getByLabelText("Elegí una semilla o un producto"), "pr-1");
    expect(resultado().getByText("200 de 250 ha")).toBeInTheDocument();
    expect(resultado().getByText("Lo primero que se termina es Glifosato 66%.")).toBeInTheDocument();
    expect(within(resultado().getByRole("list")).getByRole("listitem")).toHaveTextContent(/Faltan 125\sl.*Lleva 625\sl y tenés 500\sl/);
    // Un producto sin dosis no entra en la cuenta, y se dice.
    await usuario.selectOptions(screen.getByLabelText("Agregar otro"), "pr-2");
    expect(resultado().getByText(/Falta la dosis de un producto: puede cambiar\./)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Sacar Glifosato 66%" }));
    expect(resultado().getByText("Falta la dosis.")).toBeInTheDocument();
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
  });

  it("lo que se van a llevar las órdenes pendientes ya no está disponible", async () => {
    orden();
    const { usuario } = abrir("dueno", "/cobertura?lote=lo-1");
    await usuario.selectOptions(await screen.findByLabelText("Elegí una semilla o un producto"), "pr-1");
    const glifo = within(screen.getByRole("group", { name: "Glifosato 66%" }));
    expect(glifo.getAllByRole("textbox")[0]).toHaveValue("300");
    expect(glifo.getByText(/Hay 500\sl; las órdenes pendientes se llevan 200\sl\./)).toBeInTheDocument();
  });

  it("con el stock en negativo parte de cero y pide revisarlo", async () => {
    glifosato().stock = "290.000";
    const { usuario } = abrir("dueno", "/cobertura?lote=lo-1");
    await usuario.selectOptions(await screen.findByLabelText("Elegí una semilla o un producto"), "pr-1");
    expect(screen.getByText(/El stock figura en -10\sl/)).toBeInTheDocument();
    expect(resultado().getByText("0 de 120 ha")).toBeInTheDocument();
  });

  it("una semilla se puede calcular en bolsas, en kilos o en semillas por ha", async () => {
    estadoSimulada().productos.push({
      id: "pr-soja", catalogo_id: null, nombre: "Soja DM 46i20", categoria: "semilla", unidad: "bolsa", cultivo_id: "cu-1", kg_por_bolsa: "40.00", semillas_por_bolsa: null, precio: null, stock: "120.000",
    });
    const { usuario } = abrir("dueno", "/cobertura");
    await usuario.type(await screen.findByLabelText("Hectáreas"), "110");
    await usuario.selectOptions(screen.getByLabelText("Elegí una semilla o un producto"), "pr-soja");
    const soja = within(screen.getByRole("group", { name: "Soja DM 46i20" }));
    // Las semillas por bolsa no se saben: esa manera no se ofrece.
    expect(within(soja.getByRole("group")).getAllByRole("button").map((b) => b.textContent)).toEqual(["bolsas/ha", "kg/ha"]);
    await usuario.click(soja.getByRole("button", { name: "kg/ha" }));
    await usuario.type(soja.getAllByRole("textbox")[1], "60");
    expect(resultado().getByText("80 de 110 ha")).toBeInTheDocument();
    expect(resultado().getByText(/Faltan 45\sbolsas/)).toBeInTheDocument();
  });

  it("es una cuenta: no manda nada a guardar", async () => {
    const escrituras: string[] = [];
    servidor.events.on("request:start", ({ request }) => { if (request.method !== "GET") escrituras.push(request.url); });
    const { usuario } = abrir("dueno", "/cobertura?lote=lo-1");
    await usuario.selectOptions(await screen.findByLabelText("Elegí una semilla o un producto"), "pr-1");
    await resultado().findByText("Alcanza para todo");
    expect(escrituras).toEqual([]);
    expect(glifosato().stock).toBe("800.000");
  });
});
