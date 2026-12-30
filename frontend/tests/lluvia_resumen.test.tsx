// Lo que se mira de la lluvia (RF-35, pedido del 24/12/2026): los totales, por mes, desde la siembra y por zona.
// Simulada: 25 mm el 2/12, 12,5 el 27/11 y 40 el 13/11.
import { screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { siembra, sojaEnElLote2 } from "./datos";
import { HOY } from "./preparar";

it("los números: últimos 30 días, la última y lo que va del mes", async () => {
  abrir("encargado", "/lluvias");
  const numeros = await screen.findByLabelText("La lluvia en números");
  expect([...numeros.querySelectorAll("dt")].map((d) => `${d.textContent}: ${d.nextElementSibling!.textContent}`))
    .toEqual(["Últimos 30 días: 77,5 mm", "La última, ayer: 25 mm", "En diciembre: 25 mm"]);
});

it("por mes: los últimos cuatro, también los que no tuvieron lluvia", async () => {
  abrir("dueno", "/lluvias");
  const meses = within(await screen.findByRole("region", { name: "Lluvia por mes" }));
  expect((await meses.findAllByRole("listitem")).map((x) => x.textContent)).toEqual(["0sep", "0oct", "52,5nov", "25dic"]);
});

describe("desde la siembra", () => {
  it("sin ninguna siembra no aparece", async () => {
    abrir("dueno", "/lluvias");
    await screen.findByLabelText("La lluvia en números");
    expect(screen.queryByRole("region", { name: "Desde la siembra" })).not.toBeInTheDocument();
  });

  const bloque = async () => within(await screen.findByRole("region", { name: "Desde la siembra" }));

  it("cuenta desde la primera siembra, y se puede elegir la resiembra u otra fecha", async () => {
    siembra("lo-1", "2026-11-27", "120.00");
    siembra("lo-1", "2026-12-01", "30.00", { resiembra: true });
    const { usuario } = abrir("encargado", "/lluvias");
    const s = await bloque();
    // El día de la siembra cuenta.
    expect(s.getByRole("status")).toHaveTextContent("37,5 mm desde el vie 27/11");
    expect(s.getByRole("status")).toHaveTextContent("mié 2/12, 25 mm · vie 27/11, 12,5 mm");
    const desde = s.getByLabelText("Contar desde");
    expect(within(desde).getAllByRole("option").map((o) => o.textContent)).toEqual(["Primera siembra del vie 27/11", "Resiembra del mar 1/12", "Otra fecha"]);
    await usuario.selectOptions(desde, "Resiembra del mar 1/12");
    expect(s.getByRole("status")).toHaveTextContent("25 mm desde el mar 1/12");
    await usuario.selectOptions(desde, "Otra fecha");
    await usuario.clear(s.getByLabelText("Desde qué día"));
    expect(s.getByRole("status")).toHaveTextContent("Elegí desde qué día contar.");
    await usuario.type(s.getByLabelText("Desde qué día"), "2026-11-10");
    expect(s.getByRole("status")).toHaveTextContent("77,5 mm desde el mar 10/11");
  });

  it("al cambiar de lote vuelve a la primera siembra de ese", async () => {
    siembra("lo-1", "2026-11-27", "120.00");
    siembra("lo-1", "2026-12-01", "30.00", { resiembra: true });
    sojaEnElLote2();
    const { usuario } = abrir("dueno", "/lluvias");
    const s = await bloque();
    await usuario.selectOptions(s.getByLabelText("Contar desde"), "Resiembra del mar 1/12");
    await usuario.selectOptions(s.getByLabelText("Lote"), "Lote 2 (La Loma)");
    expect(s.getByRole("status")).toHaveTextContent("37,5 mm desde el vie 20/11");
  });

  it("sin nada cargado lo dice, y 0 mm es solo si alguien cargó un cero", async () => {
    siembra("lo-1", HOY, "120.00");
    const { unmount } = abrir("dueno", "/lluvias");
    expect((await bloque()).getByRole("status")).toHaveTextContent(/^Sin lluvias cargadas desde el jue 3\/12$/);
    unmount();
    const lote = abrir("dueno", "/lotes/lo-1");
    const numeros = await screen.findByRole("group", { name: "El lote en números" });
    await waitFor(() => expect(numeros).toHaveTextContent("Sin lluvias cargadas desde el jue 3/12"));
    lote.unmount();
    estadoSimulada().lluvias.push({ id: "ll-cero", punto_id: null, fecha: HOY, decimos: 0, origen: "panel", creado_por: "u-dueno", creado_en: `${HOY}T20:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null });
    abrir("dueno", "/lluvias");
    expect((await bloque()).getByRole("status")).toHaveTextContent(/^0 mm desde el jue 3\/12$/);
  });
});

describe("comparar zonas", () => {
  const medir = (id: string, punto_id: string, fecha: string, decimos: number) => estadoSimulada().lluvias.push({
    id, punto_id, fecha, decimos, origen: "panel", creado_por: "u-dueno", creado_en: `${fecha}T20:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null });

  beforeEach(() => {
    estadoSimulada().puntos.push({ id: "pu-1", nombre: "La casa", archivado: false }, { id: "pu-2", nombre: "El Bajo", archivado: false });
  });

  it("dice cuánto más llovió, qué mediciones faltan y cuánto se cargó como general", async () => {
    medir("m1", "pu-1", "2026-11-30", 200);
    medir("m2", "pu-2", "2026-11-30", 90);
    medir("m3", "pu-1", HOY, 50);
    abrir("dueno", "/lluvias");
    const zonas = await screen.findByRole("region", { name: "Comparar zonas" });
    expect(within(zonas).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["La casa25 mm", "El Bajo9 mm"]);
    expect(zonas).toHaveTextContent("16 mm más en La casa que en El Bajo.");
    // Que falte no quiere decir que no llovió: se avisa, no se supone.
    expect(zonas).toHaveTextContent("En El Bajo no hay medición del jue 3/12.");
    expect(zonas).toHaveTextContent("Aparte cargaste 77,5 mm como lluvia general, que vale para todas.");
  });

  it("sin mediciones lo dice; con una sola zona no aparece", async () => {
    const { unmount } = abrir("dueno", "/lluvias");
    expect(await screen.findByText("No hay mediciones por zona en esos días.")).toBeInTheDocument();
    unmount();
    estadoSimulada().puntos.pop();
    abrir("dueno", "/lluvias");
    await screen.findByLabelText("La lluvia en números");
    expect(screen.queryByRole("region", { name: "Comparar zonas" })).not.toBeInTheDocument();
  });

  it("distingue 0 mm medidos de una zona sin registros", async () => {
    medir("m1", "pu-1", HOY, 0);
    abrir("dueno", "/lluvias");
    const zonas = await screen.findByRole("region", { name: "Comparar zonas" });
    expect(within(zonas).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["La casa0 mm", "El BajoSin registros"]);
    expect(zonas).not.toHaveTextContent("tienen el mismo total");
  });
});
