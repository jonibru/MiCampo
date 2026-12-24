// Los dibujos del rediseño del 24/12/2026, tal cual los de la maqueta elegida: el campo de Inicio, el camión de gasoil,
// las silobolsas, la pulverizadora y el paisaje de los encabezados. Son decorativos: lo que dicen va siempre escrito al lado.
import { useId } from "react";

const DIBUJOS = {
  campo: { ancho: 390, alto: 105, formas: [
    ["#123c2d", "M0 0H390V105H0Z"],
    ["#194b38", "M167 105Q257 0 390 0V105Z"],
    ["#275942", "M195 105Q336 17 390 24V105Z"],
    ["#ffdb63", "M291 59a27 27 0 1 1 54 0a27 27 0 1 1-54 0"],
    ["#8eac88", "M330 17q6-4 13-4q7-7 15 1q4 0 9 3z"],
    ["#668660", "M89 105Q240 50 315 64Q352 73 390 48V105Z"],
    ["#87a965", "M142 105Q251 60 390 59V105Z"],
    ["#0f3929", "M243 69V54l10-6 10 6v15z M266 67V41l8-5 8 5v26z M284 67V48l7-4 7 4v19z M354 63q-4-31 1-32q6 3 3 32z M363 63q-5-40 2-39q5 1 2 39z M372 62q-4-29 2-29q5 0 2 29z"],
    ["#ffdc7a", "M267 41h15v2h-15z M285 48h13v2h-13z M243 54l10-6 10 6v2l-10-6-10 6z M269 44h1v17h-1z"],
    ["#d5a447", "M140 105Q235 48 390 78V105Z"],
    ["#edc35e", "M147 105Q230 56 335 75Q233 67 177 105Z M211 105Q261 70 350 78Q270 77 245 105z"],
    ["#34754f", "M226 105Q294 58 390 63V105Z"],
    ["#a3be69", "M244 105Q310 60 390 65Q311 63 255 105z M276 105Q324 67 390 69Q330 69 290 105Z M314 105Q348 73 390 74Q359 76 333 105Z M359 105Q370 83 390 82Q376 89 377 105Z"],
    ["#1f573d", "M0 75Q129 45 285 105H0Z"],
    ["#497b40", "M0 89Q121 56 255 105H230Q102 63 0 95Z M65 105Q119 68 226 105H200Q125 80 99 105Z"],
    ["#103a2c", "M0 105V61Q102 62 188 105Z"],
    ["#265c3a", "M0 105V89Q92 76 144 105Z"],
  ] },
  camion: { ancho: 96, alto: 62, formas: [
    ["#dbe5d5", "M3 52Q46 48 94 52Q50 58 3 52Z"],
    ["#143f30", "M12 35H90V46H12Z M16 12H28V16H16Z M45 12H54V16H45Z"],
    ["#25583d", "M5 27Q5 15 14 15H56Q65 15 65 27V36Q65 41 57 41H12Q5 41 5 35Z"],
    ["#48865a", "M9 20Q10 17 16 17H56Q61 17 62 20V31H8Z"],
    ["#efb93f", "M5 29H65V34H5Z"],
    ["#bcd19f", "M18 15H20V41H18Z M49 15H51V41H49Z"],
    ["#efac31", "M67 20H80L90 34H93V44H67Z"],
    ["#ffd56a", "M67 20H80L90 34H67Z"],
    ["#153c32", "M72 23H79L85 32H72Z M87 38H93V41H87Z M66 43H94V46H66Z"],
    ["#142f28", "M12 46a7 7 0 1 1 14 0a7 7 0 1 1-14 0M29 46a7 7 0 1 1 14 0a7 7 0 1 1-14 0M69 46a7 7 0 1 1 14 0a7 7 0 1 1-14 0"],
    ["#b9ccae", "M16 46a3 3 0 1 1 6 0a3 3 0 1 1-6 0M33 46a3 3 0 1 1 6 0a3 3 0 1 1-6 0M73 46a3 3 0 1 1 6 0a3 3 0 1 1-6 0"],
  ] },
  silobolsas: { ancho: 96, alto: 62, formas: [
    ["#ffcf5e", "M56 20a12 12 0 1 1 24 0a12 12 0 1 1-24 0"],
    ["#84aa65", "M2 41Q33 8 93 38V49H2Z"],
    ["#255138", "M3 47Q50 25 94 31V51H3Z M77 32q-4-21 1-22q5 0 2 22zM83 32q0-15 3-16q3 1 2 17Z"],
    ["#adbfb1", "M10 35Q12 23 25 23H67Q75 23 76 35Z"],
    ["#f7f6df", "M12 32Q15 23 25 23H67Q72 23 74 31Z"],
    ["#b0bfae", "M2 48Q6 32 21 32H65Q75 32 83 47L88 51H8Z"],
    ["#fffcf1", "M4 45Q9 32 21 32H64Q71 32 74 38Q66 36 62 46Z"],
    ["#d9dfcf", "M65 48Q68 35 76 39L85 49Z"],
    ["#748977", "M22 32Q16 35 16 46H18Q18 36 22 32M44 32Q40 36 40 46H42Q42 36 44 32M64 32Q57 36 57 47H59Q59 35 64 32"],
    ["#d4ac53", "M0 49H96V53H0Z"],
  ] },
  pulverizadora: { ancho: 104, alto: 64, formas: [
    ["#e8d59b", "M4 56Q45 51 100 56Q65 61 4 56Z"],
    ["#284a37", "M7 35H100V39H7Z M8 26H45V29H8Z M6 26H9V38H6Z M36 27H39V37H36Z M9 27L23 37H19L8 30Z M20 37L36 27V30L24 38Z"],
    ["#396c40", "M34 21H68V40H34Z M70 9H85L93 34H70Z"],
    ["#f7bc36", "M34 18H63Q66 18 66 22V30H30V22Q30 18 34 18Z M69 9H86V13H69Z M62 32H98V40H62Z"],
    ["#12392f", "M70 14H84L88 28H70Z M47 5H49V18H47Z M45 4H50V6H45Z"],
    ["#97c9aa", "M73 16H77V25H73Z M79 16H83L86 25H79Z"],
    ["#1a3029", "M28 44a12 12 0 1 1 24 0a12 12 0 1 1-24 0M73 44a12 12 0 1 1 24 0a12 12 0 1 1-24 0"],
    ["#efb535", "M34 44a6 6 0 1 1 12 0a6 6 0 1 1-12 0M79 44a6 6 0 1 1 12 0a6 6 0 1 1-12 0"],
    ["#254134", "M38 44a2 2 0 1 1 4 0a2 2 0 1 1-4 0M83 44a2 2 0 1 1 4 0a2 2 0 1 1-4 0"],
    ["#407587", "M8 41L6 47H10Z M16 41L14 47H18Z M24 41L22 47H26Z"],
  ] },
} as const;

