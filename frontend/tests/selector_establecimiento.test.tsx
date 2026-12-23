// Selector de establecimiento en Inicio (RF-28): solo a quien tiene más de uno, en el nombre. Al elegir otro, el
// panel pasa a ese con su rol, y lo que tenía del anterior se descarta (RNF-16).
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { abrir } from "./abrir";

/** El nombre del establecimiento en el título de Inicio (va partido: la última palabra lleva la flecha). */
const nombreEn = (texto: string) => async () => {
  const el = await screen.findByRole("heading", { level: 1 });
  await waitFor(() => expect(el.querySelector(".inicio__establecimiento")).toHaveTextContent(new RegExp(`^${texto}$`)));
  return el.querySelector<HTMLElement>(".inicio__establecimiento")!;
};

describe("Selector de establecimiento", () => {
  it("con un solo establecimiento, el nombre es solo texto: no hay nada para tocar", async () => {
    abrir("dueno", "/inicio");
    const titulo = await screen.findByRole("heading", { level: 1, name: "La Esperanza HOY" });
    expect(within(titulo).queryByRole("button")).not.toBeInTheDocument();
  });

  it("con varios, el nombre se toca y abre la lista con el actual marcado y el rol de cada uno", async () => {
    const { usuario } = abrir("varios", "/inicio");
    const titulo = await screen.findByRole("heading", { level: 1 });
    // El nombre queda como texto, igual que con uno solo; el botón es la flecha.
    await waitFor(() => expect(titulo.querySelector(".inicio__establecimiento")).toHaveTextContent(/^La Esperanza$/));
    await usuario.click(within(titulo).getByRole("button", { name: "Cambiar de establecimiento" }));
    const lista = within(screen.getByRole("dialog", { name: "Establecimiento" }));
    const actual = lista.getByRole("button", { name: /La Esperanza/ });
    expect(actual).toHaveAttribute("aria-current", "true");
    expect(actual).toHaveTextContent("Dueño · el actual");
    expect(lista.getByRole("button", { name: /El Ombú/ })).toHaveTextContent("Encargado");
    expect(lista.getByText(/por audio va al que elijas/)).toBeInTheDocument();
  });

  it("la lista va fuera del título de Inicio: si no, hereda su letra ancha y las opciones se ven estiradas", async () => {
    const { usuario } = abrir("varios", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar de establecimiento" }));
    expect(screen.getByRole("dialog", { name: "Establecimiento" }).closest("h1")).toBeNull();
  });

  it("al elegir otro, Inicio pasa a ese y con el rol de ese (encargado: sin costos)", async () => {
    const { usuario, consultas } = abrir("varios", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar de establecimiento" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: /El Ombú/ }));
    await nombreEn("El Ombú")();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    const yo = consultas.getQueryData<{ rol: string; visibilidad: string }>(["yo"]);
    expect([yo?.rol, yo?.visibilidad]).toEqual(["encargado", "sin_costos"]);
  });

  it("al elegir otro, se descarta lo guardado del anterior y lo que está a la vista se vuelve a pedir", async () => {
    const { usuario, consultas } = abrir("varios", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar de establecimiento" }));
    await waitFor(() => expect(consultas.getQueryCache().findAll({ queryKey: ["campos"] }).some((q) => q.state.data)).toBe(true));
    // Una consulta que no está en pantalla (de otra pestaña) no tiene que sobrevivir al cambio.
    consultas.setQueryData(["de-otra-pantalla"], "dato del anterior");
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: /El Ombú/ }));
    await nombreEn("El Ombú")();
    expect(consultas.getQueryData(["de-otra-pantalla"])).toBeUndefined();
    await waitFor(() => expect(consultas.getQueryCache().findAll({ queryKey: ["campos"] }).some((q) => q.state.data)).toBe(true));
  });

  it("tocar el actual cierra la lista sin cambiar nada", async () => {
    const { usuario } = abrir("varios", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar de establecimiento" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: /La Esperanza/ }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await nombreEn("La Esperanza")();
  });

  it("tocar el nombre también abre la lista", async () => {
    const { usuario } = abrir("varios", "/inicio");
    await usuario.click(await nombreEn("La Esperanza")());
    expect(screen.getByRole("dialog", { name: "Establecimiento" })).toBeInTheDocument();
  });

  it("Volver cierra la lista", async () => {
    const { usuario } = abrir("varios", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar de establecimiento" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Volver" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("la simulada no deja pasar a un establecimiento ajeno, como el backend", async () => {
    const r = await fetch("http://localhost/api/yo/establecimiento", {
      method: "POST", headers: { Authorization: "Bearer sim-varios", "Content-Type": "application/json" },
      body: JSON.stringify({ establecimiento_id: "est-ajeno" }),
    });
    expect(r.status).toBe(404);
    expect((await r.json()).error).toBe("no_existe");
    const yo = await (await fetch("http://localhost/api/yo", { headers: { Authorization: "Bearer sim-varios" } })).json();
    expect(yo.establecimiento.nombre).toBe("La Esperanza");
  });
});
