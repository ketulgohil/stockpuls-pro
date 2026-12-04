/**
 * StockPulse Pro — Chart Controller (Unified TradingView Workspace Engine)
 */
class ChartController {
    constructor(containerId) {
        this.containerId = containerId;
        this.container = null;
        this.chart = null;
        this.candleSeries = null;
        this.volumeSeries = null;
        this.indicatorSeries = {};
        this.drawingLines = [];
        this.loadingLock = false;
        this.resizeObserver = null;
        this.currentCandles = [];
        this.currentVolumes = [];
        this.chartType = 'candles';
        this._lastIndicatorRefresh = 0;
    }

    init() {
        console.log('[ChartController.init] Starting, containerId:', this.containerId);
        this.container = document.getElementById(this.containerId);
        console.log('[ChartController.init] Container found:', !!this.container);
        if (!this.container) {
            console.error('[ChartController.init] Container not found!');
            return;
        }
        console.log('[ChartController.init] Container dimensions:', this.container.clientWidth, 'x', this.container.clientHeight);
        if (typeof LightweightCharts === 'undefined') {
            console.error('[ChartController.init] LightweightCharts not loaded!');
            return;
        }
        console.log('[ChartController.init] LightweightCharts loaded:', typeof LightweightCharts);

        this.chart = LightweightCharts.createChart(this.container, {
            width: this.container.clientWidth || 800,
            height: this.container.clientHeight || 500,
            layout: {
                background: { color: '#0a0a0f' },
                textColor: '#8888a0',
                fontSize: 11,
                fontFamily: 'JetBrains Mono, monospace'
            },
            grid: {
                vertLines: { color: 'rgba(255,255,255,0.04)' },
                horzLines: { color: 'rgba(255,255,255,0.04)' }
            },
            crosshair: {
                mode: LightweightCharts.CrosshairMode.Normal,
                vertLine: { color: '#3b82f6', width: 1, style: 2 },
                horzLine: { color: '#3b82f6', width: 1, style: 2 }
            },
            rightPriceScale: {
                borderColor: 'rgba(255,255,255,0.06)',
                scaleMargins: { top: 0.08, bottom: 0.08 },
                autoScale: true
            },
            timeScale: {
                borderColor: 'rgba(255,255,255,0.06)',
                timeVisible: true,
                secondsVisible: false,
                rightOffset: 5,
                barSpacing: 6
            },
            handleScale: {
                mouseWheel: true,
                pinch: true,
                axisPressedMouseMove: true
            },
            handleScroll: {
                mouseWheel: true,
                pressedMouseMove: true,
                horzTouchDrag: true,
                vertTouchDrag: true
            }
        });
        console.log('[ChartController.init] Chart created:', !!this.chart);

        this.candleSeries = this.chart.addCandlestickSeries({
            upColor: '#10b981',
            downColor: '#ef4444',
            borderDownColor: '#ef4444',
            borderUpColor: '#10b981',
            wickDownColor: '#ef4444',
            wickUpColor: '#10b981',
            lastValueVisible: true,
            priceLineVisible: false,
            priceFormat: {
                type: 'price',
                precision: 2,
                minMove: 0.01
            }
        });
        console.log('[ChartController.init] Candle series created:', !!this.candleSeries);

        this.volumeSeries = this.chart.addHistogramSeries({
            priceFormat: { type: 'volume' },
            priceScaleId: 'volume',
            lastValueVisible: false,
            priceLineVisible: false
        });
        console.log('[ChartController.init] Volume series created:', !!this.volumeSeries);

        this.chart.priceScale('volume').applyOptions({
            scaleMargins: { top: 0.8, bottom: 0 }
        });

        // Resize observer with cleanup support
        this.resizeObserver = new ResizeObserver(() => {
            const width = this.container?.clientWidth;
            const height = this.container?.clientHeight;
            if (this.chart && width > 0 && height > 0) this.chart.resize(width, height);
        });
        this.resizeObserver.observe(this.container);
        console.log('[ChartController.init] ResizeObserver attached');

        // Create zoom control buttons
        this.createZoomControls();

        // Initialize crosshair legend if available
        if (window.ChartCrosshairLegend && window.ChartState) {
            window.ChartCrosshairLegend.init(this, window.ChartState);
        }
    }

