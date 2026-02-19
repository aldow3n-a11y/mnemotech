#!/usr/bin/env bash
# setup_qmd.sh — QMD + Bun Installation Script
# Installs Bun (JS runtime) and QMD (OpenClaw's markdown memory engine)
# Then wires QMD into Mnemotech.

set -e

echo ""
echo "🧠 Mnemotech × QMD Setup"
echo "─────────────────────────────────────────────"

# ── Check OS ──────────────────────────────────────────────────────────────────
OS="$(uname -s)"
ARCH="$(uname -m)"
echo "→ Detected OS: $OS / $ARCH"

# ── Step 1: Install Bun ───────────────────────────────────────────────────────
if command -v bun &>/dev/null; then
    BUN_VERSION=$(bun --version 2>/dev/null || echo "unknown")
    echo "✓ Bun already installed (v$BUN_VERSION)"
else
    echo ""
    echo "→ Installing Bun..."
    curl -fsSL https://bun.sh/install | bash

    # Add to current session PATH
    export BUN_INSTALL="$HOME/.bun"
    export PATH="$BUN_INSTALL/bin:$PATH"

    if command -v bun &>/dev/null; then
        echo "✓ Bun installed: $(bun --version)"
    else
        echo "❌ Bun installation failed."
        echo "   Try manually: curl -fsSL https://bun.sh/install | bash"
        echo "   Then re-run this script."
        exit 1
    fi
fi

# Ensure bun is on PATH for the rest of this script
export BUN_INSTALL="$HOME/.bun"
export PATH="$BUN_INSTALL/bin:$PATH"

# ── Step 2: Install QMD ───────────────────────────────────────────────────────
if command -v qmd &>/dev/null; then
    echo "✓ QMD already installed"
else
    echo ""
    echo "→ Installing QMD via Bun..."
    bun install -g qmd

    if command -v qmd &>/dev/null; then
        echo "✓ QMD installed: $(qmd --version 2>/dev/null || echo 'ok')"
    else
        # Try finding it in bun global bin
        QMD_BIN="$HOME/.bun/bin/qmd"
        if [ -f "$QMD_BIN" ]; then
            echo "✓ QMD installed at $QMD_BIN"
        else
            echo "❌ QMD installation failed."
            echo "   Try manually: bun install -g qmd"
            exit 1
        fi
    fi
fi

# ── Step 3: Resolve paths ─────────────────────────────────────────────────────
BUN_BIN=$(command -v bun || echo "$HOME/.bun/bin/bun")
QMD_BIN=$(command -v qmd || echo "$HOME/.bun/bin/qmd")
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPENCLAW_BASE="$HOME/.openclaw/agents"

echo ""
echo "→ Paths resolved:"
echo "   Bun:         $BUN_BIN"
echo "   QMD:         $QMD_BIN"
echo "   OpenClaw:    $OPENCLAW_BASE"
echo "   Mnemotech:   $SCRIPT_DIR"

