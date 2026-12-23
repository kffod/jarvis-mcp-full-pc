import { interpolate, interpolateColors, Easing } from 'remotion';
import OrbLib from '../../../full-pc-mcp-app/orb.js';

// The orb's state over time, from a list of beats: shared by the website loop (Orb) and the reel (Reel).
export type State = 'idle' | 'awake' | 'thinking' | 'speaking';
export const LABEL: Record<State, string> = { idle: 'Ready', awake: 'Listening', thinking: 'Working', speaking: 'Speaking' };
export type Beat = { state: State; from: number; text: string };
const BLEND = 9; // frames for colour and motion cross-fades

// loop: scale the spin to end on whole turns, so the last frame runs into the first
export function timeline<B extends Beat>(beats: B[], duration: number, fps: number, loop: boolean) {
  const beatAt = (f: number) => beats.reduce((cur, b, i) => (f >= b.from ? i : cur), 0);

  const weights = (f: number): Record<State, number> => {
    const i = beatAt(f), cur = beats[i], prev = beats[i - 1];
    const k = prev && prev.state !== cur.state ? interpolate(f - cur.from, [0, BLEND], [0, 1], { extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) }) : 1;
    const w: Record<State, number> = { idle: 0, awake: 0, thinking: 0, speaking: 0 };
    w[cur.state] += k;
    if (prev) w[prev.state] += 1 - k;
    return w;
  };

  const colorAt = (f: number): number[] => {
    const i = beatAt(f), cur = beats[i], prev = beats[i - 1];
    if (!prev) return OrbLib.hexRgb(OrbLib.COLORS[cur.state]);
    const c = interpolateColors(f - cur.from, [0, BLEND], [OrbLib.COLORS[prev.state], OrbLib.COLORS[cur.state]]);
    return (c.match(/[\d.]+/g) ?? []).slice(0, 3).map(Number);
  };

  // Rotation summed frame by frame: it speeds up while working.
  const spin: number[] = [];
  for (let f = 0, a = 0; f < duration; f++) { a += OrbLib.spinRate(weights(f)) / fps; spin.push(a); }
  const scale = loop ? Math.max(1, Math.round(spin[duration - 1] / (Math.PI * 2))) * Math.PI * 2 / spin[duration - 1] : 1;
  const spinAt = (f: number) => spin[Math.min(f, duration - 1)] * scale;

  return { beatAt, weights, colorAt, spinAt };
}