    createZoomControls() {
        if (!this.container) return;

        // Create zoom control panel (bottom-right of chart)
        this.zoomControls = document.createElement('div');
        this.zoomControls.id = 'chartZoomControls';
        this.zoomControls.className = 'chart-zoom-controls';
        this.zoomControls.style.cssText = `
            position: absolute;
            bottom: 8px;
            right: 8px;
            display: flex;
            flex-direction: column;
            gap: 4px;
            z-index: 50;
            pointer-events: auto;
        `;
        this.zoomControls.innerHTML = `
            <button class="zoom-btn" data-action="zoom-in" title="Zoom In (Ctrl++)" aria-label="Zoom in" style="width: 32px; height: 32px; background: var(--bg-card); border: 1px solid var(--border); border-radius: 6px; display: flex; align-items: center; justify-content: center; cursor: pointer; color: var(--text-primary); transition: all 0.15s;">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line><line x1="11" y1="8" x2="11" y2="14"></line><line x1="8" y1="11" x2="14" y2="11"></line></svg>
            </button>
            <button class="zoom-btn" data-action="zoom-out" title="Zoom Out (Ctrl+-)" aria-label="Zoom out" style="width: 32px; height: 32px; background: var(--bg-card); border: 1px solid var(--border); border-radius: 6px; display: flex; align-items: center; justify-content: center; cursor: pointer; color: var(--text-primary); transition: all 0.15s;">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line><line x1="8" y1="11" x2="14" y2="11"></line></svg>
            </button>
            <button class="zoom-btn" data-action="reset" title="Reset View (Ctrl+0)" aria-label="Reset chart view" style="width: 32px; height: 32px; background: var(--bg-card); border: 1px solid var(--border); border-radius: 6px; display: flex; align-items: center; justify-content: center; cursor: pointer; color: var(--text-primary); transition: all 0.15s;">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"></polyline><polyline points="1 20 1 14 7 14"></polyline><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path></svg>
            </button>
            <button class="zoom-btn" data-action="lock-scale" title="Lock Scale (Ctrl+L)" aria-label="Lock chart scale" style="width: 32px; height: 32px; background: var(--bg-card); border: 1px solid var(--border); border-radius: 6px; display: flex; align-items: center; justify-content: center; cursor: pointer; color: var(--text-primary); transition: all 0.15s;">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="6" width="20" height="12" rx="2"></rect><path d="M6 6v4M18 6v4M6 14v4M18 14v4"></path></svg>
            </button>
        `;
        this.container.style.position = 'relative';
        this.container.appendChild(this.zoomControls);

        // Add event listeners
        this.zoomControls.querySelectorAll('.zoom-btn').forEach(btn => {
            btn.addEventListener('click', (e) => {
                const action = btn.dataset.action;
                this.handleZoomAction(action);
            });

            // Hover effects
            btn.addEventListener('mouseenter', () => {
                btn.style.background = 'var(--bg-hover)';
                btn.style.borderColor = 'var(--accent)';
            });
            btn.addEventListener('mouseleave', () => {
                btn.style.background = 'var(--bg-card)';
                btn.style.borderColor = 'var(--border)';
            });
        });
    }

