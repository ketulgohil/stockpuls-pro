#!/bin/bash
# StockPulse Pro - Development Startup Script
# Starts both backend (FastAPI) and frontend (Vite) servers

set -e

PROJECT_ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND_DIR="$PROJECT_ROOT"
FRONTEND_DIR="$PROJECT_ROOT/frontend"

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

log() {
    echo -e "${BLUE}[$(date '+%H:%M:%S')]${NC} $1"
}

success() {
    echo -e "${GREEN}[$(date '+%H:%M:%S')]${NC} $1"
}

warn() {
    echo -e "${YELLOW}[$(date '+%H:%M:%S')]${NC} $1"
}

error() {
    echo -e "${RED}[$(date '+%H:%M:%S')]${NC} $1"
}

# Cleanup function
cleanup() {
    log "Shutting down servers..."
    # Kill all child processes
    pkill -P $$ 2>/dev/null || true
    # Also kill any uvicorn/vite processes on our ports
    lsof -ti:8000 | xargs kill -9 2>/dev/null || true
    lsof -ti:5173 | xargs kill -9 2>/dev/null || true
    exit 0
}

trap cleanup SIGINT SIGTERM EXIT

log "Starting StockPulse Pro development environment..."

# Check if virtual environment exists
if [ ! -d "$PROJECT_ROOT/venv" ]; then
    warn "Virtual environment not found. Creating one..."
    if command -v python3.12 >/dev/null 2>&1; then
        python3.12 -m venv "$PROJECT_ROOT/venv"
    else
        python3 -m venv "$PROJECT_ROOT/venv"
    fi
fi

# Activate virtual environment
source "$PROJECT_ROOT/venv/bin/activate"

# Install/update backend dependencies
log "Checking backend dependencies..."
pip install -q -r "$BACKEND_DIR/requirements.txt" 2>/dev/null

# Install frontend dependencies if needed
if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
    log "Installing frontend dependencies..."
    cd "$FRONTEND_DIR" && npm install --legacy-peer-deps 2>/dev/null
fi

# Kill any existing processes on our ports
lsof -ti:8000 | xargs kill -9 2>/dev/null || true
lsof -ti:5173 | xargs kill -9 2>/dev/null || true
sleep 1

# Start backend
log "Starting backend server on http://localhost:8000..."
cd "$BACKEND_DIR"
python3 -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload &
BACKEND_PID=$!

# Wait for backend to be ready
log "Waiting for backend to be ready..."
for i in {1..30}; do
    if curl -s http://localhost:8000/api/market > /dev/null 2>&1; then
        success "Backend is ready!"
        break
    fi
    if [ $i -eq 30 ]; then
        error "Backend failed to start in time"
        exit 1
    fi
    sleep 1
done

# Start frontend
log "Starting frontend server on http://localhost:5173..."
cd "$FRONTEND_DIR"
npm run dev -- --host 0.0.0.0 --port 5173 &
FRONTEND_PID=$!

# Wait for frontend to be ready
log "Waiting for frontend to be ready..."
for i in {1..30}; do
    if curl -s http://localhost:5173 > /dev/null 2>&1; then
        success "Frontend is ready!"
        break
    fi
    if [ $i -eq 30 ]; then
        error "Frontend failed to start in time"
        exit 1
    fi
    sleep 1
done

echo ""
success "🚀 StockPulse Pro is running!"
echo -e "   ${BLUE}Frontend:${NC} http://localhost:5173"
echo -e "   ${BLUE}Backend API:${NC} http://localhost:8000"
echo -e "   ${BLUE}API Docs:${NC} http://localhost:8000/docs"
echo ""
log "Press Ctrl+C to stop all servers"

# Wait for processes
wait $BACKEND_PID $FRONTEND_PID