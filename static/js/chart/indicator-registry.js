/**
 * StockPulse Pro — Indicator Registry & Configurable Picker System (Phase 4)
 */
const ChartIndicatorRegistry = {
    // Registry of available indicator types with default metadata
    definitions: {
        ema: {
            id: 'ema',
            name: 'Exponential Moving Average',
            shortName: 'EMA',
            category: 'Trend',
            type: 'overlay',
            defaultSettings: { period: 20, color: '#3b82f6', width: 2, style: 0 },
            calculate: (candles, opts) => window.Indicators ? window.Indicators.computeEma(candles, opts.period) : []
        },
        sma: {
            id: 'sma',
            name: 'Simple Moving Average',
            shortName: 'SMA',
            category: 'Trend',
            type: 'overlay',
            defaultSettings: { period: 50, color: '#f59e0b', width: 2, style: 0 },
            calculate: (candles, opts) => window.Indicators ? window.Indicators.computeSma(candles, opts.period) : []
        },
        vwap: {
            id: 'vwap',
            name: 'VWAP & Bands',
            shortName: 'VWAP',
            category: 'Volume',
            type: 'overlay',
            defaultSettings: { color: '#eab308', width: 2, showBands: true },
            calculate: (candles) => window.Indicators ? window.Indicators.computeVwap(candles) : null
        },
        bollinger: {
            id: 'bollinger',
            name: 'Bollinger Bands',
            shortName: 'BB',
            category: 'Volatility',
            type: 'overlay',
            defaultSettings: { period: 20, stdDev: 2, color: '#a855f7', width: 1 },
            calculate: (candles, opts) => window.Indicators ? window.Indicators.computeBollingerBands(candles, opts.period, opts.stdDev) : null
        },
        pivots: {
            id: 'pivots',
            name: 'Camarilla & Classic Pivots',
            shortName: 'Pivots',
            category: 'Support/Resistance',
            type: 'overlay',
            defaultSettings: { type: 'camarilla', color: '#ec4899' },
            calculate: (hlc) => window.Indicators ? window.Indicators.computePivots(hlc) : null
        },
        orb: {
            id: 'orb',
            name: 'ORB Strategy Levels',
            shortName: 'ORB',
            category: 'StockPulse Pro',
            type: 'overlay',
            defaultSettings: { color: '#3b82f6' }
        },
        rsi: {
            id: 'rsi',
            name: 'Relative Strength Index',
            shortName: 'RSI',
            category: 'Oscillators',
            type: 'subpane',
            defaultSettings: { period: 14, color: '#38bdf8', overbought: 70, oversold: 30 },
            calculate: (candles, opts) => window.Indicators ? window.Indicators.computeRsi(candles, opts.period) : []
        },
        macd: {
            id: 'macd',
            name: 'Moving Average Convergence Divergence',
            shortName: 'MACD',
            category: 'Oscillators',
            type: 'subpane',
            defaultSettings: { fast: 12, slow: 26, signal: 9, macdColor: '#3b82f6', signalColor: '#f59e0b' },
            calculate: (candles, opts) => window.Indicators ? window.Indicators.computeMacd(candles, opts.fast, opts.slow, opts.signal) : null
        },
        atr: {
            id: 'atr',
            name: 'Average True Range',
            shortName: 'ATR',
            category: 'Volatility',
            type: 'subpane',
            defaultSettings: { period: 14, color: '#ec4899' },
            calculate: (candles, opts) => window.Indicators ? window.Indicators.computeAtr(candles, opts.period) : []
        },
        adx: {
            id: 'adx',
            name: 'Average Directional Index',
            shortName: 'ADX',
            category: 'Trend',
            type: 'subpane',
            defaultSettings: { period: 14, color: '#f97316' },
            calculate: (candles, opts) => window.Indicators ? window.Indicators.computeAdx(candles, opts.period) : null
        }
    },

    // Concrete, user-selectable indicator instances. The picker renders this
    // catalog; activeIndicators below is the subset that is currently enabled.
    catalog: [
        { id: 'ema9', type: 'ema', name: 'EMA 9', category: 'Trend', settings: { period: 9, color: '#38bdf8', width: 1 } },
        { id: 'ema21', type: 'ema', name: 'EMA 21', category: 'Trend', settings: { period: 21, color: '#3b82f6', width: 2 } },
        { id: 'ema50', type: 'ema', name: 'EMA 50', category: 'Trend', settings: { period: 50, color: '#f59e0b', width: 2 } },
        { id: 'ema200', type: 'ema', name: 'EMA 200', category: 'Trend', settings: { period: 200, color: '#a855f7', width: 2 } },
        { id: 'sma20', type: 'sma', name: 'SMA 20', category: 'Trend', settings: { period: 20, color: '#22d3ee', width: 2 } },
        { id: 'sma50', type: 'sma', name: 'SMA 50', category: 'Trend', settings: { period: 50, color: '#f59e0b', width: 2 } },
        { id: 'vwap', type: 'vwap', name: 'VWAP & Bands', category: 'Volume', settings: { color: '#eab308', width: 2, showBands: true } },
        { id: 'bollinger', type: 'bollinger', name: 'Bollinger Bands', category: 'Volatility', settings: { period: 20, stdDev: 2, color: '#a855f7', width: 1 } },
        { id: 'rsi', type: 'rsi', name: 'RSI 14', category: 'Oscillators', settings: { period: 14, color: '#38bdf8' } },
        { id: 'macd', type: 'macd', name: 'MACD', category: 'Oscillators', settings: { fast: 12, slow: 26, signal: 9, macdColor: '#3b82f6', signalColor: '#f59e0b' } },
        { id: 'atr', type: 'atr', name: 'ATR 14', category: 'Volatility', settings: { period: 14, color: '#ec4899' } },
        { id: 'adx', type: 'adx', name: 'ADX 14', category: 'Trend', settings: { period: 14, color: '#f97316' } },
        { id: 'pivots', type: 'pivots', name: 'Camarilla / Classic Pivots', category: 'Support/Resistance', settings: { type: 'camarilla', color: '#ec4899' } },
        { id: 'orb', type: 'orb', name: 'ORB Strategy Levels', category: 'StockPulse Pro', settings: { color: '#3b82f6' } }
    ],

    // Presets / Templates
    templates: {
        Trend: ['ema9', 'ema21', 'ema50', 'ema200', 'volume'],
        Intraday: ['vwap', 'rsi', 'volume'],
        ORB: ['orb', 'vwap', 'ema9', 'rsi'],
        Minimal: ['sma50', 'volume']
    },

    // Active instances configured by user
    activeIndicators: [
        { id: 'ema9', type: 'ema', settings: { period: 9, color: '#38bdf8', width: 1 }, visible: true },
        { id: 'ema21', type: 'ema', settings: { period: 21, color: '#3b82f6', width: 2 }, visible: true },
        { id: 'ema50', type: 'ema', settings: { period: 50, color: '#f59e0b', width: 2 }, visible: true },
        { id: 'ema200', type: 'ema', settings: { period: 200, color: '#a855f7', width: 2 }, visible: true },
        { id: 'vwap', type: 'vwap', settings: { color: '#eab308', width: 2 }, visible: true },
        { id: 'pivots', type: 'pivots', settings: { type: 'camarilla', color: '#ec4899' }, visible: true },
        { id: 'orb', type: 'orb', settings: { color: '#3b82f6' }, visible: true }
    ],

    saveState() {
        if (window.ChartState) {
            ChartState.indicators = this.activeIndicators;
            ChartState.save();
        }
    }
};

window.ChartIndicatorRegistry = ChartIndicatorRegistry;