    handleZoomAction(action) {
        if (!this.chart) return;
        const timeScale = this.chart.timeScale();
        const logicalRange = timeScale.getVisibleLogicalRange();

        switch (action) {
            case 'zoom-in':
                if (logicalRange) {
                    const center = (logicalRange.from + logicalRange.to) / 2;
                    const width = (logicalRange.to - logicalRange.from) * 0.8;
                    timeScale.setVisibleLogicalRange({ from: center - width/2, to: center + width/2 });
                    this.saveVisibleRange();
                }
                break;
            case 'zoom-out':
                if (logicalRange) {
                    const center = (logicalRange.from + logicalRange.to) / 2;
                    const width = (logicalRange.to - logicalRange.from) * 1.25;
                    timeScale.setVisibleLogicalRange({ from: center - width/2, to: center + width/2 });
                    this.saveVisibleRange();
                }
                break;
            case 'reset':
                timeScale.fitContent();
                this.saveVisibleRange();
                break;
            case 'lock-scale':
                if (window.ChartCrosshairLegend) {
                    window.ChartCrosshairLegend.toggleLockScale();
                    // Update button appearance
                    const btn = this.zoomControls.querySelector('[data-action="lock-scale"]');
                    if (btn) {
                        btn.style.opacity = window.ChartCrosshairLegend.lockScale ? '1' : '0.5';
                        btn.title = window.ChartCrosshairLegend.lockScale ? 'Unlock Scale (Ctrl+L)' : 'Lock Scale (Ctrl+L)';
                    }
                }
                break;
        }
    }

    saveVisibleRange() {
        if (this.chart && window.ChartCrosshairLegend) {
            window.ChartCrosshairLegend.saveVisibleRange();
        }
    }

    restoreVisibleRange() {
        if (window.ChartCrosshairLegend) {
            window.ChartCrosshairLegend.restoreVisibleRange();
        }
    }

    createMainSeries(type) {
        const priceFormat = { type: 'price', precision: 2, minMove: 0.01 };
        switch (type) {
            case 'line':
                return this.chart.addLineSeries({
                    color: '#3b82f6',
                    lineWidth: 2,
                    priceFormat,
                    lastValueVisible: true,
                    priceLineVisible: false,
                    crosshairMarkerVisible: true
                });
            case 'area':
                return this.chart.addAreaSeries({
                    lineColor: '#3b82f6',
                    topColor: 'rgba(59,130,246,0.35)',
                    bottomColor: 'rgba(59,130,246,0.02)',
                    lineWidth: 2,
                    priceFormat,
                    lastValueVisible: true,
                    priceLineVisible: false,
                    crosshairMarkerVisible: true
                });
            case 'bars':
                return this.chart.addBarSeries({
                    upColor: '#10b981',
                    downColor: '#ef4444',
                    priceFormat,
                    lastValueVisible: true,
                    priceLineVisible: false
                });
            case 'candles':
            default:
                return this.chart.addCandlestickSeries({
                    upColor: '#10b981',
                    downColor: '#ef4444',
                    borderDownColor: '#ef4444',
                    borderUpColor: '#10b981',
                    wickDownColor: '#ef4444',
                    wickUpColor: '#10b981',
                    lastValueVisible: true,
                    priceLineVisible: false,
                    priceFormat
                });
        }
    }

    renderMainSeries() {
        if (!this.candleSeries) return;
        const type = this.chartType || 'candles';
        if (type === 'line' || type === 'area') {
            this.candleSeries.setData(this.currentCandles.map(c => ({ time: c.time, value: c.close })));
        } else {
            this.candleSeries.setData(this.currentCandles.map(c => ({
                time: c.time,
                open: c.open,
                high: c.high,
                low: c.low,
                close: c.close
            })));
        }
        if (this.volumeSeries) {
            this.volumeSeries.setData(this.currentVolumes || []);
        }
    }

    setChartType(type) {
        const allowed = ['candles', 'bars', 'line', 'area'];
        const next = allowed.includes(type) ? type : 'candles';
        if (!this.chart) return;
        if (next === this.chartType && this.candleSeries) {
            const select = document.getElementById('chartTypeSelect');
            if (select) select.value = next;
            return;
        }
        if (this.candleSeries) {
            try { this.chart.removeSeries(this.candleSeries); } catch (e) {}
        }
        this.candleSeries = this.createMainSeries(next);
        this.chartType = next;
        this.renderMainSeries();
        // The app keeps a module-scoped reference to the main series (price
        // lines, strategy overlays, drawings). Refresh it after the swap.
        if (typeof window.__setChartSeries === 'function') {
            window.__setChartSeries(this.candleSeries);
        }
        const select = document.getElementById('chartTypeSelect');
        if (select) select.value = next;
        if (window.ChartState) {
            window.ChartState.chartType = next;
            window.ChartState.save();
        }
    }

