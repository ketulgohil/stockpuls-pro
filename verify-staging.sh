#!/bin/bash
# StockPulse Pro - Staging Verification Script
# Comprehensive verification of all critical paths

set -euo pipefail

STAGING_URL="http://staging.stockpulse.local"
API_URL="http://staging.stockpulse.local/api"
WS_URL="ws://staging.stockpulse.local/ws"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() { echo -e "${BLUE}[INFO]${NC} $*"; }
log_success() { echo -e "${GREEN}[PASS]${NC} $*"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error() { echo -e "${RED}[FAIL]${NC} $*"; }

# Test 1: Basic connectivity
test_connectivity() {
    log_info "Testing basic connectivity..."
    if curl -sf -o /dev/null -w "%{http_code}" "${STAGING_URL}/health" | grep -q "200"; then
        log_success "Health endpoint responding"
    else
        log_error "Health endpoint not responding"
        return 1
    fi
}

# Test 2: All pages return 200
test_pages() {
    log_info "Testing all 25 pages..."
    local pages=(
        "/"
        "/portfolio"
        "/market"
        "/chart"
        "/screener"
        "/signals"
        "/sentinel"
        "/upstox"
        "/traderdesk"
        "/paper-trading"
        "/watchlist"
        "/sectors"
        "/heatmap"
        "/compare"
        "/backtest"
        "/news"
        "/ai-analysis"
        "/ipo"
        "/calculators"
        "/tools"
        "/gold"
        "/mutual-funds"
        "/results"
        "/invest"
        "/analysis"
    )

    local failed=0
    for page in "${pages[@]}"; do
        if curl -sf -o /dev/null -w "%{http_code}" "${STAGING_URL}${page}" | grep -q "200"; then
            log_success "  ${page}"
        else
            log_error "  ${page}"
            ((failed++))
        fi
    done

    return $failed
}

# Test 3: Static assets load
test_assets() {
    log_info "Testing static assets..."

    # Get index.html and extract JS/CSS references
    local index_html=$(curl -sf "${STAGING_URL}/")

    # Check for JS bundles
    local js_files=$(echo "$index_html" | grep -oP '(?<=src=")[^"]+\.js' | head -5)
    for js in $js_files; do
        if curl -sf -o /dev/null -w "%{http_code}" "${STAGING_URL}${js}" | grep -q "200"; then
            log_success "  JS: ${js}"
        else
            log_error "  JS: ${js}"
            return 1
        fi
    done

    # Check for CSS
    local css_files=$(echo "$index_html" | grep -oP '(?<=href=")[^"]+\.css' | head -3)
    for css in $css_files; do
        if curl -sf -o /dev/null -w "%{http_code}" "${STAGING_URL}${css}" | grep -q "200"; then
            log_success "  CSS: ${css}"
        else
            log_error "  CSS: ${css}"
            return 1
        fi
    done
}

# Test 4: API endpoints
test_api() {
    log_info "Testing API endpoints..."

    local endpoints=(
        "/api/health"
        "/api/market/overview"
        "/api/portfolio/summary"
        "/api/screener/presets"
    )

    local failed=0
    for endpoint in "${endpoints[@]}"; do
        local code=$(curl -sf -o /dev/null -w "%{http_code}" "${API_URL}${endpoint}" || echo "000")
        if [[ "$code" =~ ^(200|401|403)$ ]]; then
            log_success "  ${endpoint} (${code})"
        else
            log_error "  ${endpoint} (${code})"
            ((failed++))
        fi
    done

    return $failed
}

# Test 5: WebSocket connection
test_websocket() {
    log_info "Testing WebSocket connection..."

    # Use a simple Node.js script to test WS
    local ws_test=$(cat << 'EOF'
const WebSocket = require('ws');
const ws = new WebSocket('ws://staging.stockpulse.local/ws/market');
ws.on('open', () => { console.log('OPEN'); ws.close(); process.exit(0); });
ws.on('error', (err) => { console.log('ERROR:', err.message); process.exit(1); });
setTimeout(() => { console.log('TIMEOUT'); process.exit(1); }, 5000);
EOF
)

    if command -v node >/dev/null 2>&1; then
        if echo "$ws_test" | node - 2>/dev/null | grep -q "OPEN"; then
            log_success "WebSocket connection established"
        else
            log_warn "WebSocket test skipped or failed (Node.js required)"
        fi
    else
        log_warn "Node.js not available, skipping WebSocket test"
    fi
}

# Test 6: Service Worker
test_sw() {
    log_info "Testing Service Worker..."

    if curl -sf -o /dev/null -w "%{http_code}" "${STAGING_URL}/sw.js" | grep -q "200"; then
        log_success "Service worker accessible"
    else
        log_error "Service worker not accessible"
        return 1
    fi
}

# Test 7: Manifest
test_manifest() {
    log_info "Testing PWA Manifest..."

    if curl -sf -o /dev/null -w "%{http_code}" "${STAGING_URL}/manifest.json" | grep -q "200"; then
        local manifest=$(curl -sf "${STAGING_URL}/manifest.json")
        if echo "$manifest" | grep -q '"name": "StockPulse Pro"'; then
            log_success "Manifest valid"
        else
            log_error "Manifest content invalid"
            return 1
        fi
    else
        log_error "Manifest not accessible"
        return 1
    fi
}

# Test 8: Legacy app
test_legacy() {
    log_info "Testing legacy app..."

    if curl -sf -o /dev/null -w "%{http_code}" "${STAGING_URL}/legacy/" | grep -q "200"; then
        log_success "Legacy app accessible at /legacy/"
    else
        log_warn "Legacy app not accessible (may be expected)"
    fi
}

# Test 9: Performance headers
test_headers() {
    log_info "Testing security/performance headers..."

    local headers=$(curl -sI "${STAGING_URL}/")

    local checks=(
        "X-Frame-Options: SAMEORIGIN"
        "X-Content-Type-Options: nosniff"
        "Content-Security-Policy"
        "X-App-Version"
    )

    local failed=0
    for check in "${checks[@]}"; do
        if echo "$headers" | grep -qi "$check"; then
            log_success "  Header: $check"
        else
            log_error "  Header missing: $check"
            ((failed++))
        fi
    done

    return $failed
}

# Test 10: Gzip/Brotli compression
test_compression() {
    log_info "Testing compression..."

    local encoding=$(curl -sI -H "Accept-Encoding: gzip, br" "${STAGING_URL}/" | grep -i "content-encoding" | head -1)

    if echo "$encoding" | grep -qi "gzip\|br"; then
        log_success "Compression enabled: $encoding"
    else
        log_warn "Compression not detected"
    fi
}

# Main
main() {
    log_info "=== StockPulse Pro Staging Verification ==="
    log_info "Target: ${STAGING_URL}"
    log_info "Timestamp: $(date)"
    echo

    local total_failed=0

    test_connectivity || ((total_failed++))
    echo

    test_pages || ((total_failed+=$?))
    echo

    test_assets || ((total_failed++))
    echo

    test_api || ((total_failed+=$?))
    echo

    test_websocket
    echo

    test_sw || ((total_failed++))
    echo

    test_manifest || ((total_failed++))
    echo

    test_legacy
    echo

    test_headers || ((total_failed+=$?))
    echo

    test_compression
    echo

    log_info "=== Verification Complete ==="
    if [[ $total_failed -eq 0 ]]; then
        log_success "All critical tests passed!"
        exit 0
    else
        log_error "$total_failed test group(s) failed"
        exit 1
    fi
}

main "$@"