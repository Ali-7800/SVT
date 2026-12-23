# Interactive viewer

`Scene.render_interactive()` combines these files into one HTML page:

- `template.html`: page layout and styles.
- `viewer.js`: draws the data from `Scene.generate_data()` with ThreeJS. Edit it directly, there is no build step.
- `three.min.js`: the parts of ThreeJS r188 that the viewer uses, exposed as the global `THREE`.

`three.min.js` is generated. To upgrade ThreeJS, or after adding a name to `three_entry.js`, rebuild it in this folder:

```bash
npm install --no-save three@0.188.0 esbuild
npx esbuild three_entry.js --bundle --minify --format=iife --global-name=THREE \
  --banner:js="/*! three.js r188 https://threejs.org
$(cat node_modules/three/LICENSE)
*/" --outfile=three.min.js
rm -r node_modules
```

`viewer.js` replaces parts of ThreeJS's Phong shader, so check the showcase page after an upgrade.

## Sharing time with a page around it

When the page is shown in an `iframe`, as in `svt.Dashboard`, it exchanges its time with the page around it through `postMessage`:

- It sends `{source: "svt-scene", event, time}`. `event` is `"ready"` once it is loaded, `"control"` when someone plays, pauses or scrubs it, and `"time"` for each frame while it plays.
- It accepts `{source: "svt-dashboard", event: "time", time}`, which pauses it and shows the frame closest to `time`.
- Every `"control"` must be answered with `{source: "svt-dashboard", event: "accepted"}`. Until then the viewer ignores the times it receives, because they were sent before the action.