    setData(candles, volumes) {
        console.log('[ChartController.setData] Called with', candles?.length, 'candles');
        if (!this.candleSeries || !this.volumeSeries) {
            console.warn('[ChartController.setData] Series not ready');
            return;
        }
        const normCandles = ChartDataAdapter.normalizeCandles(candles);
        console.log('[ChartController.setData] Normalized candles:', normCandles.length);
        this.currentCandles = normCandles;
        this.currentVolumes = volumes || ChartDataAdapter.normalizeVolumes(normCandles);

        this.renderMainSeries();

        // Update crosshair legend with current candles
        if (window.ChartCrosshairLegend) {
            window.ChartCrosshairLegend.setCurrentCandles(normCandles);
        }

        // Add marker for live daily candle (last candle if isLive)
        this.addLiveCandleMarker(normCandles);

        if (this.chart) {
            this.chart.timeScale().fitContent();
        }

        // Render active indicators from registry
        this.renderActiveIndicators(normCandles);
    }

    updateLiveCandle(price) {
        const ltp = Number(price);
        if (!Number.isFinite(ltp) || !this.candleSeries || !this.currentCandles.length) return;
        const last = this.currentCandles[this.currentCandles.length - 1];
        if (!last) return;
        last.high = Math.max(Number(last.high), ltp);
        last.low = Math.min(Number(last.low), ltp);
        last.close = ltp;
        const type = this.chartType || 'candles';
        const point = (type === 'line' || type === 'area')
            ? { time: last.time, value: ltp }
            : { time: last.time, open: last.open, high: last.high, low: last.low, close: ltp };
        try {
            this.candleSeries.update(point);
        } catch (e) {
            console.warn('[ChartController.updateLiveCandle] update failed:', e);
            return;
        }
        // Recompute overlays at most once per second; ticks can arrive rapidly.
        const now = Date.now();
        if (!this._lastIndicatorRefresh || now - this._lastIndicatorRefresh > 1000) {
            this._lastIndicatorRefresh = now;
            this.renderActiveIndicators();
        }
    }

    addLiveCandleMarker(candles) {
        if (!this.candleSeries) return;
        const liveCandle = [...candles].reverse().find(c => c.isLive);
        const markers = liveCandle ? [{
            time: liveCandle.time,
            position: 'aboveBar',
            color: '#f59e0b',
            shape: 'arrowDown',
            text: 'LIVE',
            size: 1
        }] : [];
        try { this.candleSeries.setMarkers(markers); } catch (e) {}
    }

    renderActiveIndicators(candles) {
        if (!this.chart) return;
        const bars = (candles || this.currentCandles || []).filter(Boolean);
        if (!bars.length || !window.ChartIndicatorRegistry) return;
        const registry = window.ChartIndicatorRegistry;
        const active = registry.activeIndicators || [];
        this.indicatorSeries = this.indicatorSeries || {};
        const wanted = new Set();

        const ensureLine = (key, opts = {}) => {
            let series = this.indicatorSeries[key];
            if (!series) {
                series = this.chart.addLineSeries({
                    color: opts.color || '#3b82f6',
                    lineWidth: opts.width || 2,
                    priceLineVisible: false,
                    lastValueVisible: false,
                    crosshairMarkerVisible: false
                });
                this.indicatorSeries[key] = series;
            } else {
                series.applyOptions({
                    color: opts.color || '#3b82f6',
                    lineWidth: opts.width || 2
                });
            }
            return series;
        };

        active.forEach(ind => {
            if (!ind || !ind.visible) return;
            const def = registry.definitions[ind.type];
            if (!def || typeof def.calculate !== 'function') return;
            const settings = Object.assign({}, def.defaultSettings || {}, ind.settings || {});
            const id = ind.id || ind.type;
            try {
                if (ind.type === 'ema' || ind.type === 'sma') {
                    wanted.add(id);
                    ensureLine(id, settings).setData(def.calculate(bars, settings) || []);
                } else if (ind.type === 'vwap') {
                    const result = def.calculate(bars);
                    if (!result) return;
                    wanted.add(id);
                    ensureLine(id, settings).setData(result.vwap || []);
                    if (settings.showBands !== false) {
                        wanted.add(id + ':upper1');
                        ensureLine(id + ':upper1', { color: 'rgba(234,179,8,0.35)', width: 1 }).setData(result.upper1 || []);
                        wanted.add(id + ':lower1');
                        ensureLine(id + ':lower1', { color: 'rgba(234,179,8,0.35)', width: 1 }).setData(result.lower1 || []);
                    }
                } else if (ind.type === 'bollinger') {
                    const result = def.calculate(bars, settings);
                    if (!result) return;
                    wanted.add(id);
                    ensureLine(id, settings).setData(result.middle || []);
                    wanted.add(id + ':upper');
                    ensureLine(id + ':upper', { color: 'rgba(168,85,247,0.5)', width: 1 }).setData(result.upper || []);
                    wanted.add(id + ':lower');
                    ensureLine(id + ':lower', { color: 'rgba(168,85,247,0.5)', width: 1 }).setData(result.lower || []);
                }
                // Oscillators (rsi/macd/atr/adx), pivots and ORB are rendered
                // elsewhere (header telemetry / strategy overlays) until a
                // dedicated sub-pane implementation lands.
            } catch (e) {
                console.warn('[ChartController.renderActiveIndicators] failed for', ind.type, e);
            }
        });

        Object.keys(this.indicatorSeries).forEach(key => {
            if (wanted.has(key)) return;
            try { this.chart.removeSeries(this.indicatorSeries[key]); } catch (e) {}
            delete this.indicatorSeries[key];
        });
    }