export type NombreDibujo = keyof typeof DIBUJOS;

export function Dibujo({ nombre, className = "dibujo" }: { nombre: NombreDibujo; className?: string }) {
  const { ancho, alto, formas } = DIBUJOS[nombre];
  return (
    <svg className={className} viewBox={`0 0 ${ancho} ${alto}`} preserveAspectRatio={nombre === "campo" ? "none" : "xMidYMid meet"}
      aria-hidden="true" focusable="false" data-dibujo={nombre}>
      {formas.map(([color, trazo], i) => <path key={i} fill={color} d={trazo} />)}
    </svg>
  );
}

/** El paisaje a la derecha de cada encabezado: galpón, silos y el sol sobre el sembrado. */
export function Paisaje() {
  // Id propio para el degradé: puede haber dos a la vez mientras se cambia de pantalla.
  const cielo = `cielo-${useId().replace(/:/g, "")}`;
  return (
    <svg className="paisaje" viewBox="0 0 460 165" preserveAspectRatio="xMaxYMid slice" aria-hidden="true" focusable="false">
      <defs><linearGradient id={cielo}><stop stopColor="#133b2b" /><stop offset="1" stopColor="#337058" /></linearGradient></defs>
      <path fill={`url(#${cielo})`} d="M0 0h460v165H0z" />
      <circle cx="328" cy="79" r="50" fill="#ffda68" />
      <g fill="#b9d1ab" opacity=".58"><path d="M130 52q12-11 30-7q15-24 40 0q13-5 24 7zM350 34q6-9 19-8q18-19 33 1q18 0 22 7Z" /></g>
      <path fill="#759e65" d="M0 118Q198 46 318 95Q395 110 460 62V165H0Z" />
      <g fill="#163f31">
        <path d="M110 112V82l25-14 25 14v30Z" />
        <path d="M168 107V61l14-8 14 8v46Z M202 100V70l11-8 11 8v30Z" />
        <ellipse cx="397" cy="73" rx="9" ry="28" />
        <ellipse cx="418" cy="66" rx="8" ry="33" />
        <ellipse cx="434" cy="80" rx="7" ry="21" />
      </g>
      <path d="M168 62h28m6 10h22M175 66v36m32-29v21M111 82l24-14 25 14" stroke="#f1c575" fill="none" strokeWidth="2" />
      <path fill="#e1ae49" d="M0 155Q195 56 460 98V165H0Z" />
      <path fill="#174630" d="M0 107q193-41 460 49v9H0Z" />
      <path fill="#3c8050" d="M175 165Q298 84 460 88V165Z" />
      <path fill="none" stroke="#9fbc69" strokeWidth="5" d="M206 170Q315 93 460 91M265 169Q356 104 465 96M330 167Q391 117 462 104M388 169Q421 132 464 117" />
      <path fill="#133b2b" d="M0 0Q26 122 196 165H0Z" />
    </svg>
  );
}
