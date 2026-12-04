/**
 * StockPulse Pro — Chart State Management (TradingView-style Workspace)
 */
// Allowed values for persisted fields. Anything outside these is discarded
// (falls back to the current/default value) instead of being assigned.
// Resolution keys MUST match the data-tf values on the timeframe buttons in
// static/index.html (1d, 5d, 1wk, 1mo, 3m, 6m, 1y, 5m, 15m, 30m, 1h).
const CHART_STATE_RESOLUTIONS = ['1d', '5d', '1wk', '1mo', '3m', '6m', '1y', '5m', '15m', '30m', '1h'];
const CHART_STATE_CHART_TYPES = ['candles', 'line', 'area', 'bars', 'heikin-ashi'];
const CHART_STATE_SYMBOL_RE = /^[A-Z0-9&\-^]{1,20}(\.(NS|BO))?$/;

// A persisted visible range is {from, to} fractional indices — both finite
// numbers. Anything else is rejected.
function isValidChartStateRange(value) {
    return !!value
        && typeof value === 'object'
        && Number.isFinite(value.from)
        && Number.isFinite(value.to);
}

// Convert the old boolean indicator map (ema9: true, vwap: true, ...) into
// the instance array used by ChartIndicatorRegistry.activeIndicators.
function chartStateLegacyIndicatorsToInstances(map) {
    const out = [];
    const push = (id, type, settings) => out.push({ id, type, settings, visible: true });
    Object.keys(map || {}).forEach(key => {
        if (!map[key]) return;
        const ema = /^ema(\d+)$/.exec(key);
        if (ema) { push(key, 'ema', { period: Number(ema[1]), color: '#3b82f6', width: 2 }); return; }
        if (key === 'sma50') { push('sma50', 'sma', { period: 50, color: '#f59e0b', width: 2 }); return; }
        if (key === 'vwap') { push('vwap', 'vwap', { color: '#eab308', width: 2, showBands: true }); return; }
        if (key === 'bollinger') { push('bollinger', 'bollinger', { period: 20, stdDev: 2, color: '#a855f7', width: 1 }); return; }
        if (key === 'rsi') { push('rsi', 'rsi', { period: 14, color: '#38bdf8' }); return; }
        if (key === 'macd') { push('macd', 'macd', { fast: 12, slow: 26, signal: 9 }); return; }
        if (key === 'pivots') { push('pivots', 'pivots', { type: 'camarilla', color: '#ec4899' }); return; }
        if (key === 'orb') { push('orb', 'orb', { color: '#3b82f6' }); return; }
    });
    return out;
}

const ChartState = {
    symbol: 'RELIANCE.NS',
    resolution: '1d',
    chartType: 'candles',
    indicators: [],
    drawings: [],
    theme: 'dark',
    sidebarWatchlist: true,
    sidebarContext: false,
    // Phase 3: Crosshair, legend, navigation state
    crosshair: {
        lockScale: false,
        visibleLogicalRange: null,
        showLegend: true
    },

    load() {
        try {
            const saved = localStorage.getItem('stockpulse_chart_workspace');
            if (!saved) return;
            const parsed = JSON.parse(saved);
            if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
                console.warn('Chart workspace state malformed — resetting.');
                this.clear();
                return;
            }

            // Whitelist restore: only known keys with valid types are applied.
            // Never blindly Object.assign a stored payload into the workspace —
            // a corrupted or hand-edited localStorage value could otherwise
            // inject unexpected properties (or functions) into this object.
            if (typeof parsed.symbol === 'string' && CHART_STATE_SYMBOL_RE.test(parsed.symbol)) {
                this.symbol = parsed.symbol;
            }
            if (typeof parsed.resolution === 'string' && CHART_STATE_RESOLUTIONS.includes(parsed.resolution)) {
                this.resolution = parsed.resolution;
            }
            if (typeof parsed.chartType === 'string' && CHART_STATE_CHART_TYPES.includes(parsed.chartType)) {
                this.chartType = parsed.chartType;
            }
            let indicatorsRestored = false;
            if (Array.isArray(parsed.indicators)) {
                this.indicators = parsed.indicators
                    .filter(i => i && typeof i === 'object' && typeof i.type === 'string')
                    .map(i => ({
                        id: typeof i.id === 'string' ? i.id : i.type,
                        type: i.type,
                        settings: (i.settings && typeof i.settings === 'object' && !Array.isArray(i.settings))
                            ? Object.assign({}, i.settings)
                            : {},
                        visible: i.visible !== false
                    }));
                indicatorsRestored = true;
            } else if (parsed.indicators && typeof parsed.indicators === 'object') {
                this.indicators = chartStateLegacyIndicatorsToInstances(parsed.indicators);
                indicatorsRestored = true;
            }
            if (Array.isArray(parsed.drawings)) {
                this.drawings = parsed.drawings.filter(d => d && typeof d === 'object');
            }
            if (parsed.theme === 'dark' || parsed.theme === 'light') {
                this.theme = parsed.theme;
            }
            if (parsed.crosshair && typeof parsed.crosshair === 'object' && !Array.isArray(parsed.crosshair)) {
                if (typeof parsed.crosshair.lockScale === 'boolean') {
                    this.crosshair.lockScale = parsed.crosshair.lockScale;
                }
                if (parsed.crosshair.visibleLogicalRange === null || isValidChartStateRange(parsed.crosshair.visibleLogicalRange)) {
                    this.crosshair.visibleLogicalRange = parsed.crosshair.visibleLogicalRange;
                }
                if (typeof parsed.crosshair.showLegend === 'boolean') {
                    this.crosshair.showLegend = parsed.crosshair.showLegend;
                }
            }
            if (indicatorsRestored && window.ChartIndicatorRegistry) {
                window.ChartIndicatorRegistry.activeIndicators = this.indicators;
            }
        } catch (e) {
            console.error('Failed to load chart workspace state:', e);
            // Corrupted payload — drop it so the next save starts clean.
            this.clear();
        }
    },

    clear() {
        try {
            localStorage.removeItem('stockpulse_chart_workspace');
        } catch (e) {
            console.error('Failed to clear chart workspace state:', e);
        }
    },

    save() {
        try {
            // The registry owns the live indicator list; persist its snapshot.
            if (window.ChartIndicatorRegistry && Array.isArray(window.ChartIndicatorRegistry.activeIndicators)) {
                this.indicators = window.ChartIndicatorRegistry.activeIndicators;
            }
            localStorage.setItem('stockpulse_chart_workspace', JSON.stringify({
                symbol: this.symbol,
                resolution: this.resolution,
                chartType: this.chartType,
                indicators: this.indicators,
                drawings: this.drawings,
                theme: this.theme,
                crosshair: this.crosshair
            }));
        } catch (e) {
            console.error('Failed to save chart workspace state:', e);
        }
    }
};

window.ChartState = ChartState;
