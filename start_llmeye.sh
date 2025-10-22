#!/bin/bash
# LLMEye Startup Script
# Simple, consolidated script for starting LLMEye monitoring

set -e

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

echo "🔍 LLMEye - Local LLM Performance Monitor"
echo "=========================================="
echo ""

# Parse command line arguments
MODE="simple"
TRANSPARENT=false

while [[ $# -gt 0 ]]; do
    case $1 in
        --transparent)
            TRANSPARENT=true
            shift
            ;;
        --help|-h)
            echo "Usage: $0 [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --transparent    Enable transparent proxy mode (no IDE reconfiguration)"
            echo "                   Requires sudo for port forwarding setup"
            echo "  --help, -h       Show this help message"
            echo ""
            echo "Simple mode (default):"
            echo "  - Ollama runs on :11434 (default)"
            echo "  - LLMEye proxy on :11435"
            echo "  - Configure your IDE to use http://localhost:11435"
            echo ""
            echo "Transparent mode (--transparent):"
            echo "  - Ollama moved to :11400"
            echo "  - LLMEye proxy on :11434"
            echo "  - No IDE configuration needed!"
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            echo "Use --help for usage information"
            exit 1
            ;;
    esac
done

# Check if Python venv exists, create if needed
if [ ! -d "venv" ]; then
    echo "📦 Creating Python virtual environment..."
    python3 -m venv venv
    echo ""
fi

# Activate venv
source venv/bin/activate

# Check if dependencies are installed
if ! python -c "import aiohttp" 2>/dev/null; then
    echo "📦 Installing dependencies..."
    pip install -q -r requirements.txt
    echo "✓ Dependencies installed"
    echo ""
fi

# Check if Ollama is installed
if ! command -v ollama &> /dev/null; then
    echo "❌ Error: Ollama not found"
    echo "Please install Ollama from https://ollama.ai"
    exit 1
fi

if [ "$TRANSPARENT" = true ]; then
    echo "Mode: Transparent Proxy (no IDE changes needed)"
    echo "─────────────────────────────────────────────"
    echo ""

    # Check OS compatibility
    if [[ "$OSTYPE" != "darwin"* ]]; then
        echo "⚠️  Transparent mode currently only supports macOS"
        echo "For Linux, manually configure iptables:"
        echo "  sudo iptables -t nat -A OUTPUT -p tcp --dport 11434 -j REDIRECT --to-port 11435"
        exit 1
    fi

    # Stop Ollama if running on 11434
    if lsof -Pi :11434 -sTCP:LISTEN -t >/dev/null 2>&1 ; then
        echo "⚠️  Stopping Ollama on port 11434..."
        pkill -f "ollama serve" || true
        sleep 2
    fi

    # Start Ollama on port 11400
    if ! lsof -Pi :11400 -sTCP:LISTEN -t >/dev/null 2>&1 ; then
        echo "Starting Ollama on port 11400..."
        OLLAMA_HOST=0.0.0.0:11400 nohup ollama serve > /tmp/ollama.log 2>&1 &
        sleep 3

        if ! lsof -Pi :11400 -sTCP:LISTEN -t >/dev/null 2>&1 ; then
            echo "❌ Failed to start Ollama on port 11400"
            echo "   Check /tmp/ollama.log for details"
            exit 1
        fi
        echo "✓ Ollama running on port 11400"
    else
        echo "✓ Ollama already running on port 11400"
    fi

    echo ""
    echo "Configuration:"
    echo "  • Ollama backend:  http://localhost:11400"
    echo "  • LLMEye proxy:    http://localhost:11434"
    echo "  • Your IDE/apps:   Keep using :11434 (no changes!)"
    echo ""
    echo "Starting LLMEye dashboard..."
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""

    # Cleanup function
    cleanup() {
        echo ""
        echo "🧹 Cleaning up..."
        pkill -f "ollama serve" 2>/dev/null || true
        echo "To restart Ollama normally:"
        echo "  ollama serve"
    }
    trap cleanup EXIT

    # Start LLMEye on the standard port
    python llmeye.py --ollama-host http://localhost:11400 --proxy-port 11434

else
    echo "Mode: Simple (requires IDE configuration)"
    echo "──────────────────────────────────────────"
    echo ""

    # Check if Ollama is running
    if ! lsof -Pi :11434 -sTCP:LISTEN -t >/dev/null 2>&1 ; then
        echo "⚠️  Ollama is not running on port 11434"
        echo "Starting Ollama..."
        nohup ollama serve > /tmp/ollama.log 2>&1 &
        sleep 3

        if ! lsof -Pi :11434 -sTCP:LISTEN -t >/dev/null 2>&1 ; then
            echo "❌ Failed to start Ollama"
            echo "   Try manually: ollama serve"
            exit 1
        fi
        echo "✓ Ollama started"
    else
        echo "✓ Ollama running on port 11434"
    fi

    echo ""
    echo "Configuration:"
    echo "  • Ollama:       http://localhost:11434"
    echo "  • LLMEye proxy: http://localhost:11435"
    echo ""
    echo "⚠️  IMPORTANT: Configure your IDE to use http://localhost:11435"
    echo ""
    echo "Starting LLMEye dashboard..."
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""

    # Start LLMEye
    python llmeye.py --ollama-host http://localhost:11434 --proxy-port 11435
fi
