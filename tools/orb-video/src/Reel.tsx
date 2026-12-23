import { useLayoutEffect, useRef } from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame, Easing } from 'remotion';
import OrbLib from '../../../full-pc-mcp-app/orb.js';
import { timeline, LABEL, type Beat } from './timeline';
// Made by reel/make_audio.py: the beats timed to the real voices, and the voice level per frame.
import TL from './reel-timeline.json';

// A 9:16 reel: one spoken exchange with the app's orb, then an end card. The sound is added after rendering
// (see README). Text stays between y 240 and 1540, clear of the Reels and Shorts buttons.
type ReelBeat = Beat & { who?: 'you' | 'jarvis'; end?: number };
const BEATS = TL.beats as ReelBeat[];
export const REEL = { fps: TL.fps, duration: TL.duration };
const { beatAt, weights, colorAt, spinAt } = timeline(BEATS, TL.duration, TL.fps, false);

const W = 1080, H = 1920, NET = OrbLib.build();
const FONT = '"Segoe UI Variable Display", "Segoe UI", system-ui, sans-serif';
const CYAN = '#5ee0ff';
const ease = (f: number, from: number, len: number) =>
  interpolate(f, [from, from + len], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) });

export const Reel = () => {
  const f = useCurrentFrame();
  const ref = useRef<HTMLCanvasElement>(null);
  const t = f / TL.fps;
  const card = ease(f, TL.card, 20); // 0 during the exchange, 1 on the end card
  const i = beatAt(f), beat = BEATS[i];
  const level = (TL.level[f] ?? 0) * (beat.state === 'awake' ? 0.75 : beat.state === 'speaking' ? 0.6 : 0);
  const radius = 300 - 70 * card, cy = 840 - 150 * card, color = colorAt(f);

  useLayoutEffect(() => {
    const ctx = ref.current!.getContext('2d')!;
    const k = radius / 175; // draw at the app's own size, scaled, so lines and nodes keep their proportions
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.setTransform(k, 0, 0, k, 0, 0);
    OrbLib.draw(ctx, NET, { t, ay: spinAt(f), ax: -0.35 + 0.08 * Math.sin(t * 0.7), level, w: weights(f),
      cx: W / 2 / k, cy: cy / k, radius: 175, color });
  }, [f, t, level, radius, cy, color]);

  const words = beat.text.split(' ');
  const shown = beat.who && beat.end ? interpolate(f, [beat.from, beat.end - 3], [0, words.length], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }) : words.length;
  const textIn = ease(f, beat.from, 8);
  const rgb = `rgb(${color.map(Math.round).join(',')})`;

  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: '#e8eef6', background: `radial-gradient(circle at 50% ${cy / H * 100}%, #0d2030 0%, #060b11 45%, #020406 100%)` }}>
      <canvas ref={ref} width={W} height={H} style={{ position: 'absolute', inset: 0 }} />

      <div style={{ position: 'absolute', top: 250, width: '100%', textAlign: 'center', opacity: 1 - card }}>
        <div style={{ color: CYAN, fontSize: 30, fontWeight: 600, letterSpacing: 6 }}>FULL PC MCP · v1.4.0</div>
        <div style={{ fontSize: 66, fontWeight: 700, lineHeight: 1.12, margin: '18px auto 0', width: 900, textWrap: 'balance' }}>
          I gave my PC a brain you can see.
        </div>
      </div>

      <div style={{ position: 'absolute', top: 1200, left: 90, width: 900, textAlign: 'center', opacity: 1 - card }}>
        <div style={{ fontSize: 40, fontWeight: 600, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 16 }}>
          <span style={{ width: 18, height: 18, borderRadius: 9, background: rgb, boxShadow: `0 0 18px ${rgb}` }} />
          {LABEL[beat.state]}
        </div>
        <div style={{ marginTop: 34, minHeight: 200, opacity: textIn }}>
          {beat.who && (
            <div style={{ fontSize: 26, fontWeight: 600, letterSpacing: 5, color: beat.who === 'you' ? '#9fb0c4' : CYAN, marginBottom: 14 }}>
              {beat.who === 'you' ? 'YOU' : 'JARVIS'}
            </div>
          )}
          <div style={{ fontSize: beat.who ? 54 : 40, fontWeight: beat.who ? 600 : 400, lineHeight: 1.25, color: beat.who ? '#f3f7fb' : '#8a9bb0', textWrap: 'balance' }}>
            {words.map((w, k) => (
              <span key={k} style={{ opacity: 0.28 + 0.72 * Math.max(0, Math.min(1, shown - k)) }}>{w} </span>
            ))}
          </div>
        </div>
      </div>

      {card > 0 && (
        <div style={{ position: 'absolute', top: 1010, width: '100%', textAlign: 'center' }}>
          {[
            <div key="n" style={{ fontSize: 104, fontWeight: 700, letterSpacing: -1 }}>Full PC MCP</div>,
            <div key="d" style={{ fontSize: 44, color: '#c3d0de', marginTop: 10 }}>A voice assistant that runs your whole PC</div>,
            <div key="b" style={{ fontSize: 36, color: '#8a9bb0', marginTop: 26 }}>Claude · any AI API · or fully local</div>,
            <div key="f" style={{ display: 'inline-block', marginTop: 40, padding: '14px 34px', borderRadius: 40, border: `2px solid ${CYAN}`, color: CYAN, fontSize: 36, fontWeight: 600 }}>Free &amp; open source</div>,
            <div key="u" style={{ fontSize: 46, fontWeight: 600, marginTop: 40 }}>sophisticated.co.in</div>,
          ].map((el, k) => {
            const p = ease(f, TL.card + 8 + k * 7, 14);
            return <div key={k} style={{ opacity: p, transform: `translateY(${(1 - p) * 30}px)` }}>{el}</div>;
          })}
        </div>
      )}
    </AbsoluteFill>
  );
};
