// Los dibujos del rediseño del 24/12/2026, tal cual los de la maqueta elegida: las silobolsas, la pulverizadora
// y el paisaje de Inicio en la compu. Son decorativos: lo que dicen va siempre escrito al lado.
import { useId } from "react";

const DIBUJOS = {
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
    <svg className={className} viewBox={`0 0 ${ancho} ${alto}`} aria-hidden="true" focusable="false" data-dibujo={nombre}>
      {formas.map(([color, trazo], i) => <path key={i} fill={color} d={trazo} />)}
    </svg>
  );
}

/** El paisaje, a la derecha del encabezado de Inicio en la compu y de fondo al entrar: galpón, silos y el sol sobre el sembrado. */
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
