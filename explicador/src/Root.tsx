import React from "react";
import { CalculateMetadataFunction, Composition } from "remotion";
import { Explicador, ExplicadorProps } from "./Explicador";

const FPS = 30;

// Datos de ejemplo para abrir el proyecto en Remotion Studio; el bot manda los reales con --props
const ejemplo: ExplicadorProps = {
  voz: null,
  fotos: [],
  palabras: [],
  escenas: [{ tipo: "pregunta", ini: 0, fin: 3, titulo: "¿QUÉ PASÓ?" }],
  claves: [],
  categoria: "NACIONALES",
  musica: true,
  duracion: 4,
};

const calcular: CalculateMetadataFunction<ExplicadorProps> = ({ props }) => {
  const ultima = props.palabras.length ? props.palabras[props.palabras.length - 1].fin : 0;
  const segundos = Math.max(props.duracion || 0, ultima + 1.5, 4);
  return { durationInFrames: Math.ceil(segundos * FPS) };
};

export const RemotionRoot: React.FC = () => (
  <Composition
    id="Explicador"
    component={Explicador}
    durationInFrames={FPS * 60}
    fps={FPS}
    width={1080}
    height={1920}
    defaultProps={ejemplo}
    calculateMetadata={calcular}
  />
);
