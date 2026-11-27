#!/bin/bash
# StockPulse Pro - Staging Deployment Script
# Usage: ./deploy-staging.sh [--rollback]

set -euo pipefail

# Configuration
PROJECT_ROOT="/var/www/html/stockpuls-pro"
FRONTEND_DIR="${PROJECT_ROOT}/frontend"
DIST_DIR="${FRONTEND_DIR}/dist"
NGINX_CONF="${PROJECT_ROOT}/nginx-staging.conf"
NGINX_SITES="/etc/nginx/sites-available"
NGINX_ENABLED="/etc/nginx/sites-enabled"
BACKUP_DIR="${PROJECT_ROOT}/backups"
TIMESTAMP=$(date +%Y%m%d-%H%M%S)

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() { echo -e "${BLUE}[INFO]${NC} $*"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $*"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }

# Check if running as root for nginx operations
check_root() {
    if [[ $EUID -ne 0 ]]; then
        log_warn "Not running as root. Nginx operations will require sudo."
        SUDO="sudo"
    else
        SUDO=""
    fi
}

# Build frontend
build_frontend() {
    log_info "Building frontend..."
    cd "${FRONTEND_DIR}"

    # Clean previous build
    rm -rf "${DIST_DIR}"

    # Install dependencies if needed
    if [[ ! -d "node_modules" ]]; then
        log_info "Installing dependencies..."
        npm ci --legacy-peer-deps
    fi

    # Build
    npm run build

    # Verify build
    if [[ ! -f "${DIST_DIR}/index.html" ]]; then
        log_error "Build failed - index.html not found"
        exit 1
    fi

    log_success "Frontend built successfully"
}

# Deploy nginx config
deploy_nginx() {
    log_info "Deploying nginx configuration..."

    # Backup current config
    if [[ -f "${NGINX_ENABLED}/stockpulse-staging" ]]; then
        ${SUDO} cp "${NGINX_ENABLED}/stockpulse-staging" "${BACKUP_DIR}/nginx-staging-${TIMESTAMP}.conf"
        log_info "Backed up current nginx config"
    fi

    # Copy new config
    ${SUDO} cp "${NGINX_CONF}" "${NGINX_SITES}/stockpulse-staging"

    # Enable site
    ${SUDO} ln -sf "${NGINX_SITES}/stockpulse-staging" "${NGINX_ENABLED}/stockpulse-staging"

    # Test nginx config
    if ${SUDO} nginx -t; then
        log_success "Nginx configuration test passed"
    else
        log_error "Nginx configuration test failed"
        exit 1
    fi

    # Reload nginx
    ${SUDO} systemctl reload nginx
    log_success "Nginx reloaded"
}

# Deploy frontend files
deploy_frontend() {
    log_info "Deploying frontend files..."

    # Create backup of current dist
    if [[ -d "/var/www/html/stockpuls-pro/frontend/dist" ]]; then
        ${SUDO} mkdir -p "${BACKUP_DIR}"
        ${SUDO} cp -r "${DIST_DIR}" "${BACKUP_DIR}/dist-${TIMESTAMP}"
        log_info "Backed up current dist to ${BACKUP_DIR}/dist-${TIMESTAMP}"
    fi

    # Copy new build
    ${SUDO} mkdir -p /var/www/html/stockpuls-pro/frontend
    ${SUDO} cp -r "${DIST_DIR}" /var/www/html/stockpuls-pro/frontend/

    # Set permissions
    ${SUDO} chown -R www-data:www-data /var/www/html/stockpuls-pro/frontend/dist
    ${SUDO} chmod -R 755 /var/www/html/stockpuls-pro/frontend/dist

    log_success "Frontend deployed"
}

# Health check
health_check() {
    log_info "Running health checks..."

    local max_attempts=10
    local attempt=1

    while [[ $attempt -le $max_attempts ]]; do
        if curl -sf -o /dev/null -w "%{http_code}" http://staging.stockpulse.local/health | grep -q "200"; then
            log_success "Health check passed"
            return 0
        fi

        log_warn "Health check attempt $attempt/$max_attempts failed, retrying in 3s..."
        sleep 3
        ((attempt++))
    done

    log_error "Health check failed after $max_attempts attempts"
    return 1
}

# Smoke test critical paths
smoke_test() {
    log_info "Running smoke tests..."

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
        if curl -sf -o /dev/null -w "%{http_code}" "http://staging.stockpulse.local${page}" | grep -q "200"; then
            log_success "  ${page} - OK"
        else
            log_error "  ${page} - FAILED"
            ((failed++))
        fi
    done

    if [[ $failed -eq 0 ]]; then
        log_success "All smoke tests passed"
        return 0
    else
        log_error "$failed smoke test(s) failed"
        return 1
    fi
}

# Rollback function
rollback() {
    log_warn "Initiating rollback..."

    # Find latest backup
    local latest_backup=$(${SUDO} ls -dt "${BACKUP_DIR}/dist-"* 2>/dev/null | head -1)
    local latest_nginx=$(${SUDO} ls -dt "${BACKUP_DIR}/nginx-staging-"* 2>/dev/null | head -1)

    if [[ -z "$latest_backup" ]]; then
        log_error "No backup found for rollback"
        exit 1
    fi

    # Restore frontend
    ${SUDO} rm -rf /var/www/html/stockpuls-pro/frontend/dist
    ${SUDO} cp -r "${latest_backup}" /var/www/html/stockpuls-pro/frontend/dist
    ${SUDO} chown -R www-data:www-data /var/www/html/stockpuls-pro/frontend/dist

    # Restore nginx config
    if [[ -n "$latest_nginx" ]]; then
        ${SUDO} cp "${latest_nginx}" "${NGINX_SITES}/stockpulse-staging"
        ${SUDO} nginx -t && ${SUDO} systemctl reload nginx
    fi

    log_success "Rollback completed from ${latest_backup}"
}

# Main
main() {
    log_info "Starting StockPulse Pro staging deployment..."
    log_info "Timestamp: ${TIMESTAMP}"

    check_root

    # Create backup directory
    ${SUDO} mkdir -p "${BACKUP_DIR}"

    # Check for rollback flag
    if [[ "${1:-}" == "--rollback" ]]; then
        rollback
        exit 0
    fi

    # Deployment steps
    build_frontend
    deploy_nginx
    deploy_frontend

    # Wait for nginx to settle
    sleep 2

    # Health checks
    if ! health_check; then
        log_error "Health check failed, initiating rollback..."
        rollback
        exit 1
    fi

    # Smoke tests
    if ! smoke_test; then
        log_error "Smoke tests failed, initiating rollback..."
        rollback
        exit 1
    fi

    log_success "Staging deployment completed successfully!"
    log_info "Staging URL: http://staging.stockpulse.local"
    log_info "Legacy URL: http://staging.stockpulse.local/legacy/"
    log_info "Rollback: ./deploy-staging.sh --rollback"
}

main "$@"