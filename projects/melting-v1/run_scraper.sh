#!/bin/bash
# Run Scraper Service v2 standalone (independent of the main dev server's --with-scraper flag).
# URL: http://localhost:8001
# Depot runs this with cwd = the worktree root.

set -e

PROJECT_ROOT="$(pwd)"
SCRAPER_DIR="$PROJECT_ROOT/services/scraper-v2"

# Source main .env (has OPENAI_API_KEY, DB creds, etc.)
if [ -f "$PROJECT_ROOT/.env" ]; then
    set -a
    source "$PROJECT_ROOT/.env"
    set +a
fi

# Source scraper .env (for scraper-specific vars like SCRAPER_AUTH_TOKEN)
if [ -f "$SCRAPER_DIR/.env" ]; then
    set -a
    source "$SCRAPER_DIR/.env"
    set +a
fi

# Re-export main .env keys that scraper .env might have overwritten with placeholders
if [ -f "$PROJECT_ROOT/.env" ]; then
    export OPENAI_API_KEY=$(grep "^OPENAI_API_KEY=" "$PROJECT_ROOT/.env" | cut -d'=' -f2-)
fi

cd "$SCRAPER_DIR"

# Activate venv (try both uv and standard venv)
if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
else
    echo "No venv found. Run: uv venv && uv sync"
    exit 1
fi

export PORT=${PORT:-8001}

echo "Starting Scraper Service v2 on http://localhost:$PORT"
exec uvicorn src.app:app --host 0.0.0.0 --port $PORT --reload
