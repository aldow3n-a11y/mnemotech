#!/usr/bin/env bash
# setup.sh — Mnemotech Setup Script
# Linux primary. Run once to install all dependencies.

set -e

echo ""
echo "🧠 Mnemotech Setup"
echo "─────────────────────────────────────"

# ── Python version check ──────────────────────────────────────────────────────
PYTHON=$(command -v python3 || command -v python)
if [ -z "$PYTHON" ]; then
    echo "❌ Python 3.9+ is required but not found."
    exit 1
fi

VERSION=$($PYTHON -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo "✓ Python $VERSION found at $PYTHON"

# ── Virtual environment ───────────────────────────────────────────────────────
if [ ! -d ".venv" ]; then
    echo "→ Creating virtual environment..."
    $PYTHON -m venv .venv
fi

source .venv/bin/activate
echo "✓ Virtual environment activated"

# ── Pip upgrade ───────────────────────────────────────────────────────────────
pip install --upgrade pip --quiet

# ── Install dependencies ──────────────────────────────────────────────────────
echo "→ Installing dependencies (this may take a few minutes on first run)..."
pip install -r requirements.txt

echo ""
echo "✅ All dependencies installed."

# ── Download embedding model ──────────────────────────────────────────────────
echo ""
echo "→ Pre-downloading embedding model (all-MiniLM-L6-v2)..."
$PYTHON -c "
from sentence_transformers import SentenceTransformer
print('  Downloading all-MiniLM-L6-v2...')
SentenceTransformer('all-MiniLM-L6-v2')
print('  ✓ Model ready.')
"

# ── Create default .env ───────────────────────────────────────────────────────
if [ ! -f ".env" ]; then
    cat > .env << 'EOF'
# Mnemotech Environment Configuration
# Edit these paths to point to your actual project locations.

MNEMOTECH_DB=./mnemotech.db
MNEMOTECH_CHROMA=./mnemotech_chroma
MNEMOTECH_EMBED_MODEL=all-MiniLM-L6-v2
EOF
    echo "✓ Created default .env file"
fi

# ── Create Antigravity MCP config ─────────────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_PYTHON="$SCRIPT_DIR/.venv/bin/python"

cat > antigravity_mcp.json << EOF
{
  "mcpServers": {
    "mnemotech": {
      "command": "$VENV_PYTHON",
      "args": ["$SCRIPT_DIR/server.py"],
      "env": {
        "MNEMOTECH_DB": "$SCRIPT_DIR/mnemotech.db",
        "MNEMOTECH_CHROMA": "$SCRIPT_DIR/mnemotech_chroma"
      }
    }
  }
}
EOF
echo "✓ Created antigravity_mcp.json (copy this config into Antigravity's MCP settings)"

# ── Launcher scripts ──────────────────────────────────────────────────────────
cat > mnemotech << 'LAUNCHER'
#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$DIR/.venv/bin/activate"
python "$DIR/cli.py" "$@"
LAUNCHER
chmod +x mnemotech
echo "✓ Created ./mnemotech CLI launcher"

echo ""
echo "─────────────────────────────────────"
echo "✅ Setup complete! Quick start:"
echo ""
echo "  # Index your Koda Robot project:"
echo "  ./mnemotech index /path/to/koda-robot --name koda"
echo ""
echo "  # Find dependency chain for a symbol:"
echo "  ./mnemotech chain MECANUM_SPEED"
echo ""
echo "  # See what breaks if you change a file:"
echo "  ./mnemotech impact Esp32Config.h"
echo ""
echo "  # Semantic search:"
echo "  ./mnemotech search 'how does the robot handle movement'"
echo ""
echo "  # For Antigravity: copy antigravity_mcp.json content"
echo "  # into Antigravity's MCP server settings."
echo ""
