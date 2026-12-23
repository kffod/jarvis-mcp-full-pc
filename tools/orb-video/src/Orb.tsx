import { useLayoutEffect, useRef } from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';
// The same orb the app draws live: one network, one drawing (full-pc-mcp-app/orb.js).
import OrbLib from '../../../full-pc-mcp-app/orb.js';
import { timeline, LABEL, type State } from './timeline';

// One voice exchange acted out by the app's orb, with the app's state labels (app.js). Rendered on black: the
// website shows it with mix-blend-mode: screen, so black drops out and only the light remains.
export const FPS = 30;
const s = (sec: number) => Math.round(sec * FPS);

const ASK = "What's eating my RAM?";
const REPLY = 'Chrome is using the most memory. Want me to close it?';
type Beat = { state: State; from: number; text: string; voice?: number; type?: string };
const BEATS: Beat[] = [
  { state: 'idle', from: 0, text: 'Say "Jarvis"' },
  { state: 'awake', from: s(2.2), text: '', voice: 3, type: ASK },
  { state: 'thinking', from: s(5), text: `Heard "${ASK}"` },
  { state: 'thinking', from: s(6.2), text: 'Using list processes...' },
  { state: 'speaking', from: s(7.6), text: REPLY, voice: 7 },
  { state: 'awake', from: s(12.2), text: 'Anything else?' },
  { state: 'idle', from: s(14.2), text: 'Say "Jarvis"' },
];
export const DURATION = s(16); // ends in the same idle state it starts in, so it loops cleanly

const { beatAt, weights, colorAt, spinAt } = timeline(BEATS, DURATION, FPS, true);

const level = (f: number) => {
  const i = beatAt(f), b = BEATS[i];
  if (!b.voice) return 0;
  const end = BEATS[i + 1]?.from ?? DURATION;
  const tail = b.state === 'awake' ? s(0.6) : s(0.25); // the user stops talking a little before the beat ends
  const edge = interpolate(f, [b.from + 4, b.from + 10, end - tail - 6, end - tail], [0, 1, 1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const t = f / FPS, dt = 1 / FPS;
  // averaged over three frames, as the app smooths the level
  const v = (OrbLib.voice(t, b.voice) + OrbLib.voice(t - dt, b.voice) + OrbLib.voice(t - 2 * dt, b.voice)) / 3;
  return v * edge * (b.state === 'awake' ? 0.75 : 0.6);
};

const NET = OrbLib.build();
const FONT = '"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif';

export const Orb = () => {
  const f = useCurrentFrame();
  const ref = useRef<HTMLCanvasElement>(null);
  const t = f / FPS;

  useLayoutEffect(() => {
    const ctx = ref.current!.getContext('2d')!;
    ctx.clearRect(0, 0, 720, 720);
    OrbLib.draw(ctx, NET, { t, ay: spinAt(f), ax: -0.35 + 0.08 * Math.sin(t * 0.7), level: level(f), w: weights(f),
      cx: 360, cy: 280, radius: 175, color: colorAt(f) });
  }, [f, t]);

  const i = beatAt(f), beat = BEATS[i], end = BEATS[i + 1]?.from ?? DURATION;
  let text = beat.text;
  if (beat.type) { // while listening, the heard words appear as they are spoken
    const words = beat.type.split(' ');
    const n = Math.ceil(interpolate(f, [beat.from + 8, end - s(0.7)], [0, words.length], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }));
    text = words.slice(0, n).join(' ');
  }
  const textIn = interpolate(f - beat.from, [0, 8], [0, 1], { extrapolateRight: 'clamp' });

  return (
    <AbsoluteFill style={{ backgroundColor: '#000', fontFamily: FONT }}>
      <canvas ref={ref} width={720} height={720} />
      <div style={{ position: 'absolute', top: 508, left: 60, width: 600, textAlign: 'center' }}>
        <div style={{ color: '#e6edf5', fontWeight: 600, fontSize: 30, marginBottom: 6 }}>{LABEL[beat.state]}</div>
        <div style={{ color: '#8a9bb0', fontSize: 25, lineHeight: 1.4, opacity: textIn, minHeight: 70, textWrap: 'balance' }}>{text}</div>
      </div>
    </AbsoluteFill>
  );
};
