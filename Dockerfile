FROM node:24-bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    ELECTRON_SKIP_BINARY_DOWNLOAD=1 \
    PUPPETEER_SKIP_DOWNLOAD=1 \
    HOME=/root

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 make g++ git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

RUN npm install -g @anthropic-ai/claude-code && npm cache clean --force

# FreeLLMAPI compilado (gasta menos memoria que o tsx)
COPY freellmapi/ /app/freellmapi/
WORKDIR /app/freellmapi
RUN npm ci --no-audit --no-fund \
 && (npm run build -w shared --if-present || true) \
 && npm run build -w server \
 && npm cache clean --force

COPY minha-empresa/ /app/minha-empresa/
COPY claude-home/ /root/.claude/
COPY start.sh /app/start.sh
RUN chmod +x /app/start.sh

CMD ["/app/start.sh"]
