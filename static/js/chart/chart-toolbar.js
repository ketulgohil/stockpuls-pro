/**
 * StockPulse Pro — Chart Toolbar & Panel Manager (Phase 1 Completion)
 */
const ChartToolbarManager = {
    init() {
        this.injectToolbarEnhancements();
        document.querySelectorAll('#chartContextPanel [data-context]').forEach(button => {
            button.addEventListener('click', () => {
                this.context = button.dataset.context;
                document.querySelectorAll('#chartContextPanel [data-context]').forEach(item => {
                    item.setAttribute('aria-pressed', String(item === button));
                });
                this.refreshContext();
            });
        });
    },

    injectToolbarEnhancements() {
        const toolbar = document.querySelector('.chart-top-toolbar');
        if (!toolbar) return;

        // Check if toolbar actions already injected
        if (document.getElementById('chartToolbarExtras')) return;

        const extras = document.createElement('div');
        extras.id = 'chartToolbarExtras';
        extras.style.cssText = 'display:flex; align-items:center; gap:8px; margin-left:auto;';
        extras.innerHTML = `
            <button class="btn-secondary btn-sm" onclick="ChartToolbarManager.toggleStrategyOverlay()" title="Toggle ORB & Strategy Levels" id="stratToggleBtn" style="font-size:11px; padding:4px 8px;">
                ⚡ Strategy: ON
            </button>
            <button class="btn-secondary btn-sm" onclick="ChartToolbarManager.toggleRightPanel()" title="Toggle Right Panel" id="rightPanelToggleBtn" aria-controls="chartContextPanel" aria-expanded="true" style="font-size:11px; padding:4px 8px;">
                Context
            </button>
        `;
        toolbar.appendChild(extras);

        // Inject Bottom Status Bar if not exists
        const mainColumn = document.querySelector('.chart-main-column');
        if (mainColumn && !document.getElementById('chartStatusBar')) {
            const statusBar = document.createElement('div');
            statusBar.id = 'chartStatusBar';
            statusBar.style.cssText = 'display:flex; justify-content:space-between; align-items:center; padding:6px 14px; background:var(--bg-surface); border-top:1px solid var(--border); font-size:11px; color:var(--text-muted); font-family:var(--font-mono);';
            statusBar.innerHTML = `
                <div style="display:flex; gap:16px; align-items:center;">
                    <span>Session: <strong style="color:var(--emerald);">NSE Live</strong></span>
                    <span>Interval: <strong id="statusInterval">1D</strong></span>
                    <span>Status: <strong id="statusLiveState" style="color:var(--emerald);">Connected</strong></span>
                </div>
                <div>
                    Last Update: <span id="statusLastUpdate">--:--:--</span>
                </div>
            `;
            mainColumn.appendChild(statusBar);
        }
    },

    toggleStrategyOverlay() {
        const badges = document.getElementById('chartStrategyBadgesChart');
        const btn = document.getElementById('stratToggleBtn');
        if (!badges || !btn) return;
        if (badges.style.display === 'none') {
            badges.style.display = 'flex';
            btn.textContent = '⚡ Strategy: ON';
            btn.style.borderColor = 'var(--accent)';
        } else {
            badges.style.display = 'none';
            btn.textContent = '⚡ Strategy: OFF';
            btn.style.borderColor = 'var(--border)';
        }
    },

    toggleRightPanel() {
        const panel = document.getElementById('chartContextPanel');
        panel.hidden = !panel.hidden;
        panel.closest('.chart-pro-grid').classList.toggle('context-closed', panel.hidden);
        document.getElementById('rightPanelToggleBtn').setAttribute('aria-expanded', String(!panel.hidden));
        if (!panel.hidden) this.refreshContext();
    },

    async refreshContext() {
        const context = this.context || 'watchlist';
        const content = document.getElementById('chartContextContent');
        if (!content || document.getElementById('chartContextPanel').hidden) return;
        const request = this.contextRequest = (this.contextRequest || 0) + 1;
        document.getElementById('chartContextWatchlist').hidden = context !== 'watchlist';
        content.hidden = context === 'watchlist';
        if (content.hidden) return;

        const symbol = displaySymbol(currentSymbol);
        const ticker = encodeURIComponent(symbol);
        const urls = { details: `/api/stocks/${ticker}`, news: `/api/news/${ticker}`, alerts: '/api/alerts/rules' };
        content.textContent = 'Loading…';
        const data = await api(urls[context]);
        if (request !== this.contextRequest) return;
        const heading = document.createElement('h3');
        heading.textContent = symbol;
        content.replaceChildren(heading);
        let rows;
        if (data.error) {
            rows = [String(data.detail || data.error)];
        } else if (context === 'details') {
            rows = [data.name, `Price: ${fmtPrice(data.currentPrice ?? data.price)}`,
                `Change: ${fmtPct(data.changePercent)}`];
        } else if (context === 'news') {
            rows = (data.news || []).map(item => item.title);
        } else {
            rows = (data.rules || [])
                .filter(rule => rule.symbol && displaySymbol(rule.symbol) === symbol)
                .map(rule => `${rule.type} · ${rule.price == null ? (rule.pct ?? rule.at ?? '') : fmtPrice(rule.price)} · ${rule.rung ? 'Triggered' : 'Armed'}`);
        }
        rows = rows.filter(Boolean);
        if (!rows.length) rows.push(`No ${context} available.`);
        for (const value of rows) {
            const row = document.createElement('p');
            row.textContent = value;
            content.append(row);
        }
    }
};

window.ChartToolbarManager = ChartToolbarManager;
document.addEventListener('DOMContentLoaded', () => ChartToolbarManager.init());