    // Backwards-compatible alias.
    updateIndicators(candles) {
        this.renderActiveIndicators(candles);
    }

    showLoading(message = 'Loading chart data...') {
        if (!this.container) return;
        let overlay = this.container.querySelector('.chart-state-overlay');
        if (!overlay) {
            overlay = document.createElement('div');
            overlay.className = 'chart-state-overlay';
            overlay.style.cssText = 'position:absolute; inset:0; background:rgba(10,13,20,0.85); display:flex; flex-direction:column; align-items:center; justify-content:center; z-index:10; font-family:Inter,sans-serif;';
            this.container.style.position = 'relative';
            this.container.appendChild(overlay);
        }
        overlay.innerHTML = `
            <div class="spinner" style="width:32px; height:32px; border:3px solid rgba(59,130,246,0.2); border-top-color:#3b82f6; border-radius:50%; animation:spin 0.8s linear infinite; margin-bottom:12px;"></div>
            <div style="font-size:13px; color:var(--text-secondary); font-weight:500;">${message}</div>
        `;
    }

    showError(message = 'Failed to load chart data') {
        if (!this.container) return;
        let overlay = this.container.querySelector('.chart-state-overlay');
        if (!overlay) {
            overlay = document.createElement('div');
            overlay.className = 'chart-state-overlay';
            overlay.style.cssText = 'position:absolute; inset:0; background:rgba(10,13,20,0.9); display:flex; flex-direction:column; align-items:center; justify-content:center; z-index:10; font-family:Inter,sans-serif;';
            this.container.style.position = 'relative';
            this.container.appendChild(overlay);
        }
        overlay.innerHTML = `
            <div style="font-size:24px; margin-bottom:8px;">⚠️</div>
            <div style="font-size:13px; color:#ef4444; font-weight:600; margin-bottom:4px;">Chart Error</div>
            <div style="font-size:12px; color:var(--text-muted); text-align:center; max-width:280px;">${message}</div>
        `;
    }

    clearState() {
        if (!this.container) return;
        const overlay = this.container.querySelector('.chart-state-overlay');
        if (overlay) overlay.remove();
    }

    destroy() {
        if (this.resizeObserver && this.container) {
            this.resizeObserver.unobserve(this.container);
            this.resizeObserver.disconnect();
            this.resizeObserver = null;
        }
        if (this.zoomControls) {
            this.zoomControls.remove();
            this.zoomControls = null;
        }
        if (this.chart) {
            this.chart.remove();
            this.chart = null;
        }
    }
}

window.ChartController = ChartController;
