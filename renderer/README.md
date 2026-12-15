# Remotion renderer

Use `npm ci`. See the root README for generating `cards.json`, rendering it with `--props`, and adding audio. `npm run studio` opens the default local preview. `CardSceneView` owns the card layout; `Reel` owns sequencing and audio. Each scene supports `image`, `kicker`, `headline`, `fontSize`, `captions`, `frames`, `duration` and optional `panel`. Image paths are relative to `public/`, and are optional.
