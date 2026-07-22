#!/bin/bash
# Depot workspace setup for melting. Depot runs this with cwd = the worktree root.

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(pwd)"

echo "=== Melting Workspace Setup ==="

# 1. Environment files
echo ""
echo "1. Setting up environment files..."

# Main .env - prefer symlinking from DEPOT_ROOT_PATH if available
if [ ! -f ".env" ] && [ ! -L ".env" ]; then
    if [ -n "$DEPOT_ROOT_PATH" ] && [ -f "$DEPOT_ROOT_PATH/.env" ]; then
        # Symlink to root .env (contains API keys, shared across workspaces)
        ln -s "$DEPOT_ROOT_PATH/.env" .env
        echo "   Symlinked .env from $DEPOT_ROOT_PATH/.env"
    else
        # Fallback: copy from .env.example
        cp .env.example .env
        # Fix for local development
        sed -i '' 's/DB_NAME=melting_db/DB_NAME=melting_v2_db/' .env
        sed -i '' 's|SCRAPER_SERVICE_URL=http://10.128.0.2:8080|SCRAPER_SERVICE_URL=http://localhost:8001|' .env
        sed -i '' 's/SCRAPER_AUTH_TOKEN=your_scraper_auth_token_here/SCRAPER_AUTH_TOKEN=dev-token/' .env
        sed -i '' 's/SCRAPER_WEBHOOK_SECRET=your_webhook_secret_here/SCRAPER_WEBHOOK_SECRET=dev-webhook-secret/' .env
        echo "   Created .env from .env.example (edit with your secrets)"
        echo "   TIP: Create $DEPOT_ROOT_PATH/.env to share secrets across workspaces"
    fi
else
    echo "   .env already exists"
fi

# Scraper .env - prefer symlinking from DEPOT_ROOT_PATH if available
if [ ! -f "services/scraper-v2/.env" ] && [ ! -L "services/scraper-v2/.env" ]; then
    if [ -n "$DEPOT_ROOT_PATH" ] && [ -f "$DEPOT_ROOT_PATH/services/scraper-v2/.env" ]; then
        ln -s "$DEPOT_ROOT_PATH/services/scraper-v2/.env" services/scraper-v2/.env
        echo "   Symlinked services/scraper-v2/.env from root"
    else
        cp services/scraper-v2/.env.example services/scraper-v2/.env
        echo "   Created services/scraper-v2/.env (edit with your secrets)"
    fi
else
    echo "   services/scraper-v2/.env already exists"
fi

# 2. Main app venv
echo ""
echo "2. Setting up main app Python environment..."

if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo "   Created venv"
fi

source venv/bin/activate
pip install -q -r requirements.txt
echo "   Dependencies installed"

# 3. Scraper venv (using uv for scraper-v2)
echo ""
echo "3. Setting up scraper Python environment..."

cd "$PROJECT_ROOT/services/scraper-v2"
if [ ! -d ".venv" ]; then
    if command -v uv &> /dev/null; then
        uv venv && uv sync
        echo "   Created scraper-v2 venv with uv"
    else
        python3 -m venv .venv
        source .venv/bin/activate
        pip install -q -e ".[dev]"
        echo "   Created scraper-v2 venv with pip"
    fi
else
    echo "   scraper-v2 venv already exists"
fi
cd "$PROJECT_ROOT"

# 4. Frontend dependencies
echo ""
echo "4. Setting up frontend..."

cd "$PROJECT_ROOT/frontend"
rm -rf node_modules
npm install --silent
echo "   Frontend dependencies installed"

cd "$PROJECT_ROOT"

# 5. Find dev user for MCP testing
echo ""
echo "5. Finding dev user for MCP testing..."

source .env
export PGPASSWORD="$DB_PASSWORD"

DEV_EMAIL="daviscohen090@gmail.com"
USER_ID=$(psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "melting_v2_db" -tAc "
SELECT id FROM users WHERE email = '$DEV_EMAIL';
")

if [ -z "$USER_ID" ]; then
    echo "   WARNING: Dev user $DEV_EMAIL not found in database"
    echo "   You'll need to create a user and set MCP_USER_ID manually"
else
    USER_ID=$(echo "$USER_ID" | tr -d ' ')
    echo "   Found dev user: $DEV_EMAIL"
    echo "   User ID: $USER_ID"

    # Save user ID to .env if not already there
    if ! grep -q "MCP_USER_ID" .env; then
        echo "" >> .env
        echo "# Dev user for MCP testing" >> .env
        echo "MCP_USER_ID=$USER_ID" >> .env
        echo "   Added MCP_USER_ID to .env"
    fi
fi

echo ""
echo "6. Installing local harness (skips if repo not harnessed)..."
"$SCRIPT_DIR/../../scripts/harness/install.sh"

echo ""
echo "=== Setup Complete ==="
echo ""
echo "Next steps:"
echo "  1. Edit .env with your API keys (OPENAI_API_KEY, etc.)"
echo "  2. Edit services/scraper-v2/.env with matching secrets"
echo "  3. Run the dev server from Depot."
