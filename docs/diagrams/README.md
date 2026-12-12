# Routing diagrams

[Animated sequence](routes.gif) · [Still image](routes.png) · [Vector](routes.svg)

The sequence uses `./brain-messages demo --json` and checks the order of the two notifications and returns. Run from the repository root with Node.js, `rsvg-convert` and FFmpeg on the path.

```sh
node docs/diagrams/render-demo.mjs
```

The labelled simulation shows two chats, reverse-order answers and a duplicate. The program opens the journal again for each cycle. Fonts may vary across machines.

Edit [project.mmd](project.mmd) or [session.mmd](session.mmd) for the component diagrams. Run from this directory with Mermaid CLI 11.4.2 and a compatible browser. Set `PUPPETEER_EXECUTABLE_PATH` if using a system browser.

```sh
for d in project session; do
  mmdc -i "$d.mmd" -o "$d.png" -b '#181818' -w 1500 -s 2 -c theme.json
done
```

The arrow from GBrain to Hermes shows data flow. The dispatcher initiates the read. The integrated worker can run independently or a scheduler can run one cycle at a time.
