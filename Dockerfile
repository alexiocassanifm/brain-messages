FROM oven/bun:1.4.4 AS bun
FROM python:3.12-slim-bookworm AS build
COPY --from=bun /usr/local/bin/bun /usr/local/bin/bun
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
ARG GBRAIN_REF=586d1faab8775732cb123b1f5441fde0e8ae4f75
RUN git init /opt/gbrain && cd /opt/gbrain \
    && git remote add origin https://github.com/garrytan/gbrain.git \
    && git fetch --depth 1 origin "$GBRAIN_REF" && git checkout --detach FETCH_HEAD \
    && test "$(git rev-parse HEAD)" = "$GBRAIN_REF" \
    && bun install --production --frozen-lockfile && rm -rf .git
ARG CLAUDE_VERSION=2.1.339
RUN mkdir /opt/claude && cd /opt/claude \
    && bun add "@anthropic-ai/claude-code@$CLAUDE_VERSION"

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates gosu tini \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10002 mailbox && useradd --uid 10002 --gid 10002 --home /data --no-create-home mailbox \
    && install -d -m 0700 -o 10002 -g 10002 /data/brain-messages \
    && printf '#!/bin/sh\nexec /usr/local/bin/bun /opt/gbrain/src/cli.ts "$@"\n' > /usr/local/bin/gbrain \
    && chmod 755 /usr/local/bin/gbrain
COPY --from=build /usr/local/bin/bun /usr/local/bin/bun
COPY --from=build /opt/gbrain /opt/gbrain
COPY --from=build /opt/claude /opt/claude
RUN ln -s /usr/local/bin/bun /usr/local/bin/node
ENV HOME=/data/brain-messages BRAIN_STATE_DIR=/data/brain-messages \
    BRAIN_CLAUDE_BIN=/opt/claude/node_modules/.bin/claude \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY brain-messages LICENSE /app/
COPY scripts/ /app/scripts/
COPY skills/agent-messages/SKILL.md /app/skills/agent-messages/
COPY deploy/entrypoint.sh /app/deploy/entrypoint.sh
USER 10002:10002
EXPOSE 8080
HEALTHCHECK --interval=20s --timeout=5s --start-period=180s --retries=3 \
    CMD python3 -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:'+os.getenv('PORT','8080')+'/health',timeout=3).close()"
ENTRYPOINT ["/usr/bin/tini","-g","--","sh","/app/deploy/entrypoint.sh"]
CMD ["host"]
