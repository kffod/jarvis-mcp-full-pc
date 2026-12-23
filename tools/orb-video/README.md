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

The video is rendered on black, and the page shows it with `mix-blend-mode: screen`, so only the light shows.

Remotion has its own license: free for individuals and companies of up to three people, others need a company
license. See [remotion.dev/license](https://www.remotion.dev/license).
