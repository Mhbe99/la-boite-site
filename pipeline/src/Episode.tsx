import React from 'react';
import {
  AbsoluteFill,
  random,
  Img,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import {Audio, Video} from '@remotion/media';
import {loadFont} from '@remotion/fonts';

export type Word = {text: string; start: number; end: number};
export type EpisodeProps = {
  title: string;
  words: Word[];
  durationSec: number;
  images: string[];
  scenes?: Scene[];
  segments?: {start: number; end: number}[];
  style?: 'cinema' | 'karaoke';
  endText?: string;
  endStart?: number;
  outroStart?: number;
};

export const OUTRO_SECONDS = 4.0;
export type Scene = {src: string; start: number; end: number; kind?: 'video' | 'image'};

const FONT = 'Montserrat';
loadFont({family: FONT, url: staticFile('fonts/montserrat-latin-800-normal.woff2'), weight: '800'});
loadFont({family: FONT, url: staticFile('fonts/montserrat-latin-600-normal.woff2'), weight: '600'});
const HAND = 'Caveat';
loadFont({family: HAND, url: staticFile('fonts/caveat-latin-700-normal.woff2'), weight: '700'});
const SERIF = 'Cormorant Garamond';
loadFont({family: SERIF, url: staticFile('fonts/cormorant-garamond-latin-600-normal.woff2'), weight: '600'});
loadFont({family: SERIF, url: staticFile('fonts/cormorant-garamond-latin-600-italic.woff2'), weight: '600', style: 'italic'});

const GOLD = '#F5B942';
const MAX_WORDS_PER_PAGE = 3;
const PAUSE_BREAK_SEC = 0.35;

type Page = {words: Word[]; start: number; end: number};

// Regroupe les mots en « pages » de sous-titres : 3 mots max, coupure sur les pauses de la voix.
const buildPages = (words: Word[], totalSec: number): Page[] => {
  const pages: Page[] = [];
  let current: Word[] = [];
  words.forEach((w, i) => {
    const prev = words[i - 1];
    const pause = prev ? w.start - prev.end : 0;
    if (current.length >= MAX_WORDS_PER_PAGE || (current.length > 0 && pause > PAUSE_BREAK_SEC)) {
      pages.push({words: current, start: current[0].start, end: w.start});
      current = [];
    }
    current.push(w);
  });
  if (current.length) {
    const last = current[current.length - 1];
    pages.push({words: current, start: current[0].start, end: Math.min(totalSec, last.end + 0.6)});
  }
  // Une page reste affichée jusqu'à la suivante, sauf longue pause (écran épuré).
  return pages.map((p, i) => {
    const lastWord = p.words[p.words.length - 1];
    const next = pages[i + 1];
    const end = next && next.start - lastWord.end > 1.0 ? lastWord.end + 0.5 : p.end;
    return {...p, end};
  });
};


// Teintes par segment (ambiance nuit urbaine, cinéma)
const PALETTE = ['#1b2a4a', '#0d3b4c', '#3a2448', '#4a2a1b', '#1f3a2e', '#2c2c54', '#4a1b2a', '#202a3a'];

const AnimatedBackdrop: React.FC<{segments: {start: number; end: number}[]}> = ({segments}) => {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();
  const t = frame / fps;
  const idx = Math.max(0, segments.findIndex((s) => t >= s.start && t < s.end));
  const seg = segments[idx] ?? {start: 0, end: 1e9};
  const color = PALETTE[idx % PALETTE.length];
  const sinceStart = frame - Math.round(seg.start * fps);
  const flash = idx > 0 ? interpolate(sinceStart, [0, 2, 10], [0, 0.55, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}) : 0;
  const zoom = 1 + 0.06 * interpolate(sinceStart, [0, 8], [1, 0], {extrapolateRight: 'clamp'});
  const lx = 50 + 30 * Math.sin(t * 0.35 + idx);
  const ly = 35 + 20 * Math.cos(t * 0.27 + idx * 2);
  const sweep = ((t * 0.12 + idx * 0.37) % 1.6) - 0.3;

  return (
    <AbsoluteFill style={{transform: `scale(${zoom})`}}>
      <AbsoluteFill style={{background: `radial-gradient(circle at ${lx}% ${ly}%, ${color} 0%, #0a0a10 60%, #000 100%)`}} />
      {new Array(28).fill(0).map((_, i) => {
        const sx = random(`x${i}`) * width;
        const speed = 15 + random(`s${i}`) * 40;
        const size = 6 + random(`r${i}`) * 26;
        const y = height - ((random(`y${i}`) * height + t * speed) % (height + 100));
        const op = 0.15 + 0.35 * random(`o${i}`) * (0.6 + 0.4 * Math.sin(t * 2 + i));
        return (
          <div key={i} style={{position: 'absolute', left: sx + 20 * Math.sin(t * 0.8 + i), top: y, width: size, height: size,
            borderRadius: '50%', background: 'rgba(245,185,66,1)', opacity: op, filter: `blur(${size / 4}px)`}} />
        );
      })}
      <AbsoluteFill style={{background: `linear-gradient(115deg, transparent ${sweep * 100 - 12}%, rgba(255,255,255,0.07) ${sweep * 100}%, transparent ${sweep * 100 + 12}%)`}} />
      <AbsoluteFill style={{background: 'radial-gradient(ellipse at center, transparent 45%, rgba(0,0,0,0.75) 100%)'}} />
      <AbsoluteFill style={{opacity: 0.12, mixBlendMode: 'overlay'}}>
        <svg width="100%" height="100%">
          <filter id={`g${frame % 6}`}><feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves={2} seed={frame % 6} /></filter>
          <rect width="100%" height="100%" filter={`url(#g${frame % 6})`} />
        </svg>
      </AbsoluteFill>
      <AbsoluteFill style={{backgroundColor: 'white', opacity: flash}} />
    </AbsoluteFill>
  );
};

const Background: React.FC<{images: string[]; scenes: Scene[]; segments: {start: number; end: number}[]; dim: number; slow: boolean}> = ({images, scenes, segments, dim, slow}) => {
  const frame = useCurrentFrame();
  const {durationInFrames, fps} = useVideoConfig();
  const fade = 15;

  if (scenes.length > 0) {
    return (
      <AbsoluteFill style={{backgroundColor: '#000'}}>
        {scenes.map((sc, i) => {
          const from = Math.round(sc.start * fps);
          const len = Math.max(1, Math.round((sc.end - sc.start) * fps)) + (i < scenes.length - 1 ? fade : 0);
          return (
            <Sequence key={sc.src} from={from} durationInFrames={len}>
              {sc.kind === 'video' ? (
                <Clip src={sc.src} len={len} fade={i === 0 ? 1 : fade} zoom={slow ? 1.04 : 1.08} />
              ) : (
                <KenBurns src={sc.src} len={len} fade={i === 0 ? 1 : fade} zoomIn={i % 2 === 0} />
              )}
            </Sequence>
          );
        })}
        <AbsoluteFill style={{backgroundColor: `rgba(0,0,0,${dim})`}} />
      </AbsoluteFill>
    );
  }

  if (images.length === 0 && segments.length > 0) {
    return <AnimatedBackdrop segments={segments} />;
  }

  if (images.length === 0) {
    const t = frame / 30;
    const x = 50 + 18 * Math.sin(t * 0.25);
    const y = 40 + 12 * Math.cos(t * 0.18);
    return (
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at ${x}% ${y}%, #2a2238 0%, #121018 45%, #060608 100%)`,
        }}
      />
    );
  }

  const slice = durationInFrames / images.length;
  return (
    <AbsoluteFill style={{backgroundColor: '#000'}}>
      {images.map((src, i) => {
        const from = Math.floor(i * slice);
        const len = Math.ceil(slice) + fade;
        return (
          <Sequence key={src} from={from} durationInFrames={len}>
            <KenBurns src={src} len={len} fade={fade} zoomIn={i % 2 === 0} />
          </Sequence>
        );
      })}
      <AbsoluteFill style={{backgroundColor: 'rgba(0,0,0,0.45)'}} />
    </AbsoluteFill>
  );
};

