/**
 * Paper Trading Page Controller
 * Virtual capital, live MTM, performance analytics & trade journal
 */
const PaperTradingPage = {
    ws: null,
    quotes: {},
    positions: [],
    equityChart: null,
    currentJournalPage: 1,
    autoTradeConfig: {
        enabled: false,
        signal_sources: ["orb", "confluence"],
        min_confluence_score: 7,
        max_positions: 5,
        position_size_pct: 0.15
    },

    async init() {
        console.log('[PaperTrading] init() called');
        this.injectPageHTML();  // Inject HTML first!
        // Wait a tick for DOM to update
        await new Promise(r => setTimeout(r, 0));
        this.bindEvents();
        await this.loadAll();
        this.connectWebSocket();
        this.startPolling();
        this.loadAutoTradeConfig();
        console.log('[PaperTrading] init() complete');
    },

    injectPageHTML() {
        const container = document.getElementById('paper-trading');
        if (!container || container.innerHTML.trim()) return; // Already injected

        container.innerHTML = `
            <div class="page-header">
                <h1>Paper Trading Desk</h1>
                <p>Virtual capital, live MTM, performance analytics & trade journal</p>
            </div>

            <!-- KPI Row -->
            <div class="pt-kpi-grid">
                <div class="pt-kpi"><div class="pt-kpi-label">Virtual Cash</div><div id="ptCash" class="pt-kpi-value neutral">₹0</div></div>
                <div class="pt-kpi"><div class="pt-kpi-label">Initial Capital</div><div id="ptInitialCapital" class="pt-kpi-value neutral">₹0</div></div>
                <div class="pt-kpi"><div class="pt-kpi-label">Total Value</div><div id="ptTotalValue" class="pt-kpi-value neutral">₹0</div></div>
                <div class="pt-kpi"><div class="pt-kpi-label">Unrealized P&L</div><div id="ptUnrealized" class="pt-kpi-value neutral">₹0.00</div></div>
                <div class="pt-kpi"><div class="pt-kpi-label">Realized P&L</div><div id="ptRealized" class="pt-kpi-value neutral">₹0.00</div></div>
            </div>

            <!-- Tabs -->
            <div class="pt-tabs">
                <button class="pt-tab active" data-tab="orders">Order Terminal</button>
                <button class="pt-tab" data-tab="positions">Live Positions</button>
                <button class="pt-tab" data-tab="analytics">Analytics</button>
                <button class="pt-tab" data-tab="journal">Trade Journal</button>
                <button class="pt-tab" data-tab="equity">Equity Curve</button>
                <button class="pt-tab" data-tab="capital">Capital Mgmt</button>
                <button class="pt-tab" data-tab="autotrade">Auto-Trade</button>
            </div>

            <!-- Panel: Order Terminal -->
            <div id="ptPanel-orders" class="pt-tab-panel active">
                <div class="pt-section">
                    <div class="pt-section-header"><h3 class="pt-section-title">Place Order</h3></div>
                    <form id="ptOrderForm" class="pt-order-form">
                        <div class="pt-field"><label>Symbol</label><input type="text" id="ptSymbol" placeholder="RELIANCE" style="text-transform:uppercase" required></div>
                        <div class="pt-field"><label>Quantity</label><input type="number" id="ptQty" value="1" min="1" required></div>
                        <div class="pt-field"><label>Stop Loss (₹)</label><input type="number" id="ptSL" step="0.05" placeholder="2450.00" required></div>
                        <div class="pt-field"><label>Target (₹)</label><input type="number" id="ptTarget" step="0.05" placeholder="2550.00" required></div>
                        <div class="pt-field"><button type="submit" class="pt-btn pt-btn-primary" style="width:100%">🚀 Place Buy Order</button></div>
                    </form>
                </div>
            </div>

            <!-- Panel: Live Positions -->
            <div id="ptPanel-positions" class="pt-tab-panel">
                <div class="pt-section">
                    <div class="pt-section-header"><h3 class="pt-section-title">Open Positions (Live MTM)</h3></div>
                    <div class="pt-table-wrap">
                        <table class="pt-table" id="ptPositionsTable">
                            <thead>
                                <tr><th>Symbol</th><th>Qty</th><th>Entry</th><th>LTP</th><th>Stop Loss</th><th>Target</th><th>P&L</th><th>Action</th></tr>
                            </thead>
                            <tbody><tr><td colspan="8" class="pt-empty">Loading...</td></tr></tbody>
                        </table>
                    </div>
                </div>
            </div>

            <!-- Panel: Analytics -->
            <div id="ptPanel-analytics" class="pt-tab-panel">
                <div class="pt-kpi-grid">
                    <div class="pt-kpi"><div class="pt-kpi-label">Win Rate</div><div id="ptWinRate" class="pt-kpi-value neutral">--%</div></div>
                    <div class="pt-kpi"><div class="pt-kpi-label">Profit Factor</div><div id="ptProfitFactor" class="pt-kpi-value neutral">--</div></div>
                    <div class="pt-kpi"><div class="pt-kpi-label">Expectancy</div><div id="ptExpectancy" class="pt-kpi-value neutral">₹--</div></div>
                    <div class="pt-kpi"><div class="pt-kpi-label">Max Drawdown</div><div id="ptMaxDD" class="pt-kpi-value neutral">--%</div></div>
                    <div class="pt-kpi"><div class="pt-kpi-label">Sharpe Ratio</div><div id="ptSharpe" class="pt-kpi-value neutral">--</div></div>
                    <div class="pt-kpi"><div class="pt-kpi-label">Total Trades</div><div id="ptTotalTrades" class="pt-kpi-value neutral">--</div></div>
                    <div class="pt-kpi"><div class="pt-kpi-label">Avg Win</div><div id="ptAvgWin" class="pt-kpi-value positive">₹--</div></div>
                    <div class="pt-kpi"><div class="pt-kpi-label">Avg Loss</div><div id="ptAvgLoss" class="pt-kpi-value negative">₹--</div></div>
                    <div class="pt-kpi"><div class="pt-kpi-label">Risk:Reward</div><div id="ptRiskReward" class="pt-kpi-value neutral">--</div></div>
                    <div class="pt-kpi"><div class="pt-kpi-label">Avg Hold</div><div id="ptAvgHold" class="pt-kpi-value neutral">--d</div></div>
                    <div class="pt-kpi"><div class="pt-kpi-label">Best Trade</div><div id="ptBestTrade" class="pt-kpi-value positive">₹--</div></div>
                    <div class="pt-kpi"><div class="pt-kpi-label">Worst Trade</div><div id="ptWorstTrade" class="pt-kpi-value negative">₹--</div></div>
                </div>
            </div>

            <!-- Panel: Trade Journal -->
            <div id="ptPanel-journal" class="pt-tab-panel">
                <div class="pt-section">
                    <div class="pt-section-header">
                        <h3 class="pt-section-title">Trade Journal</h3>
                        <div style="display:flex; gap:8px;">
                            <button class="pt-btn pt-btn-secondary" id="ptExportCsv">📥 CSV</button>
                            <button class="pt-btn pt-btn-secondary" id="ptExportJson">📥 JSON</button>
                        </div>
                    </div>
                    <form id="ptJournalFilters" class="pt-journal-filters">
                        <div class="pt-filter-group"><label>Symbol</label><input type="text" name="symbol" placeholder="RELIANCE"></div>
                        <div class="pt-filter-group"><label>Side</label><select name="side"><option value="">All</option><option value="BUY">BUY</option><option value="SELL">SELL</option><option value="DEPOSIT">DEPOSIT</option><option value="WITHDRAWAL">WITHDRAWAL</option></select></div>
                        <div class="pt-filter-group"><label>From</label><input type="date" name="start_date"></div>
                        <div class="pt-filter-group"><label>To</label><input type="date" name="end_date"></div>
                        <div class="pt-filter-group"><button type="submit" class="pt-btn pt-btn-primary">Filter</button></div>
                    </form>
                    <div class="pt-table-wrap">
                        <table class="pt-table" id="ptJournalTable">
                            <thead><tr><th>Date</th><th>Symbol</th><th>Side</th><th>Qty</th><th>Price</th><th>Value</th><th>Type</th><th>Fees</th></tr></thead>
                            <tbody><tr><td colspan="8" class="pt-empty">Loading...</td></tr></tbody>
                        </table>
                    </div>
                </div>
            </div>

            <!-- Panel: Equity Curve -->
            <div id="ptPanel-equity" class="pt-tab-panel">
                <div class="pt-section">
                    <div class="pt-section-header"><h3 class="pt-section-title">Equity Curve & Drawdown</h3></div>
                    <div class="pt-chart-container"><canvas id="ptEquityChart"></canvas></div>
                </div>
            </div>

            <!-- Panel: Capital Management -->
            <div id="ptPanel-capital" class="pt-tab-panel">
                <div class="pt-section">
                    <div class="pt-section-header"><h3 class="pt-section-title">Add Capital</h3></div>
                    <form id="ptAddCapitalForm" class="pt-order-form">
                        <div class="pt-field"><label>Amount (₹)</label><input type="number" id="ptAddAmount" step="1000" min="1000" placeholder="100000" required></div>
                        <div class="pt-field"><label>Note</label><input type="text" id="ptAddNote" placeholder="Top-up from savings"></div>
                        <div class="pt-field"><button type="submit" class="pt-btn pt-btn-primary">➕ Add Capital</button></div>
                    </form>
                </div>
                <div class="pt-section">
                    <div class="pt-section-header"><h3 class="pt-section-title">Withdraw Capital</h3></div>
                    <form id="ptWithdrawForm" class="pt-order-form">
                        <div class="pt-field"><label>Amount (₹)</label><input type="number" id="ptWithdrawAmount" step="1000" min="1000" placeholder="50000" required></div>
                        <div class="pt-field"><label>Note</label><input type="text" id="ptWithdrawNote" placeholder="Personal expenses"></div>
                        <div class="pt-field"><button type="submit" class="pt-btn pt-btn-danger">➖ Withdraw</button></div>
                    </form>
                </div>
                <div class="pt-section">
                    <div class="pt-section-header"><h3 class="pt-section-title">Reset Portfolio</h3></div>
                    <p style="color:var(--text-muted); margin-bottom:12px;">Wipes all positions, orders, and resets capital to initial value.</p>
                    <form id="ptResetForm" class="pt-order-form">
                        <div class="pt-field"><label>Initial Capital (₹)</label><input type="number" id="ptResetAmount" value="1000000" step="100000" min="10000"></div>
                        <div class="pt-field"><button type="submit" class="pt-btn pt-btn-danger">🗑️ Reset Everything</button></div>
                    </form>
                </div>
            </div>

            <!-- Panel: Auto-Trade -->
            <div id="ptPanel-autotrade" class="pt-tab-panel">
                <div class="pt-section">
                    <div class="pt-section-header"><h3 class="pt-section-title">Signal Auto-Trade</h3></div>
                    <div style="display:flex; align-items:center; gap:16px; margin-bottom:16px; flex-wrap:wrap;">
                        <label style="display:flex; align-items:center; gap:8px; cursor:pointer;">
                            <input type="checkbox" id="ptAutoTradeToggle" style="width:20px; height:20px;">
                            <span style="font-weight:600;">Enable Auto-Trade</span>
                        </label>
                        <button class="pt-btn pt-btn-primary" id="ptAutoTradeScan">🔍 Scan & Execute Now</button>
                    </div>
                    <div class="pt-order-form" style="grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));">
                        <div class="pt-field"><label>Signal Sources (comma-separated)</label><input type="text" id="ptAutoTradeSources" value="orb,confluence" placeholder="orb,confluence"></div>
                        <div class="pt-field"><label>Min Confluence Score</label><input type="number" id="ptAutoTradeMinScore" value="7" min="1" max="10"></div>
                        <div class="pt-field"><label>Max Positions</label><input type="number" id="ptAutoTradeMaxPos" value="5" min="1" max="20"></div>
                        <div class="pt-field"><label>Position Size % of Capital</label><input type="number" id="ptAutoTradeSizePct" value="15" min="1" max="100" step="1"></div>
                    </div>
                    <p style="font-size:12px; color:var(--text-muted); margin-top:8px;">Auto-trade executes paper orders when ORB/Confluence signals meet criteria. Uses live LTP for entry.</p>
                </div>
            </div>
        `;
    },

    bindEvents() {
        // Order form
        document.getElementById('ptOrderForm')?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.placeOrder();
        });

        // Capital forms
        document.getElementById('ptAddCapitalForm')?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.addCapital();
        });
        document.getElementById('ptWithdrawForm')?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.withdrawCapital();
        });
        document.getElementById('ptResetForm')?.addEventListener('submit', (e) => {
            e.preventDefault();
            if (confirm('Reset ALL paper trades and capital? This cannot be undone.')) {
                this.resetCapital();
            }
        });

        // Journal filters
        document.getElementById('ptJournalFilters')?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.currentJournalPage = 1;
            this.loadJournal();
        });

        // Export buttons
        document.getElementById('ptExportCsv')?.addEventListener('click', () => this.export('csv'));
        document.getElementById('ptExportJson')?.addEventListener('click', () => this.export('json'));

        // Tab switching
        document.querySelectorAll('.pt-tab').forEach(btn => {
            btn.addEventListener('click', () => this.switchTab(btn.dataset.tab));
        });

        // Auto-trade toggle
        document.getElementById('ptAutoTradeToggle')?.addEventListener('change', (e) => {
            this.toggleAutoTrade(e.target.checked);
        });
        document.getElementById('ptAutoTradeScan')?.addEventListener('click', () => this.runAutoTradeScan());
    },

    async loadAll() {
        await Promise.all([
            this.loadCapital(),
            this.loadPositions(),
            this.loadAnalytics(),
            this.loadJournal(),
            this.loadEquityCurve()
        ]);
    },

    async api(path, method = 'GET', body = null) {
        const headers = { 'Content-Type': 'application/json' };
        const opts = { method, headers };
        if (body) opts.body = JSON.stringify(body);
        const res = await fetch(`/api/paper${path}`, opts);
        const data = await res.json();
        if (data.status === 'error') throw new Error(data.error);
        return data.data;
    },

    async loadCapital() {
        const data = await this.api('/capital');
        document.getElementById('ptCash').textContent = '₹' + data.cash.toLocaleString('en-IN', {maximumFractionDigits: 0});
        document.getElementById('ptInitialCapital').textContent = '₹' + data.initial_capital.toLocaleString('en-IN', {maximumFractionDigits: 0});
        document.getElementById('ptTotalValue').textContent = '₹' + data.total_value.toLocaleString('en-IN', {maximumFractionDigits: 0});
        document.getElementById('ptUnrealized').textContent = (data.unrealized_pnl >= 0 ? '+' : '') + '₹' + Math.abs(data.unrealized_pnl).toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
        document.getElementById('ptRealized').textContent = (data.realized_pnl >= 0 ? '+' : '') + '₹' + Math.abs(data.realized_pnl).toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});

        // Update class for color
        const unrealizedEl = document.getElementById('ptUnrealized');
        if (unrealizedEl) unrealizedEl.className = 'pt-kpi-value ' + (data.unrealized_pnl >= 0 ? 'positive' : 'negative');
        const realizedEl = document.getElementById('ptRealized');
        if (realizedEl) realizedEl.className = 'pt-kpi-value ' + (data.realized_pnl >= 0 ? 'positive' : 'negative');
    },

    async loadPositions() {
        const data = await this.api('/portfolio');
        this.positions = data.positions || [];
        this.renderPositions();
    },

    renderPositions() {
        const tbody = document.querySelector('#ptPositionsTable tbody');
        if (!tbody) return;

        if (!this.positions.length) {
            tbody.innerHTML = '<tr><td colspan="8" class="pt-empty">No open positions</td></tr>';
            return;
        }

        tbody.innerHTML = this.positions.map(p => {
            const pnl = p.mtm || p.unrealized_pnl || 0;
            const pnlClass = pnl >= 0 ? 'pt-pnl-positive' : 'pt-pnl-negative';
            const pnlSign = pnl >= 0 ? '+' : '';
            const ltp = p.last_price || p.current_price || p.entry_price || 0;

            return `
                <tr data-pos-id="${p.position_id || p.id}">
                    <td><a href="#" class="upx-symbol" data-chart-symbol="${p.symbol}">${(p.symbol || '').replace('.NS', '')}</a></td>
                    <td>${p.quantity}</td>
                    <td>₹${(p.entry_price || 0).toFixed(2)}</td>
                    <td>₹${ltp.toFixed(2)}</td>
                    <td>₹${p.stop_loss?.toFixed(2) || '-'}</td>
                    <td>₹${p.target?.toFixed(2) || '-'}</td>
                    <td class="${pnlClass}">${pnlSign}₹${Math.abs(pnl).toFixed(2)}</td>
                    <td><button class="pt-btn pt-btn-danger" onclick="PaperTradingPage.squareOff('${p.position_id || p.id}')">Square Off</button></td>
                </tr>
            `;
        }).join('');

        this.updatePositionLtp();
    },

    updatePositionLtp() {
        if (!this.positions.length) return;
        let totalMtm = 0;
        this.positions.forEach(p => {
            const q = this.quotes[p.symbol] || this.quotes[p.symbol?.replace('.NS', '')];
            if (!q) return;
            const ltp = q.ltp || q.last_price || q.price;
            if (!ltp) return;

            const pnl = (ltp - (p.entry_price || 0)) * (p.quantity || 0);
            totalMtm += pnl;

            const row = document.querySelector(`#ptPositionsTable tr[data-pos-id="${p.position_id || p.id}"]`);
            if (row) {
                const ltpCell = row.cells[3];
                if (ltpCell) ltpCell.textContent = '₹' + ltp.toFixed(2);
                const pnlCell = row.cells[6];
                if (pnlCell) {
                    pnlCell.textContent = (pnl >= 0 ? '+' : '') + '₹' + Math.abs(pnl).toFixed(2);
                    pnlCell.className = pnl >= 0 ? 'pt-pnl-positive' : 'pt-pnl-negative';
                }
            }
        });

        // Update unrealized KPI
        const el = document.getElementById('ptUnrealized');
        if (el) {
            el.textContent = (totalMtm >= 0 ? '+' : '') + '₹' + Math.abs(totalMtm).toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
            el.className = 'pt-kpi-value ' + (totalMtm >= 0 ? 'positive' : 'negative');
        }
    },

    async loadAnalytics() {
        const data = await this.api('/analytics');
        // KPIs
        document.getElementById('ptWinRate')?.textContent = data.win_rate + '%';
        document.getElementById('ptProfitFactor')?.textContent = data.profit_factor === 'inf' ? '∞' : data.profit_factor;
        document.getElementById('ptExpectancy')?.textContent = '₹' + data.expectancy.toLocaleString('en-IN');
        document.getElementById('ptMaxDD')?.textContent = data.max_drawdown_pct + '%';
        document.getElementById('ptSharpe')?.textContent = data.sharpe_ratio;
        document.getElementById('ptTotalTrades')?.textContent = data.total_trades;
        document.getElementById('ptAvgWin')?.textContent = '₹' + data.avg_win.toLocaleString('en-IN');
        document.getElementById('ptAvgLoss')?.textContent = '₹' + data.avg_loss.toLocaleString('en-IN');
        document.getElementById('ptRiskReward')?.textContent = data.risk_reward_ratio === 'inf' ? '∞' : data.risk_reward_ratio;
        document.getElementById('ptAvgHold')?.textContent = data.avg_holding_days + 'd';
        document.getElementById('ptBestTrade')?.textContent = '₹' + data.best_trade.toLocaleString('en-IN');
        document.getElementById('ptWorstTrade')?.textContent = '₹' + data.worst_trade.toLocaleString('en-IN');

        // Color coding
        const winRateEl = document.getElementById('ptWinRate');
        if (winRateEl) winRateEl.className = 'pt-kpi-value ' + (data.win_rate >= 50 ? 'positive' : 'negative');
        const expectancyEl = document.getElementById('ptExpectancy');
        if (expectancyEl) expectancyEl.className = 'pt-kpi-value ' + (data.expectancy >= 0 ? 'positive' : 'negative');
        const ddEl = document.getElementById('ptMaxDD');
        if (ddEl) ddEl.className = 'pt-kpi-value ' + (data.max_drawdown_pct <= 10 ? 'positive' : 'negative');
    },

    async loadJournal(page = 1) {
        const form = document.getElementById('ptJournalFilters');
        const params = new URLSearchParams();
        if (form) {
            new FormData(form).forEach((v, k) => { if (v) params.append(k, v); });
        }
        params.append('limit', 50);

        const data = await this.api('/journal?' + params.toString());
        const tbody = document.querySelector('#ptJournalTable tbody');
        if (!tbody) return;

        if (!data.entries?.length) {
            tbody.innerHTML = '<tr><td colspan="8" class="pt-empty">No journal entries</td></tr>';
            return;
        }

        tbody.innerHTML = data.entries.map(e => `
            <tr>
                <td>${e.timestamp.split('T')[0]}</td>
                <td>${e.symbol}</td>
                <td><span class="pt-badge pt-badge-${e.side.toLowerCase()}">${e.side}</span></td>
                <td>${e.quantity}</td>
                <td>₹${e.price.toFixed(2)}</td>
                <td>₹${e.value.toLocaleString('en-IN', {maximumFractionDigits: 2})}</td>
                <td>${e.order_type}</td>
                <td>${e.fees > 0 ? '₹' + e.fees.toFixed(2) : '-'}</td>
            </tr>
        `).join('');
    },

    async loadEquityCurve() {
        const data = await this.api('/equity-curve?days=90');
        this.renderEquityChart(data.equity || []);
    },

    renderEquityChart(equity) {
        const ctx = document.getElementById('ptEquityChart');
        if (!ctx) return;

        const labels = equity.map(e => e.date);
        const values = equity.map(e => e.value);

        // Calculate drawdown series
        let peak = values[0];
        const drawdown = values.map(v => {
            if (v > peak) peak = v;
            return ((peak - v) / peak) * 100;
        });

        if (this.equityChart) this.equityChart.destroy();

        this.equityChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'Portfolio Value (₹)',
                        data: values,
                        borderColor: '#3b82f6',
                        backgroundColor: 'rgba(59,130,246,0.1)',
                        fill: true,
                        tension: 0.2,
                        pointRadius: 0,
                        pointHoverRadius: 4,
                        yAxisID: 'y'
                    },
                    {
                        label: 'Drawdown %',
                        data: drawdown,
                        borderColor: '#ef4444',
                        backgroundColor: 'rgba(239,68,68,0.05)',
                        fill: true,
                        tension: 0.2,
                        pointRadius: 0,
                        pointHoverRadius: 4,
                        yAxisID: 'y1',
                        hidden: true
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: { display: true, position: 'top' },
                    tooltip: {
                        callbacks: {
                            label: ctx => ctx.dataset.label + ': ' + (ctx.datasetIndex === 0 ? '₹' + ctx.raw.toLocaleString('en-IN') : ctx.raw.toFixed(2) + '%')
                        }
                    }
                },
                scales: {
                    x: { grid: { display: false } },
                    y: { type: 'linear', position: 'left', title: { display: true, text: 'Value (₹)' }, ticks: { callback: v => '₹' + v.toLocaleString('en-IN') } },
                    y1: { type: 'linear', position: 'right', title: { display: true, text: 'Drawdown %' }, grid: { drawOnChartArea: false }, min: 0, ticks: { callback: v => v + '%' } }
                }
            }
        });
    },

    connectWebSocket() {
        try {
            this.ws = new WebSocket(`ws://${location.host}/api/upstox/ws/live`);
            this.ws.onmessage = (event) => {
                const data = JSON.parse(event.data);
                if (data.type === 'quote' || data.ltp) {
                    this.quotes[data.symbol || data.s] = data;
                    this.updatePositionLtp();
                }
            };
            this.ws.onclose = () => setTimeout(() => this.connectWebSocket(), 5000);
        } catch (e) {
            console.warn('Paper trading WS failed:', e);
        }
    },

    startPolling() {
        // Fallback polling every 10s
        this.pollTimer = setInterval(() => this.loadPositions(), 10000);
        this.analyticsTimer = setInterval(() => this.loadAnalytics(), 30000);
    },

    async placeOrder() {
        const symbol = document.getElementById('ptSymbol').value.toUpperCase();
        const quantity = parseInt(document.getElementById('ptQty').value);
        const stop_loss = parseFloat(document.getElementById('ptSL').value);
        const target = parseFloat(document.getElementById('ptTarget').value);

        if (!symbol || !quantity || !stop_loss || !target) return showToast('Fill all fields', 'warning');

        showLoading();
        try {
            await this.api('/order', 'POST', { symbol, quantity, stop_loss, target });
            showToast(`Buy order placed for ${symbol}`, 'success');
            document.getElementById('ptOrderForm').reset();
            await this.loadAll();
        } catch (e) {
            showToast(e.message, 'error');
        } finally {
            hideLoading();
        }
    },

    async squareOff(positionId) {
        if (!confirm('Square off this position?')) return;
        showLoading();
        try {
            await this.api(`/close/${positionId}`, 'POST', { reason: 'MANUAL' });
            showToast('Position closed', 'success');
            await this.loadAll();
        } catch (e) {
            showToast(e.message, 'error');
        } finally {
            hideLoading();
        }
    },

    async addCapital() {
        const amount = parseFloat(document.getElementById('ptAddAmount').value);
        const note = document.getElementById('ptAddNote').value;
        if (!amount) return showToast('Enter amount', 'warning');

        showLoading();
        try {
            await this.api('/capital/add', 'POST', { amount, note });
            showToast(`Added ₹${amount.toLocaleString('en-IN')}`, 'success');
            document.getElementById('ptAddCapitalForm').reset();
            await this.loadCapital();
            await this.loadJournal();
        } catch (e) { showToast(e.message, 'error'); }
        finally { hideLoading(); }
    },

    async withdrawCapital() {
        const amount = parseFloat(document.getElementById('ptWithdrawAmount').value);
        const note = document.getElementById('ptWithdrawNote').value;
        if (!amount) return showToast('Enter amount', 'warning');

        showLoading();
        try {
            await this.api('/capital/withdraw', 'POST', { amount, note });
            showToast(`Withdrew ₹${amount.toLocaleString('en-IN')}`, 'success');
            document.getElementById('ptWithdrawForm').reset();
            await this.loadCapital();
            await this.loadJournal();
        } catch (e) { showToast(e.message, 'error'); }
        finally { hideLoading(); }
    },

    async resetCapital() {
        showLoading();
        try {
            await this.api('/capital/reset', 'POST', { initial_capital: 1000000 });
            showToast('Paper portfolio reset', 'success');
            await this.loadAll();
        } catch (e) { showToast(e.message, 'error'); }
        finally { hideLoading(); }
    },

    async export(format) {
        try {
            const res = await fetch(`/api/paper/export?format=${format}`);
            const blob = await res.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `paper_trades_${new Date().toISOString().split('T')[0]}.${format}`;
            a.click();
            URL.revokeObjectURL(url);
            showToast(`Exported ${format.toUpperCase()}`, 'success');
        } catch (e) {
            showToast('Export failed', 'error');
        }
    },

    switchTab(tab) {
        document.querySelectorAll('.pt-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
        document.querySelectorAll('.pt-tab-panel').forEach(p => p.classList.toggle('active', p.id === 'ptPanel-' + tab));
    },

    async loadAutoTradeConfig() {
        try {
            const data = await this.api('/auto-trade/config');
            this.autoTradeConfig = data.config || this.autoTradeConfig;
            document.getElementById('ptAutoTradeToggle').checked = data.enabled || false;
            document.getElementById('ptAutoTradeSources').value = data.config?.signal_sources?.join(',') || 'orb,confluence';
            document.getElementById('ptAutoTradeMinScore').value = data.config?.min_confluence_score || 7;
            document.getElementById('ptAutoTradeMaxPos').value = data.config?.max_positions || 5;
            document.getElementById('ptAutoTradeSizePct').value = (data.config?.position_size_pct || 0.15) * 100;
        } catch (e) {
            console.warn('Auto-trade config load failed:', e);
        }
    },

    async toggleAutoTrade(enabled) {
        try {
            const config = {
                enabled,
                signal_sources: (document.getElementById('ptAutoTradeSources').value || 'orb,confluence').split(',').map(s => s.trim()),
                min_confluence_score: parseInt(document.getElementById('ptAutoTradeMinScore').value) || 7,
                max_positions: parseInt(document.getElementById('ptAutoTradeMaxPos').value) || 5,
                position_size_pct: (parseFloat(document.getElementById('ptAutoTradeSizePct').value) || 15) / 100
            };
            await this.api('/auto-trade/config', 'POST', config);
            showToast(`Auto-trade ${enabled ? 'enabled' : 'disabled'}`, 'success');
        } catch (e) {
            showToast(e.message, 'error');
            document.getElementById('ptAutoTradeToggle').checked = !enabled;
        }
    },

    async runAutoTradeScan() {
        if (!this.autoTradeConfig.enabled) {
            showToast('Enable auto-trade first', 'warning');
            return;
        }
        showLoading();
        try {
            const data = await this.api('/auto-trade/scan-now', 'POST');
            showToast(`Auto-trade scan: ${data.executed?.length || 0} orders placed`, 'success');
            await this.loadAll();
        } catch (e) {
            showToast(e.message, 'error');
        } finally {
            hideLoading();
        }
    }
};

