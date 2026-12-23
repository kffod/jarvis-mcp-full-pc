# Orb video

Renders the talking orb loop on the website (`docs/orb.mp4` and its poster `docs/orb-poster.jpg`) with
[Remotion](https://www.remotion.dev). It draws the app's own orb (`full-pc-mcp-app/orb.js`) acting out one voice exchange, with the
app's state labels. Only the rendered files are served; this folder is not part of the app.

```bash
npm install
npm run studio   # preview and edit in the browser
npm run render   # writes ../../docs/orb.mp4
npm run poster   # writes ../../docs/orb-poster.jpg
```

## Reel (9:16, with sound)

`Reel` is a 1080×1920 clip for Instagram Reels, YouTube Shorts and TikTok: the same exchange spoken out loud, with
captions lit word by word as they're spoken, then an end card. The orb swells with the real voices.

```bash
python reel/make_audio.py   # Windows: voices, score and timing -> out/reel-audio.wav, src/reel-timeline.json
npm run reel                # needs ffmpeg -> out/full-pc-mcp-reel.mp4
```

Jarvis speaks with the app's neural voice (XTTS-v2, "Damien Black") when the app's setup has downloaded it, or
else with Windows' Ravi voice. XTTS-v2 is under the Coqui Public Model License: its output is for non-commercial use
only. For your own voice on the "you" lines, save them as
`out/you-1.mp3` ("Jarvis, what's eating my RAM?") and `out/you-2.mp3` ("Yes, close it.") and run both steps again.

## Website loop

The video is rendered on black, and the page shows it with `mix-blend-mode: screen`, so only the light shows.

Remotion has its own license: free for individuals and companies of up to three people, others need a company
license. See [remotion.dev/license](https://www.remotion.dev/license).
