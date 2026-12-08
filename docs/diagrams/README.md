# Routing diagrams

Edit [project.mmd](project.mmd) or [session.mmd](session.mmd). Run the following in this directory with Mermaid CLI 11.4.2 and a compatible browser. Set PUPPETEER_EXECUTABLE_PATH if using a system browser.

```sh
for d in project session; do
  mmdc -i "$d.mmd" -o "$d.png" -b '#181818' -w 1500 -s 2 -c theme.json
done
```

The arrow from gbrain to Hermes shows the direction of message data. The dispatcher initiates the read. Hermes can be replaced by any scheduler that runs the same command against the same persistent state.