// Initialize when page shown via tabShown event
document.addEventListener('tabShown', (e) => {
    console.log('[PaperTrading] tabShown event:', e.detail.tab);
    if (e.detail.tab === 'paper-trading') PaperTradingPage.init();
});

// Override showTab to also fire tabShown event (for compatibility)
console.log('[PaperTrading] Wrapping showTab, original:', typeof window.showTab);
const originalShowTab = window.showTab;
window.showTab = function(tabName) {
    console.log('[PaperTrading] showTab called:', tabName);
    const result = originalShowTab.apply(this, arguments);
    // Fire tabShown event after a tick to let DOM update
    setTimeout(() => {
        console.log('[PaperTrading] dispatching tabShown for:', tabName);
        document.dispatchEvent(new CustomEvent('tabShown', { detail: { tab: tabName } }));
    }, 0);
    return result;
};

// Also handle direct navigation or if tab is already active on load
function tryInitPaperTrading() {
    const tab = document.getElementById('paper-trading');
    console.log('[PaperTrading] tryInitPaperTrading - tab:', tab, 'active:', tab?.classList.contains('active'));
    if (tab && tab.classList.contains('active')) {
        PaperTradingPage.init();
        return true;
    }
    return false;
}

// Try immediately
console.log('[PaperTrading] Initial tryInitPaperTrading...');
if (!tryInitPaperTrading()) {
    // Retry after DOM ready (in case showTab hasn't run yet)
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', tryInitPaperTrading);
    } else {
        // Small delay to let showTab run
        setTimeout(tryInitPaperTrading, 100);
    }
}