# ── Step 4: Discover OpenClaw agents ─────────────────────────────────────────
echo ""
if [ -d "$OPENCLAW_BASE" ]; then
    AGENT_COUNT=$(find "$OPENCLAW_BASE" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')
    echo "✓ OpenClaw base found. Agents discovered: $AGENT_COUNT"

    # Init QMD index for each agent's qmd directory
    for agent_dir in "$OPENCLAW_BASE"/*/; do
        QMD_DIR="$agent_dir/qmd"
        if [ -d "$QMD_DIR" ]; then
            AGENT_ID=$(basename "$agent_dir")
            echo "  → Indexing QMD for agent: $AGENT_ID"
            "$QMD_BIN" index "$QMD_DIR" 2>/dev/null || echo "    (index will build on first use)"

            # Create mnemotech sub-collection
            MNEMO_COLLECTION="$QMD_DIR/mnemotech"
            mkdir -p "$MNEMO_COLLECTION"
            echo "  ✓ Created mnemotech collection at $MNEMO_COLLECTION"
        fi
    done
else
    echo "⚠️  OpenClaw base not found at $OPENCLAW_BASE"
    echo "   QMD memory will write to ./qmd_memory/mnemotech instead."
    mkdir -p "./qmd_memory/mnemotech"
    OPENCLAW_BASE="$(pwd)"
fi

# ── Step 5: Update .env ───────────────────────────────────────────────────────
echo ""
ENV_FILE="$SCRIPT_DIR/.env"

# Remove old QMD lines if present
if [ -f "$ENV_FILE" ]; then
    grep -v "^BUN_PATH\|^QMD_PATH\|^MNEMOTECH_OPENCLAW\|^MNEMOTECH_AGENT_ID" "$ENV_FILE" > "$ENV_FILE.tmp"
    mv "$ENV_FILE.tmp" "$ENV_FILE"
fi

cat >> "$ENV_FILE" << EOF

# QMD Integration (added by setup_qmd.sh)
BUN_PATH=$BUN_BIN
QMD_PATH=$QMD_BIN
MNEMOTECH_OPENCLAW=$OPENCLAW_BASE
# MNEMOTECH_AGENT_ID=your-agent-id-here   # Uncomment to pin to a specific agent
EOF

echo "✓ Updated .env with QMD paths"

# ── Step 6: Update Antigravity MCP config ─────────────────────────────────────
VENV_PYTHON="$SCRIPT_DIR/.venv/bin/python"

cat > "$SCRIPT_DIR/antigravity_mcp.json" << EOF
{
  "mcpServers": {
    "mnemotech": {
      "command": "$VENV_PYTHON",
      "args": [
        "$SCRIPT_DIR/server.py",
        "--openclaw", "$OPENCLAW_BASE"
      ],
      "env": {
        "MNEMOTECH_DB":       "$SCRIPT_DIR/mnemotech.db",
        "MNEMOTECH_CHROMA":   "$SCRIPT_DIR/mnemotech_chroma",
        "MNEMOTECH_OPENCLAW": "$OPENCLAW_BASE",
        "BUN_PATH":           "$BUN_BIN",
        "QMD_PATH":           "$QMD_BIN"
      }
    }
  }
}
EOF

echo "✓ Updated antigravity_mcp.json with QMD paths"

# ── Step 7: Shell profile update ─────────────────────────────────────────────
echo ""
PROFILE_LINE='export PATH="$HOME/.bun/bin:$PATH"'
for PROFILE in "$HOME/.bashrc" "$HOME/.zshrc" "$HOME/.profile"; do
    if [ -f "$PROFILE" ] && ! grep -q ".bun/bin" "$PROFILE" 2>/dev/null; then
        echo "$PROFILE_LINE" >> "$PROFILE"
        echo "✓ Added Bun to PATH in $PROFILE"
    fi
done

# ── Done ──────────────────────────────────────────────────────────────────────
echo ""
echo "─────────────────────────────────────────────"
echo "✅ QMD setup complete! New capabilities:"
echo ""
echo "  # Unified search (code + memory):"
echo "  @mnemotech unified_search: mecanum wheel strafing"
echo ""
echo "  # Code + past decisions in one call:"
echo "  @mnemotech code_and_context: MECANUM_SPEED"
echo ""
echo "  # Save a debugging session:"
echo "  @mnemotech save_debug_session ..."
echo ""
echo "  # Recall past decisions:"
echo "  @mnemotech recall_decisions: motor control approach"
echo ""
echo "  # Snapshot project to memory:"
echo "  @mnemotech snapshot_project koda"
echo ""
echo "  Restart Antigravity and re-paste antigravity_mcp.json"
echo "  into Settings → MCP Servers."
echo ""
echo "  If 'bun' isn't found in new terminals, run:"
echo "  source ~/.bashrc   (or ~/.zshrc)"
echo ""