const Clip: React.FC<{src: string; len: number; fade: number; zoom: number}> = ({src, len, fade, zoom}) => {
  const f = useCurrentFrame();
  const scale = interpolate(f, [0, len], [1.0, zoom]);
  const opacity = interpolate(f, [0, fade], [0, 1], {extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill style={{opacity, transform: `scale(${scale})`}}>
      <Video src={staticFile(src)} muted loop objectFit="cover" style={{width: '100%', height: '100%'}} />
    </AbsoluteFill>
  );
};

const KenBurns: React.FC<{src: string; len: number; fade: number; zoomIn: boolean}> = ({src, len, fade, zoomIn}) => {
  const f = useCurrentFrame();
  const scale = interpolate(f, [0, len], zoomIn ? [1.0, 1.12] : [1.12, 1.0]);
  const opacity = interpolate(f, [0, fade], [0, 1], {extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill style={{opacity}}>
      <Img src={staticFile(src)} style={{width: '100%', height: '100%', objectFit: 'cover', transform: `scale(${scale})`}} />
    </AbsoluteFill>
  );
};

const Captions: React.FC<{words: Word[]; totalSec: number}> = ({words, totalSec}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = frame / fps;
  const page = buildPages(words, totalSec).find((p) => t >= p.start && t < p.end);
  if (!page) return null;
  const pop = spring({frame: frame - Math.round(page.start * fps), fps, config: {damping: 14, stiffness: 180}});

  return (
    <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', padding: '0 70px'}}>
      <div
        style={{
          fontFamily: FONT,
          fontWeight: 800,
          fontSize: 92,
          lineHeight: 1.15,
          textAlign: 'center',
          textTransform: 'uppercase',
          color: 'white',
          transform: `scale(${0.85 + 0.15 * pop})`,
          textShadow: '0 6px 24px rgba(0,0,0,0.85)',
        }}
      >
        {page.words.map((w, i) => {
          const active = t >= w.start && t < (page.words[i + 1]?.start ?? page.end);
          return (
            <span key={`${w.start}-${i}`} style={{color: active ? GOLD : 'white', margin: '0 12px', display: 'inline-block'}}>
              {w.text}
            </span>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};


// ---------- Style « cinéma » (narration posée, sous-titres discrets, carton final) ----------

type Line = {text: string; start: number; end: number};

// Une ligne = une phrase parlée : coupure sur les pauses de la voix, 8 mots max.
const buildLines = (words: Word[]): Line[] => {
  const lines: Line[] = [];
  let cur: Word[] = [];
  const flush = (nextStart?: number) => {
    if (!cur.length) return;
    const last = cur[cur.length - 1];
    const end = nextStart !== undefined ? Math.min(nextStart, last.end + 0.7) : last.end + 0.7;
    lines.push({text: cur.map((w) => w.text).join(' '), start: cur[0].start, end});
    cur = [];
  };
  words.forEach((w, i) => {
    const prev = words[i - 1];
    if (cur.length && (cur.length >= 8 || (prev && w.start - prev.end > 0.25))) flush(w.start);
    cur.push(w);
  });
  flush();
  return lines;
};

const CinemaCaptions: React.FC<{words: Word[]}> = ({words}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = frame / fps;
  const line = buildLines(words).find((l) => t >= l.start && t < l.end);
  if (!line) return null;
  const opacity = Math.min(
    interpolate(t, [line.start, line.start + 0.18], [0, 1], {extrapolateRight: 'clamp'}),
    interpolate(t, [line.end - 0.18, line.end], [1, 0], {extrapolateLeft: 'clamp'}),
  );
  return (
    <AbsoluteFill style={{alignItems: 'center', padding: '1180px 90px 0'}}>
      <div style={{fontFamily: SERIF, fontWeight: 600, fontSize: 62, lineHeight: 1.2, color: '#F3E7C9', textAlign: 'center',
        opacity, textShadow: '0 2px 10px rgba(0,0,0,0.9), 0 0 2px rgba(0,0,0,0.9)'}}>
        {line.text}
      </div>
    </AbsoluteFill>
  );
};

const EndCard: React.FC<{text: string}> = ({text}) => {
  const frame = useCurrentFrame();
  const bg = interpolate(frame, [0, 12], [0, 1], {extrapolateRight: 'clamp'});
  const parts = text.split(/(?<=[.!?…])\s+/).filter(Boolean);
  return (
    <AbsoluteFill style={{backgroundColor: `rgba(0,0,0,${bg})`, justifyContent: 'center', alignItems: 'center', padding: '0 110px'}}>
      {parts.map((p, i) => {
        const o = interpolate(frame, [12 + i * 22, 30 + i * 22], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
        return (
          <div key={i} style={{fontFamily: FONT, fontWeight: 600, fontStyle: 'italic', fontSize: 50, lineHeight: 1.3, color: 'white',
            textAlign: 'center', opacity: o, marginTop: i ? 46 : 0}}>
            {p}
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

const Grade: React.FC<{children: React.ReactNode}> = ({children}) => (
  <AbsoluteFill style={{filter: 'saturate(0.78) contrast(1.06) brightness(0.96)'}}>
    {children}
    <AbsoluteFill style={{background: 'radial-gradient(ellipse at center, transparent 55%, rgba(0,0,0,0.55) 100%)'}} />
    <AbsoluteFill style={{background: 'linear-gradient(180deg, transparent 50%, rgba(0,0,0,0.45) 100%)'}} />
  </AbsoluteFill>
);


// ---------- Signature de fin : le logo « Éternel Incompris » prend vie ----------
// Repères mesurés sur brand/logo.png (1254 x 1254) : anneau centre (627, 604.5) rayon 481,
// texte y 781-972 / x 355-899, visages au-dessus de y 780.
const LOGO = 1000; // taille d'affichage
const k = LOGO / 1254;

const Outro: React.FC = () => {
  const f = useCurrentFrame();
  const c = (a: number, b: number, from = 0, to = 1) =>
    interpolate(f, [a, b], [from, to], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const ring = c(0, 26);
  const faces = c(8, 40);
  const text = c(36, 58);
  const star = (delay: number) => interpolate(f, [52 + delay, 60 + delay, 72 + delay], [0, 1, 0.25], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const full = c(64, 76);
  const sweep = c(74, 104, -40, 140);
  const zoom = c(0, 120, 1, 1.04);
  const img = (extra: React.CSSProperties = {}) => (
    <Img src={staticFile('brand/logo.png')} style={{position: 'absolute', inset: 0, width: LOGO, height: LOGO, ...extra}} />
  );
  const circumference = 2 * Math.PI * 481;
  const faceStyle = (dir: number): React.CSSProperties => ({
    position: 'absolute', inset: 0, opacity: faces,
    transform: `translateX(${dir * 70 * (1 - faces)}px)`, filter: `blur(${8 * (1 - faces)}px)`,
  });
  const halfText = 22 * text;
  return (
    <AbsoluteFill style={{backgroundColor: '#000', justifyContent: 'center', alignItems: 'center'}}>
      <div style={{position: 'relative', width: LOGO, height: LOGO, transform: `scale(${zoom})`}}>
        {/* Visages : chacun arrive de son côté, du flou vers le net */}
        <div style={{position: 'absolute', inset: 0, clipPath: 'inset(0 0 38% 0)'}}>
          <div style={{position: 'absolute', inset: 0, clipPath: 'circle(36.5% at 50% 48.2%)'}}>
            <div style={{...faceStyle(-1), clipPath: 'inset(0 50% 0 0)'}}>{img()}</div>
            <div style={{...faceStyle(1), clipPath: 'inset(0 0 0 50%)'}}>{img()}</div>
          </div>
        </div>
        {/* Texte : s'ouvre depuis le centre */}
        <div style={{position: 'absolute', inset: 0, opacity: text, transform: `translateY(${14 * (1 - text)}px)`,
          clipPath: `inset(61.5% ${50 - halfText}% 21.5% ${50 - halfText}%)`}}>{img()}</div>
        {/* Anneau doré qui se trace */}
        <svg viewBox="0 0 1254 1254" style={{position: 'absolute', inset: 0, width: LOGO, height: LOGO, opacity: 1 - full}}>
          <circle cx={627} cy={604.5} r={481} fill="none" stroke="#D6A24E" strokeWidth={7}
            strokeDasharray={circumference} strokeDashoffset={circumference * (1 - ring)}
            transform="rotate(-90 627 604.5)" strokeLinecap="round" />
        </svg>
        {/* Logo d'origine en fondu final : rendu identique au fichier */}
        <div style={{position: 'absolute', inset: 0, opacity: full}}>{img()}</div>
        {/* Étoiles qui scintillent */}
        {[[627, 238, 0], [627, 700, 5], [627, 888, 10]].map(([x, y, d]) => (
          <div key={y} style={{position: 'absolute', left: x * k - 60, top: y * k - 60, width: 120, height: 120,
            borderRadius: '50%', opacity: star(d), transform: `scale(${0.6 + 0.6 * star(d)})`,
            background: 'radial-gradient(circle, rgba(255,226,150,0.95) 0%, rgba(214,162,78,0.35) 30%, transparent 70%)'}} />
        ))}
        {/* Reflet de lumière qui traverse le logo */}
        <div style={{position: 'absolute', inset: 0, clipPath: 'circle(38.6% at 50% 48.2%)', mixBlendMode: 'screen',
          background: `linear-gradient(110deg, transparent ${sweep - 10}%, rgba(255,230,170,0.14) ${sweep}%, transparent ${sweep + 10}%)`}} />
      </div>
    </AbsoluteFill>
  );
};

const Header: React.FC<{title: string}> = ({title}) => (
  <AbsoluteFill style={{alignItems: 'center', paddingTop: 170, fontFamily: FONT}}>
    <div style={{fontWeight: 800, fontSize: 34, letterSpacing: 10, color: GOLD}}>ÉTERNEL INCOMPRIS</div>
    <div style={{fontWeight: 600, fontSize: 36, color: 'rgba(255,255,255,0.85)', marginTop: 14, textAlign: 'center', padding: '0 80px'}}>
      {title.replace(/^\s*[ÉE]ternel\s+Incompris\s*[-–—:]\s*/i, '')}
    </div>
  </AbsoluteFill>
);

const ProgressBar: React.FC = () => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  return (
    <AbsoluteFill style={{justifyContent: 'flex-end'}}>
      <div style={{height: 10, width: `${(frame / durationInFrames) * 100}%`, backgroundColor: GOLD, marginBottom: 0}} />
    </AbsoluteFill>
  );
};

export const Episode: React.FC<EpisodeProps> = ({
  title, words, durationSec, images, scenes = [], segments = [], style = 'cinema', endText, endStart, outroStart,
}) => {
  const {fps} = useVideoConfig();
  if (style === 'karaoke') {
    return (
      <AbsoluteFill style={{backgroundColor: '#000'}}>
        <Background images={images} scenes={scenes} segments={segments} dim={0.5} slow={false} />
        <Header title={title} />
        <Captions words={words} totalSec={durationSec} />
        <ProgressBar />
        <Audio src={staticFile('voice.mp3')} />
      </AbsoluteFill>
    );
  }
  return (
    <AbsoluteFill style={{backgroundColor: '#000'}}>
      <Grade>
        <Background images={images} scenes={scenes} segments={segments} dim={0.15} slow />
      </Grade>
      <CinemaCaptions words={words} />
      {endText && endStart !== undefined ? (
        <Sequence from={Math.round(endStart * fps)}>
          <EndCard text={endText} />
        </Sequence>
      ) : null}
      {outroStart !== undefined ? (
        <Sequence from={Math.round(outroStart * fps)}>
          <Outro />
        </Sequence>
      ) : null}
      <Audio src={staticFile('voice.mp3')} />
    </AbsoluteFill>
  );
};
