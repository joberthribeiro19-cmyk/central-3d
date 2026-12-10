#!/bin/sh
set -e
WEB_PORT="${PORT:-10000}"
DATA=/app/freellmapi/server/data
mkdir -p "$DATA" && chmod 700 "$DATA"
if [ -n "$ENCRYPTION_KEY" ]; then
  printf '%s' "$ENCRYPTION_KEY" > "$DATA/.encryption-key"
  chmod 600 "$DATA/.encryption-key"
fi
export FREEAPI_DB_PATH="$DATA/freeapi.db"

cd /app/freellmapi/server
ENTRY=dist/index.js
[ -f "$ENTRY" ] || ENTRY=$(find dist -path '*src/index.js' | head -n 1)
echo "Ligando FreeLLMAPI ($ENTRY)..."
PORT=3001 NODE_OPTIONS="--max-old-space-size=192" node "$ENTRY" > /tmp/freellmapi.log 2>&1 &

i=0
until node -e "fetch('http://127.0.0.1:3001/').then(()=>process.exit(0)).catch(()=>process.exit(1))"; do
  i=$((i+1)); [ $i -ge 40 ] && { echo "FreeLLMAPI nao subiu:"; tail -n 30 /tmp/freellmapi.log; break; }
  sleep 1
done
echo "FreeLLMAPI no ar."

unset ANTHROPIC_API_KEY
export ANTHROPIC_BASE_URL=http://127.0.0.1:3001
export ANTHROPIC_AUTH_TOKEN="$FREELLMAPI_TOKEN"
export ANTHROPIC_MODEL=auto
export APP_BASE_DIR=/app/minha-empresa

cd /app/minha-empresa/app-web
exec env PORT="$WEB_PORT" python3 server.py
