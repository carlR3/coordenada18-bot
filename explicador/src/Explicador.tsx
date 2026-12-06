import React from "react";
import { loadFont } from "@remotion/fonts";
import { Audio } from "@remotion/media";
import {
  AbsoluteFill,
  Easing,
  Img,
  interpolate,
  OffthreadVideo,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import mapa from "./mapa_rd.json";

loadFont({ family: "Montserrat", url: staticFile("fonts/Montserrat.ttf"), weight: "100 900" });
loadFont({ family: "Anton", url: staticFile("fonts/Anton.woff2"), weight: "400" });

// Colores de Coordenada 18
const NAVY = "rgb(10, 16, 42)";
const NAVY_2 = "rgb(22, 34, 84)";
const AMARILLO = "rgb(245, 196, 48)";
const ROJO = "rgb(196, 28, 36)";
const VERDE = "rgb(18, 112, 62)";
const AZUL = "rgb(34, 92, 204)";
const BLANCO = "#ffffff";
const LETRA = "Montserrat, sans-serif";
const GRANDE = "Anton, Impact, sans-serif";

const ZONA = 1470; // alto de la zona de escenas; abajo van los subtítulos

export type Foto = { src: string; fx: number; fy: number };
export type Palabra = { t: string; ini: number; fin: number };
export type Etiqueta = { texto: string; color?: string };
export type Fila = { etiqueta: string; valor: string };
export type Escena = {
  tipo: string;
  ini: number;
  fin: number;
  titulo?: string;
  antes?: string;
  despues?: string;
  tarjeta?: { etiqueta?: string; texto?: string } | null;
  numero?: string;
  arriba?: string;
  abajo?: string;
  etiquetas?: Etiqueta[];
  filas?: Fila[];
  lugares?: { nombre: string; x: number; y: number }[];
  redes?: string[];
  foto?: number;
  fuente?: string;
  video?: string;
  video_ini?: number;
  video_fx?: number;
};
export type ExplicadorProps = {
  voz: string | null;
  fotos: Foto[];
  palabras: Palabra[];
  escenas: Escena[];
  claves: string[];
  categoria: string;
  musica: boolean;
  duracion: number;
};

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

const colorDe = (c?: string) =>
  c === "verde" ? VERDE : c === "amarillo" ? AMARILLO : c === "azul" ? AZUL : c === "gris" ? "rgb(70,76,96)" : ROJO;

// ------------------------------------------------------------------ piezas comunes

const FotoFondo: React.FC<{ foto?: Foto; largo: number; oscuro?: number; modo?: number }> = ({
  foto,
  largo,
  oscuro = 0.5,
  modo = 0,
}) => {
  const frame = useCurrentFrame();
  if (!foto) {
    return <AbsoluteFill style={{ background: `radial-gradient(circle at 50% 30%, ${NAVY_2}, ${NAVY} 70%)` }} />;
  }
  const p = interpolate(frame, [0, Math.max(1, largo)], [0, 1], clamp);
  const escala = modo % 2 === 0 ? interpolate(p, [0, 1], [1.05, 1.17]) : interpolate(p, [0, 1], [1.17, 1.05]);
  const dx = modo % 3 === 2 ? interpolate(p, [0, 1], [-2.5, 2.5]) : 0;
  const pos = `${(foto.fx * 100).toFixed(1)}% ${(foto.fy * 100).toFixed(1)}%`;
  return (
    <AbsoluteFill style={{ overflow: "hidden", backgroundColor: NAVY }}>
      <Img
        src={staticFile(foto.src)}
        style={{
          position: "absolute",
          width: "100%",
          height: ZONA + 120,
          objectFit: "cover",
          objectPosition: pos,
          transformOrigin: pos,
          scale: String(escala),
          translate: `${dx}% 0%`,
          filter: "saturate(1.1) contrast(1.05)",
        }}
      />
      <AbsoluteFill
        style={{
          background: `linear-gradient(to bottom, rgba(6,10,28,${Math.min(0.92, oscuro + 0.3)}) 0%, rgba(6,10,28,${oscuro}) 28%, rgba(6,10,28,${oscuro * 0.55}) 48%, rgba(6,10,28,${oscuro * 0.7}) 62%, rgba(6,10,28,0.92) ${Math.round((ZONA / 1920) * 100)}%, rgba(0,0,0,1) 100%)`,
        }}
      />
    </AbsoluteFill>
  );
};

function partir(texto: string, maximo: number): string[] {
  const out: string[] = [];
  let actual = "";
  for (const w of texto.split(/\s+/).filter(Boolean)) {
    if (actual && (actual + " " + w).length > maximo) {
      out.push(actual);
      actual = w;
    } else {
      actual = actual ? actual + " " + w : w;
    }
  }
  if (actual) out.push(actual);
  return out;
}

const Titulo: React.FC<{ texto: string; color?: string; top?: number; tam?: number }> = ({
  texto,
  color = AMARILLO,
  top = 230,
  tam,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const entra = spring({ frame, fps, config: { damping: 13, stiffness: 190, mass: 0.7 } });
  const limpio = (texto || "").toUpperCase().trim();
  const t = tam || (limpio.length <= 12 ? 170 : limpio.length <= 24 ? 140 : limpio.length <= 40 ? 116 : 96);
  const lineas = partir(limpio, t >= 160 ? 10 : t >= 140 ? 13 : t >= 116 ? 16 : 20).slice(0, 4);
  return (
    <div
      style={{
        position: "absolute",
        left: 50,
        right: 50,
        top,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        scale: String(interpolate(entra, [0, 1], [1.25, 1])),
        opacity: interpolate(frame, [0, 4], [0, 1], clamp),
      }}
    >
      {lineas.map((l, i) => (
        <div
          key={i}
          style={{
            fontFamily: GRANDE,
            fontSize: t,
            lineHeight: 1.02,
            color,
            textAlign: "center",
            letterSpacing: 1,
            textShadow: "0 6px 26px rgba(0,0,0,0.85), 0 2px 4px rgba(0,0,0,0.9)",
          }}
        >
          {l}
        </div>
      ))}
    </div>
  );
};

const Linea: React.FC<{ texto?: string; top: number; color?: string; tam?: number; demora?: number }> = ({
  texto,
  top,
  color = BLANCO,
  tam = 58,
  demora = 0,
}) => {
  const frame = useCurrentFrame();
  if (!texto) return null;
  return (
    <div
      style={{
        position: "absolute",
        left: 60,
        right: 60,
        top,
        textAlign: "center",
        fontFamily: GRANDE,
        fontSize: tam,
        lineHeight: 1.05,
        color,
        textTransform: "uppercase",
        opacity: interpolate(frame, [demora, demora + 5], [0, 1], clamp),
        translate: `0px ${interpolate(frame, [demora, demora + 7], [24, 0], clamp)}px`,
        textShadow: "0 4px 18px rgba(0,0,0,0.85)",
      }}
    >
      {texto}
    </div>
  );
};

const Tarjeta: React.FC<{ etiqueta?: string; texto?: string; top?: number }> = ({ etiqueta, texto, top = 1150 }) => {
  const frame = useCurrentFrame();
  if (!texto) return null;
  return (
    <div
      style={{
        position: "absolute",
        left: 40,
        right: 40,
        top,
        backgroundColor: "rgba(10,16,42,0.88)",
        borderTop: `5px solid ${AMARILLO}`,
        padding: "16px 28px 20px",
        opacity: interpolate(frame, [4, 10], [0, 1], clamp),
        translate: `${interpolate(frame, [4, 12], [-80, 0], { ...clamp, easing: Easing.out(Easing.cubic) })}px 0px`,
      }}
    >
      {etiqueta ? (
        <div style={{ fontFamily: LETRA, fontWeight: 900, fontSize: 32, color: AMARILLO, letterSpacing: 2, textTransform: "uppercase" }}>
          {etiqueta}
        </div>
      ) : null}
      <div style={{ fontFamily: LETRA, fontWeight: 800, fontSize: 48, color: BLANCO, marginTop: 6, lineHeight: 1.15 }}>{texto}</div>
    </div>
  );
};

// ------------------------------------------------------------------ escenas

type PropsEscena = { e: Escena; largo: number; fotos: Foto[]; n: number };

const fotoDe = (e: Escena, fotos: Foto[], n: number) =>
  fotos.length ? fotos[(e.foto !== undefined && e.foto !== null ? e.foto : n) % fotos.length] : undefined;

const EscenaFoto: React.FC<PropsEscena> = ({ e, largo, fotos, n }) => (
  <AbsoluteFill>
    <FotoFondo foto={fotoDe(e, fotos, n)} largo={largo} oscuro={e.titulo ? 0.3 : 0.1} modo={n} />
    <Linea texto={e.antes} top={150} tam={56} />
    {e.titulo ? <Titulo texto={e.titulo} top={e.antes ? 225 : 190} /> : null}
    <Linea texto={e.despues} top={700} tam={56} color={BLANCO} demora={6} />
    {e.tarjeta ? <Tarjeta etiqueta={e.tarjeta.etiqueta} texto={e.tarjeta.texto} /> : null}
  </AbsoluteFill>
);

const EscenaNumero: React.FC<PropsEscena> = ({ e, largo, fotos, n }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const crudo = String(e.numero || "");
  const m = crudo.match(/^([^\d]*)([\d.,]+)(.*)$/);
  let mostrar = crudo;
  if (m) {
    const valor = parseFloat(m[2].replace(/,/g, ""));
    if (!isNaN(valor) && !/\.\d/.test(m[2].replace(/,/g, ""))) {
      const p = interpolate(frame, [0, Math.min(largo * 0.5, fps * 1.1)], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
      const v = Math.round(valor * p);
      mostrar = m[1] + v.toLocaleString("en-US") + m[3];
    }
  }
  const t = mostrar.length <= 4 ? 330 : mostrar.length <= 7 ? 250 : 180;
  return (
    <AbsoluteFill>
      <FotoFondo foto={fotoDe(e, fotos, n)} largo={largo} oscuro={0.55} modo={n} />
      <Linea texto={e.arriba} top={400} tam={70} color={AMARILLO} />
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: 470,
          textAlign: "center",
          fontFamily: GRANDE,
          fontSize: t,
          color: BLANCO,
          lineHeight: 1.05,
          textShadow: "0 10px 40px rgba(0,0,0,0.8)",
          scale: String(spring({ frame, fps, config: { damping: 12, stiffness: 170 } })),
        }}
      >
        {mostrar}
      </div>
      <Linea texto={e.abajo} top={490 + t * 1.05} tam={74} color={AMARILLO} demora={4} />
      {e.tarjeta ? <Tarjeta etiqueta={e.tarjeta.etiqueta} texto={e.tarjeta.texto} /> : null}
    </AbsoluteFill>
  );
};

const EscenaEtiquetas: React.FC<PropsEscena> = ({ e, largo, fotos, n }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const lista = (e.etiquetas || []).slice(0, 4);
  const paso = Math.max(6, Math.min(fps * 0.9, largo / (lista.length + 1)));
  const inicio = ZONA - 150 - (lista.length - 1) * 175;
  return (
    <AbsoluteFill>
      <FotoFondo foto={fotos.length ? fotoDe(e, fotos, n) : undefined} largo={largo} oscuro={0.3} modo={n} />
      {e.titulo ? <Titulo texto={e.titulo} top={200} /> : null}
      {lista.map((et, i) => {
        const f0 = Math.round(i * paso);
        const entra = spring({ frame: frame - f0, fps, config: { damping: 14, stiffness: 200 } });
        const texto = (et.texto || "").toUpperCase();
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: 90,
              right: 90,
              top: inicio + i * 175,
              backgroundColor: colorDe(et.color),
              border: `4px solid rgba(255,255,255,0.35)`,
              borderRadius: 14,
              padding: "20px 24px",
              textAlign: "center",
              fontFamily: GRANDE,
              fontSize: texto.length > 22 ? 64 : 84,
              lineHeight: 1.05,
              color: et.color === "amarillo" ? NAVY : BLANCO,
              boxShadow: "0 14px 40px rgba(0,0,0,0.55)",
              opacity: frame >= f0 ? 1 : 0,
              translate: `${interpolate(entra, [0, 1], [-1150, 0])}px 0px`,
            }}
          >
            {texto}
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

const EscenaPregunta: React.FC<PropsEscena> = ({ e, largo, fotos, n }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const golpe = spring({ frame, fps, config: { damping: 9, stiffness: 240, mass: 0.6 } });
  const titulo = e.titulo || "";
  return (
    <AbsoluteFill>
      <FotoFondo foto={fotos.length ? fotoDe(e, fotos, n) : undefined} largo={largo} oscuro={0.7} modo={n} />
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: 120,
          textAlign: "center",
          fontFamily: GRANDE,
          fontSize: 1150,
          lineHeight: 1,
          color: "rgba(245,190,30,0.10)",
          rotate: `${interpolate(frame, [0, Math.max(1, largo)], [-8, 4], clamp)}deg`,
          scale: String(interpolate(golpe, [0, 1], [0.6, 1])),
        }}
      >
        ?
      </div>
      <Titulo texto={titulo} top={490} tam={titulo.length <= 14 ? 190 : titulo.length <= 24 ? 150 : 118} />
      <div
        style={{
          position: "absolute",
          left: 330,
          right: 330,
          top: 1080,
          height: 12,
          borderRadius: 6,
          backgroundColor: ROJO,
          scale: `${interpolate(frame, [3, 12], [0, 1], clamp)} 1`,
        }}
      />
    </AbsoluteFill>
  );
};

const EscenaTabla: React.FC<PropsEscena> = ({ e, largo }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const filas = (e.filas || []).slice(0, 5);
  const paso = Math.max(6, Math.min(fps * 1.2, largo / (filas.length + 1)));
  return (
    <AbsoluteFill>
      <FotoFondo largo={1} />
      {e.titulo ? <Titulo texto={e.titulo} top={170} tam={(e.titulo || "").length <= 24 ? 120 : 96} /> : null}
      {filas.map((f, i) => {
        const f0 = Math.round(i * paso);
        const visible = frame >= f0;
        const activa = visible && (i === filas.length - 1 || frame < f0 + paso * 1.5);
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: 50,
              right: 50,
              top: 520 + i * 160,
              height: 135,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "0 34px",
              borderRadius: 12,
              border: `3px solid ${visible ? AMARILLO : "rgba(255,255,255,0.15)"}`,
              backgroundColor: activa ? "rgba(140,22,28,0.85)" : "rgba(255,255,255,0.06)",
              opacity: interpolate(frame, [f0 - 2, f0 + 4], [0.35, 1], clamp),
            }}
          >
            <div style={{ fontFamily: LETRA, fontWeight: 800, fontSize: 40, color: BLANCO, textTransform: "uppercase", maxWidth: 560 }}>
              {f.etiqueta}
            </div>
            <div style={{ fontFamily: GRANDE, fontSize: 66, color: visible ? AMARILLO : "transparent", textAlign: "right" }}>
              {f.valor}
            </div>
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

const EscenaMapa: React.FC<PropsEscena> = ({ e, largo }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const lugares = (e.lugares || []).slice(0, 8);
  const esc = 1000 / mapa.ancho;
  const top = 470;
  const paso = Math.max(5, Math.min(fps * 0.7, (largo * 0.7) / Math.max(1, lugares.length)));
  return (
    <AbsoluteFill>
      <FotoFondo largo={1} />
      {e.titulo ? <Titulo texto={e.titulo} top={160} tam={(e.titulo || "").length <= 20 ? 130 : 100} /> : null}
      <svg
        width={1000}
        height={mapa.alto * esc}
        viewBox={`0 0 ${mapa.ancho} ${mapa.alto}`}
        style={{ position: "absolute", left: 40, top, opacity: interpolate(frame, [0, 6], [0, 1], clamp) }}
      >
        <path d={mapa.camino} fill={NAVY_2} stroke={AMARILLO} strokeWidth={3.5} strokeLinejoin="round" />
        {lugares.map((l, i) => {
          const f0 = Math.round(6 + i * paso);
          const p = spring({ frame: frame - f0, fps, config: { damping: 10, stiffness: 220 } });
          const onda = interpolate((frame - f0) % 30, [0, 30], [0, 1], clamp);
          if (frame < f0) return null;
          return (
            <g key={i}>
              <circle cx={l.x} cy={l.y} r={10 + 26 * onda} fill="none" stroke={ROJO} strokeWidth={3} opacity={1 - onda} />
              <circle cx={l.x} cy={l.y} r={12 * p} fill={ROJO} stroke={BLANCO} strokeWidth={3} />
            </g>
          );
        })}
      </svg>
      <div
        style={{
          position: "absolute",
          left: 40,
          right: 40,
          top: top + mapa.alto * esc + 30,
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          gap: 14,
        }}
      >
        {lugares.map((l, i) => {
          const f0 = Math.round(6 + i * paso);
          return (
            <div
              key={i}
              style={{
                backgroundColor: ROJO,
                color: BLANCO,
                fontFamily: LETRA,
                fontWeight: 900,
                fontSize: 32,
                padding: "8px 20px",
                borderRadius: 8,
                textTransform: "uppercase",
                opacity: frame >= f0 ? 1 : 0,
              }}
            >
              {l.nombre}
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

const REDES: Record<string, { corto: string; fondo: string }> = {
  instagram: { corto: "IG", fondo: "linear-gradient(135deg, #f58529, #dd2a7b 50%, #8134af)" },
  tiktok: { corto: "TT", fondo: "#111111" },
  whatsapp: { corto: "WA", fondo: "#25d366" },
  telegram: { corto: "TG", fondo: "#2aa3dc" },
  facebook: { corto: "f", fondo: "#1877f2" },
  x: { corto: "X", fondo: "#000000" },
  twitter: { corto: "X", fondo: "#000000" },
  youtube: { corto: "▶", fondo: "#ff0000" },
};

const EscenaRedes: React.FC<PropsEscena> = ({ e, largo, fotos, n }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const redes = (e.redes || []).slice(0, 6);
  const paso = Math.max(5, Math.min(fps * 0.6, largo / (redes.length + 1)));
  const tam = redes.length <= 3 ? 230 : redes.length === 4 ? 200 : 170;
  return (
    <AbsoluteFill>
      <FotoFondo foto={fotos.length ? fotoDe(e, fotos, n) : undefined} largo={largo} oscuro={0.6} modo={n} />
      {e.titulo ? <Titulo texto={e.titulo} top={230} tam={130} /> : null}
      <div
        style={{
          position: "absolute",
          left: 40,
          right: 40,
          top: e.titulo ? 560 : 450,
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          columnGap: 60,
          rowGap: 50,
        }}
      >
        {redes.map((r, i) => {
          const info = REDES[r.toLowerCase()] || { corto: r.slice(0, 2).toUpperCase(), fondo: AZUL };
          const f0 = Math.round(i * paso);
          const p = spring({ frame: frame - f0, fps, config: { damping: 15, stiffness: 220 } });
          const flota = Math.sin((frame - f0) / 9 + i) * 6;
          return (
            <div
              key={i}
              style={{
                width: tam,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 16,
                opacity: frame >= f0 ? 1 : 0,
                translate: `0px ${flota}px`,
              }}
            >
              <div
                style={{
                  width: tam,
                  height: tam,
                  borderRadius: tam * 0.24,
                  background: info.fondo,
                  border: "4px solid rgba(255,255,255,0.3)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontFamily: LETRA,
                  fontWeight: 900,
                  fontSize: tam * 0.42,
                  color: BLANCO,
                  scale: String(p),
                  boxShadow: "0 16px 40px rgba(0,0,0,0.6)",
                }}
              >
                {info.corto}
              </div>
              <div style={{ fontFamily: LETRA, fontWeight: 800, fontSize: 36, color: BLANCO, textShadow: "0 2px 8px rgba(0,0,0,0.9)" }}>{r}</div>
            </div>
          );
        })}
      </div>
      {e.tarjeta ? <Tarjeta etiqueta={e.tarjeta.etiqueta} texto={e.tarjeta.texto} top={1150} /> : null}
    </AbsoluteFill>
  );
};

const EscenaVideo: React.FC<PropsEscena> = ({ e }) => {
  const { fps } = useVideoConfig();
  if (!e.video) return <FotoFondo largo={1} />;
  return (
    <AbsoluteFill style={{ backgroundColor: "black" }}>
      <OffthreadVideo
        src={staticFile(e.video)}
        startFrom={Math.round((e.video_ini || 0) * fps)}
        muted
        style={{
          position: "absolute",
          width: "100%",
          height: ZONA + 100,
          objectFit: "cover",
          objectPosition: `${((e.video_fx ?? 0.5) * 100).toFixed(0)}% 40%`,
        }}
      />
      <AbsoluteFill style={{ background: "linear-gradient(to bottom, rgba(0,0,0,0.55) 0%, rgba(0,0,0,0) 25%, rgba(0,0,0,0) 62%, rgba(0,0,0,1) 82%)" }} />
      {e.titulo ? <Titulo texto={e.titulo} top={170} tam={110} /> : null}
    </AbsoluteFill>
  );
};

const EscenaCierre: React.FC<PropsEscena> = ({ e, largo, fotos }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame, fps, config: { damping: 12, stiffness: 180 } });
  return (
    <AbsoluteFill>
      <FotoFondo foto={fotos[0]} largo={largo} oscuro={0.7} />
      <div
        style={{
          position: "absolute",
          left: 90,
          right: 90,
          top: 430,
          backgroundColor: BLANCO,
          borderRadius: 28,
          padding: "40px 44px",
          scale: String(p),
          boxShadow: "0 20px 60px rgba(0,0,0,0.6)",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 22 }}>
          <Img src={staticFile("logo_c18.png")} style={{ width: 96, height: 100 }} />
          <div style={{ fontFamily: LETRA, fontWeight: 900, fontSize: 54, color: NAVY }}>{(e.titulo || "¿Y tú qué opinas?").toUpperCase()}</div>
        </div>
        <div style={{ fontFamily: LETRA, fontWeight: 600, fontSize: 34, color: "rgb(90,96,120)", marginTop: 18 }}>
          Déjanos tu comentario
        </div>
        <div
          style={{
            marginTop: 26,
            backgroundColor: ROJO,
            color: BLANCO,
            fontFamily: LETRA,
            fontWeight: 900,
            fontSize: 36,
            textAlign: "center",
            padding: "14px 0",
            borderRadius: 40,
            opacity: interpolate(frame, [8, 14], [0, 1], clamp),
          }}
        >
          COMENTA
        </div>
      </div>
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: 1040,
          textAlign: "center",
          fontFamily: GRANDE,
          fontSize: 72,
          color: AMARILLO,
          opacity: interpolate(frame, [12, 20], [0, 1], clamp),
        }}
      >
        SÍGUENOS: COORDENADA 18
      </div>
    </AbsoluteFill>
  );
};

const ESCENAS: Record<string, React.FC<PropsEscena>> = {
  foto: EscenaFoto,
  numero: EscenaNumero,
  etiquetas: EscenaEtiquetas,
  pregunta: EscenaPregunta,
  tabla: EscenaTabla,
  mapa: EscenaMapa,
  redes: EscenaRedes,
  video: EscenaVideo,
  cierre: EscenaCierre,
};

// Entrada de cada escena: un fundido corto y un leve empujón
const Entrada: React.FC<{ children: React.ReactNode; primera: boolean }> = ({ children, primera }) => {
  const frame = useCurrentFrame();
  const o = primera ? 1 : interpolate(frame, [0, 5], [0, 1], clamp);
  const y = primera ? 0 : interpolate(frame, [0, 7], [40, 0], { ...clamp, easing: Easing.out(Easing.cubic) });
  return <AbsoluteFill style={{ opacity: o, translate: `0px ${y}px` }}>{children}</AbsoluteFill>;
};

// ------------------------------------------------------------------ cabecera y subtítulos

const Cabecera: React.FC<{ categoria: string; fuente?: string }> = ({ categoria, fuente }) => (
  <>
    <div style={{ position: "absolute", left: 36, top: 40, display: "flex", alignItems: "center", gap: 18 }}>
      <Img src={staticFile("logo_c18.png")} style={{ width: 104, height: 108 }} />
      <div
        style={{
          backgroundColor: AZUL,
          color: BLANCO,
          fontFamily: LETRA,
          fontWeight: 900,
          fontSize: 36,
          letterSpacing: 2,
          padding: "8px 22px",
          borderRadius: 6,
        }}
      >
        EXPLICADOR
      </div>
      <div style={{ fontFamily: LETRA, fontWeight: 900, fontSize: 34, color: AMARILLO, letterSpacing: 2, textShadow: "0 2px 8px rgba(0,0,0,0.8)" }}>{categoria}</div>
    </div>
    {fuente ? (
      <div
        style={{
          position: "absolute",
          right: 36,
          top: 160,
          maxWidth: 520,
          textAlign: "right",
          fontFamily: LETRA,
          fontWeight: 600,
          fontSize: 28,
          color: "rgba(255,255,255,0.8)",
        }}
      >
        {fuente}
      </div>
    ) : null}
  </>
);

type Grupo = { palabras: Palabra[]; ini: number; fin: number };

function agrupar(palabras: Palabra[]): Grupo[] {
  const grupos: Grupo[] = [];
  let actual: Palabra[] = [];
  const cerrar = () => {
    if (actual.length) grupos.push({ palabras: actual, ini: actual[0].ini, fin: actual[actual.length - 1].fin });
    actual = [];
  };
  for (const p of palabras) {
    const letras = actual.map((x) => x.t).join(" ").length + p.t.length;
    if (actual.length >= 4 || (actual.length && letras > 24)) cerrar();
    actual.push(p);
    if (/[.,;:!?]$/.test(p.t)) cerrar();
  }
  cerrar();
  for (let i = 0; i < grupos.length; i++) {
    const sig = grupos[i + 1];
    grupos[i].fin = sig ? sig.ini : grupos[i].fin + 0.4;
  }
  return grupos;
}

const norm = (t: string) => t.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

const Subtitulos: React.FC<{ grupos: Grupo[]; claves: string[] }> = ({ grupos, claves }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const g = grupos.find((x) => t >= x.ini && t < x.fin);
  if (!g) return null;
  const f0 = Math.round(g.ini * fps);
  const pop = spring({ frame: frame - f0, fps, config: { damping: 13, stiffness: 260, mass: 0.6 } });
  const cl = claves.map(norm);
  return (
    <div
      style={{
        position: "absolute",
        left: 60,
        right: 60,
        top: 1545,
        display: "flex",
        flexWrap: "wrap",
        justifyContent: "center",
        gap: "4px 18px",
        scale: String(interpolate(pop, [0, 1], [0.8, 1])),
      }}
    >
      {g.palabras.map((p, i) => {
        const sig = g.palabras[i + 1];
        const activa = t >= p.ini - 0.03 && (!sig || t < sig.ini - 0.03);
        const n = norm(p.t);
        const clave = /\d/.test(n) || cl.includes(n);
        return (
          <span
            key={i}
            style={{
              fontFamily: LETRA,
              fontWeight: 900,
              fontSize: 64,
              lineHeight: 1.15,
              color: clave || activa ? AMARILLO : BLANCO,
              WebkitTextStroke: "8px #000",
              paintOrder: "stroke fill",
              textShadow: "0 6px 18px rgba(0,0,0,0.8)",
            }}
          >
            {p.t}
          </span>
        );
      })}
    </div>
  );
};

// ------------------------------------------------------------------ video completo

export const Explicador: React.FC<ExplicadorProps> = (props) => {
  const { fps, durationInFrames } = useVideoConfig();
  const frame = useCurrentFrame();
  const total = durationInFrames / fps;
  const escenas = props.escenas.length ? props.escenas : [{ tipo: "pregunta", ini: 0, fin: total, titulo: "" }];
  const grupos = agrupar(props.palabras);
  const t = frame / fps;
  const actual = escenas.find((e) => t >= e.ini && t < e.fin) || escenas[escenas.length - 1];

  return (
    <AbsoluteFill style={{ backgroundColor: "black" }}>
      {escenas.map((e, i) => {
        const Comp = ESCENAS[e.tipo] || EscenaFoto;
        const desde = Math.round(e.ini * fps);
        const hasta = i + 1 < escenas.length ? Math.round(escenas[i + 1].ini * fps) : durationInFrames;
        const largo = Math.max(1, hasta - desde);
        // la escena sigue unos cuadros debajo de la siguiente mientras esa entra (sin parpadeo negro en el corte)
        const solape = i + 1 < escenas.length ? 8 : 0;
        return (
          <Sequence key={i} from={desde} durationInFrames={largo + solape}>
            <Entrada primera={i === 0}>
              <Comp e={e} largo={largo} fotos={props.fotos} n={i} />
            </Entrada>
          </Sequence>
        );
      })}
      {/* franja de abajo, para que los subtítulos siempre se lean */}
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: ZONA - 40,
          height: 1920 - ZONA + 40,
          background: "linear-gradient(to bottom, rgba(0,0,0,0) 0%, rgba(0,0,0,0.92) 22%, #000 100%)",
        }}
      />
      <Cabecera categoria={props.categoria} fuente={actual?.fuente} />
      <Subtitulos grupos={grupos} claves={props.claves} />

      {/* sonido */}
      {props.voz ? <Audio src={staticFile(props.voz)} /> : null}
      {props.musica ? (
        <Audio
          src={staticFile("sfx/pulso.wav")}
          loop
          volume={(f) => 0.08 * interpolate(f, [durationInFrames - 20, durationInFrames - 1], [1, 0], clamp)}
        />
      ) : null}
      <Audio src={staticFile("sfx/impacto.wav")} volume={0.8} />
      {escenas.slice(1).map((e, i) => (
        <Sequence key={`w${i}`} from={Math.max(0, Math.round(e.ini * fps) - 3)} durationInFrames={18}>
          <Audio src={staticFile("sfx/whoosh.wav")} volume={0.35} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
