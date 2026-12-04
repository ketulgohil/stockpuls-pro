/**
 * StockPulse Pro — Indicator Picker, Settings Modal & Templates Module
 *
 * State lives in ChartIndicatorRegistry.activeIndicators (an array of
 * { id, type, settings, visible }). ChartState persists a copy of that array.
 */
const ChartIndicatorPicker = {
    modalEl: null,
    settingsModalEl: null,
    editingKey: null,
    controller: null,

    init(controller) {
        this.controller = controller || window.chartController || null;
        this.createPickerModal();
        this.createSettingsModal();
        // index.html already ships an Indicators button; only inject one when
        // the page does not provide it.
        if (!document.querySelector('.btn-indicators-picker')) {
            this.createIndicatorsButton();
        }
        this.renderPickerList();
    },

    registry() {
        return window.ChartIndicatorRegistry || null;
    },

    activeList() {
        const reg = this.registry();
        return (reg && reg.activeIndicators) || [];
    },

    isIndicatorActive(key) {
        return this.activeList().some(i => i && i.id === key && i.visible !== false);
    },

    createIndicatorsButton() {
        const toolbar = document.querySelector('.chart-top-toolbar');
        if (!toolbar || document.getElementById('chartIndicatorsBtn')) return;

        const btn = document.createElement('button');
        btn.id = 'chartIndicatorsBtn';
        btn.className = 'tf-btn';
        btn.title = 'Indicators & Overlays (I)';
        btn.style.cssText = 'display:flex; align-items:center; gap:4px; font-weight:600; color:var(--accent); border-color:var(--accent-glow);';
        btn.innerHTML = `
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="22 12 18 12 15 21 9 3 6 12 2 12"></polyline>
            </svg>
            <span>Indicators</span>
        `;
        btn.onclick = () => this.openPicker();

        const controls = toolbar.querySelector('.chart-controls');
        if (controls) {
            toolbar.insertBefore(btn, controls);
        } else {
            toolbar.appendChild(btn);
        }
    },

    createPickerModal() {
        if (document.getElementById('indicatorPickerModal')) {
            this.modalEl = document.getElementById('indicatorPickerModal');
            return;
        }

        const modal = document.createElement('div');
        modal.id = 'indicatorPickerModal';
        modal.className = 'modal-backdrop';
        modal.style.cssText = 'position:fixed; inset:0; background:rgba(0,0,0,0.7); backdrop-filter:blur(4px); z-index:1000; display:none; align-items:center; justify-content:center; padding:16px;';

        modal.innerHTML = `
            <div class="modal-card" style="background:var(--bg-card); border:1px solid var(--border); border-radius:12px; width:100%; max-width:640px; max-height:85vh; display:flex; flex-direction:column; overflow:hidden; box-shadow:0 20px 40px rgba(0,0,0,0.6);">
                <div style="padding:16px 20px; border-bottom:1px solid var(--border); display:flex; align-items:center; justify-content:space-between;">
                    <div style="display:flex; align-items:center; gap:8px;">
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" stroke-width="2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"></polyline></svg>
                        <h3 style="font-size:16px; font-weight:700; color:var(--text-primary); margin:0;">Indicator Library & Templates</h3>
                    </div>
                    <button class="btn-sm icon-btn" onclick="ChartIndicatorPicker.closePicker()" style="width:28px; height:28px; border:none; background:transparent; color:var(--text-muted); cursor:pointer;">✕</button>
                </div>

                <div style="padding:12px 20px; background:var(--bg-secondary); border-bottom:1px solid var(--border); display:flex; align-items:center; gap:8px; overflow-x:auto;">
                    <span style="font-size:11px; font-weight:600; color:var(--text-muted); text-transform:uppercase; letter-spacing:0.5px; white-space:nowrap;">Templates:</span>
                    <button class="btn-sm" onclick="ChartIndicatorPicker.applyTemplate('trend')" style="font-size:11px; padding:4px 8px; border-radius:6px; background:var(--bg-card); border:1px solid var(--border); color:var(--text-primary); cursor:pointer;">📈 Trend</button>
                    <button class="btn-sm" onclick="ChartIndicatorPicker.applyTemplate('intraday')" style="font-size:11px; padding:4px 8px; border-radius:6px; background:var(--bg-card); border:1px solid var(--border); color:var(--text-primary); cursor:pointer;">⚡ Intraday</button>
                    <button class="btn-sm" onclick="ChartIndicatorPicker.applyTemplate('orb')" style="font-size:11px; padding:4px 8px; border-radius:6px; background:var(--bg-card); border:1px solid var(--border); color:var(--text-primary); cursor:pointer;">🎯 ORB Breakout</button>
                    <button class="btn-sm" onclick="ChartIndicatorPicker.applyTemplate('minimal')" style="font-size:11px; padding:4px 8px; border-radius:6px; background:var(--bg-card); border:1px solid var(--border); color:var(--text-primary); cursor:pointer;">🧹 Minimal</button>
                </div>

                <div style="padding:12px 20px; border-bottom:1px solid var(--border);">
                    <input type="text" id="indicatorSearchInput" placeholder="Search indicators, oscillators, tools..." style="width:100%; padding:10px 14px; background:var(--bg-primary); border:1px solid var(--border); border-radius:8px; color:var(--text-primary); font-size:13px; outline:none;" oninput="ChartIndicatorPicker.filterIndicators(this.value)">
                </div>

                <div style="flex:1; overflow-y:auto; padding:16px 20px;" id="indicatorPickerList">
                    <!-- Populated by renderPickerList() -->
                </div>

                <div style="padding:12px 20px; border-top:1px solid var(--border); background:var(--bg-secondary); display:flex; justify-content:space-between; align-items:center;">
                    <span id="activeIndicatorsCount" style="font-size:12px; color:var(--text-muted);">0 Active Indicators</span>
                    <button class="btn-sm danger" onclick="ChartIndicatorPicker.resetAll()" style="font-size:11px; padding:6px 12px; border-radius:6px; background:rgba(239,68,68,0.1); color:#ef4444; border:1px solid rgba(239,68,68,0.2); cursor:pointer;">Clear All</button>
                </div>
            </div>
        `;

        document.body.appendChild(modal);
        this.modalEl = modal;

        modal.addEventListener('click', (e) => {
            if (e.target === modal) this.closePicker();
        });
    },

    createSettingsModal() {
        if (document.getElementById('indicatorSettingsModal')) {
            this.settingsModalEl = document.getElementById('indicatorSettingsModal');
            return;
        }

        const modal = document.createElement('div');
        modal.id = 'indicatorSettingsModal';
        modal.className = 'modal-backdrop';
        modal.style.cssText = 'position:fixed; inset:0; background:rgba(0,0,0,0.7); backdrop-filter:blur(4px); z-index:1010; display:none; align-items:center; justify-content:center; padding:16px;';

        modal.innerHTML = `
            <div class="modal-card" style="background:var(--bg-card); border:1px solid var(--border); border-radius:12px; width:100%; max-width:400px; display:flex; flex-direction:column; overflow:hidden; box-shadow:0 20px 40px rgba(0,0,0,0.6);">
                <div style="padding:16px 20px; border-bottom:1px solid var(--border); display:flex; align-items:center; justify-content:space-between;">
                    <h3 id="settingsModalTitle" style="font-size:15px; font-weight:700; color:var(--text-primary); margin:0;">Indicator Settings</h3>
                    <button class="btn-sm icon-btn" onclick="ChartIndicatorPicker.closeSettings()" style="width:28px; height:28px; border:none; background:transparent; color:var(--text-muted); cursor:pointer;">✕</button>
                </div>

                <div id="settingsFormBody" style="padding:20px; display:flex; flex-direction:column; gap:16px;">
                    <!-- Dynamic form inputs -->
                </div>

                <div style="padding:12px 20px; border-top:1px solid var(--border); background:var(--bg-secondary); display:flex; justify-content:flex-end; gap:8px;">
                    <button class="btn-secondary" onclick="ChartIndicatorPicker.closeSettings()" style="padding:6px 14px; font-size:12px;">Cancel</button>
                    <button class="btn-primary" onclick="ChartIndicatorPicker.saveSettings()" style="padding:6px 14px; font-size:12px;">Save Changes</button>
                </div>
            </div>
        `;

        document.body.appendChild(modal);
        this.settingsModalEl = modal;

        modal.addEventListener('click', (e) => {
            if (e.target === modal) this.closeSettings();
        });
    },

    openPicker() {
        if (!this.modalEl) {
            this.createPickerModal();
            if (!this.settingsModalEl) this.createSettingsModal();
        }
        if (!this.controller) this.controller = window.chartController || null;
        this.renderPickerList();
        this.modalEl.style.display = 'flex';
        const input = document.getElementById('indicatorSearchInput');
        if (input) {
            input.value = '';
            input.focus();
        }
    },

    closePicker() {
        if (this.modalEl) this.modalEl.style.display = 'none';
    },

    renderPickerList(query = '') {
        const container = document.getElementById('indicatorPickerList');
        const reg = this.registry();
        if (!container || !reg) return;

        const available = reg.available || [];
        const q = query.toLowerCase().trim();

        // Group by category, preserving registry order.
        const categories = {};
        available.forEach(ind => {
            const haystack = (ind.name + ' ' + ind.category + ' ' + (ind.description || '')).toLowerCase();
            if (q && !haystack.includes(q)) return;
            if (!categories[ind.category]) categories[ind.category] = [];
            categories[ind.category].push(ind);
        });

        let activeCount = 0;
        let html = '';

        Object.keys(categories).forEach(cat => {
            html += `
                <div style="margin-bottom:16px;">
                    <div style="font-size:11px; font-weight:700; color:var(--text-muted); text-transform:uppercase; letter-spacing:0.6px; margin-bottom:8px;">${cat}</div>
                    <div style="display:flex; flex-direction:column; gap:6px;">
            `;

            categories[cat].forEach(ind => {
                const isActive = this.isIndicatorActive(ind.key);
                if (isActive) activeCount++;

                html += `
                    <div style="display:flex; align-items:center; justify-content:space-between; padding:10px 14px; background:var(--bg-secondary); border:1px solid ${isActive ? 'var(--accent)' : 'var(--border)'}; border-radius:8px;">
                        <div style="display:flex; align-items:center; gap:10px;">
                            <span style="width:12px; height:12px; border-radius:50%; background:${ind.color || '#3b82f6'}; display:inline-block;"></span>
                            <div>
                                <div style="font-size:13px; font-weight:600; color:var(--text-primary);">${ind.name}</div>
                                <div style="font-size:11px; color:var(--text-muted);">${ind.description || ''}</div>
                            </div>
                        </div>
                        <div style="display:flex; align-items:center; gap:6px;">
                            <button class="btn-sm" onclick="ChartIndicatorPicker.openSettings('${ind.key}')" title="Configure indicator settings" style="padding:4px 8px; font-size:11px; background:var(--bg-card); border:1px solid var(--border); color:var(--text-secondary); border-radius:6px; cursor:pointer;">⚙️ Settings</button>
                            <button class="btn-sm ${isActive ? 'active' : ''}" onclick="ChartIndicatorPicker.toggleIndicator('${ind.key}')" style="padding:4px 12px; font-size:11px; font-weight:600; border-radius:6px; cursor:pointer; background:${isActive ? 'var(--accent)' : 'var(--bg-card)'}; color:${isActive ? 'white' : 'var(--text-primary)'}; border:1px solid ${isActive ? 'var(--accent)' : 'var(--border)'};">
                                ${isActive ? '✓ Added' : '+ Add'}
                            </button>
                        </div>
                    </div>
                `;
            });

            html += `</div></div>`;
        });

        if (html === '') {
            const safe = String(query).replace(/[<>&"]/g, '');
            html = `<div style="text-align:center; padding:32px; color:var(--text-muted); font-size:13px;">No matching indicators found for "${safe}"</div>`;
        }

        container.innerHTML = html;

        const countEl = document.getElementById('activeIndicatorsCount');
        if (countEl) countEl.textContent = `${activeCount} Active Indicator${activeCount === 1 ? '' : 's'}`;
    },

    filterIndicators(query) {
        this.renderPickerList(query);
    },

    toggleIndicator(key) {
        const reg = this.registry();
        if (!reg) return;
        const entry = (reg.catalog || []).find(i => i.id === key);
        if (!entry) return;

        const list = reg.activeIndicators || (reg.activeIndicators = []);
        const idx = list.findIndex(i => i && i.id === key);
        if (idx >= 0) {
            list.splice(idx, 1);
        } else {
            list.push({
                id: entry.id,
                type: entry.type,
                settings: Object.assign({}, entry.settings),
                visible: true
            });
        }
        reg.saveState();
        this.renderPickerList();
        this.renderController();
    },

    openSettings(key) {
        const reg = this.registry();
        if (!reg) return;
        const entry = (reg.catalog || []).find(i => i.id === key);
        if (!entry) return;

        this.editingKey = key;
        const instance = this.activeList().find(i => i && i.id === key);
        const settings = Object.assign({}, entry.settings, instance ? instance.settings : {});
        const titleEl = document.getElementById('settingsModalTitle');
        if (titleEl) titleEl.textContent = `${entry.name} Settings`;

        const formBody = document.getElementById('settingsFormBody');
        if (!formBody) return;

        let html = '';
        if (settings.period !== undefined) {
            html += `
                <div style="display:flex; flex-direction:column; gap:6px;">
                    <label style="font-size:12px; font-weight:600; color:var(--text-secondary);">Period / Lookback Window</label>
                    <input type="number" id="settingPeriod" value="${settings.period}" min="1" max="500" style="padding:8px 12px; background:var(--bg-primary); border:1px solid var(--border); border-radius:6px; color:var(--text-primary); font-size:13px;">
                </div>
            `;
        }
        if (settings.fast !== undefined) {
            html += `
                <div style="display:flex; flex-direction:column; gap:6px;">
                    <label style="font-size:12px; font-weight:600; color:var(--text-secondary);">Fast EMA</label>
                    <input type="number" id="settingFast" value="${settings.fast}" min="1" max="100" style="padding:8px 12px; background:var(--bg-primary); border:1px solid var(--border); border-radius:6px; color:var(--text-primary); font-size:13px;">
                </div>
            `;
        }
        if (settings.slow !== undefined) {
            html += `
                <div style="display:flex; flex-direction:column; gap:6px;">
                    <label style="font-size:12px; font-weight:600; color:var(--text-secondary);">Slow EMA</label>
                    <input type="number" id="settingSlow" value="${settings.slow}" min="2" max="200" style="padding:8px 12px; background:var(--bg-primary); border:1px solid var(--border); border-radius:6px; color:var(--text-primary); font-size:13px;">
                </div>
            `;
        }
        if (settings.signal !== undefined) {
            html += `
                <div style="display:flex; flex-direction:column; gap:6px;">
                    <label style="font-size:12px; font-weight:600; color:var(--text-secondary);">Signal Period</label>
                    <input type="number" id="settingSignal" value="${settings.signal}" min="1" max="100" style="padding:8px 12px; background:var(--bg-primary); border:1px solid var(--border); border-radius:6px; color:var(--text-primary); font-size:13px;">
                </div>
            `;
        }
        if (settings.stdDev !== undefined) {
            html += `
                <div style="display:flex; flex-direction:column; gap:6px;">
                    <label style="font-size:12px; font-weight:600; color:var(--text-secondary);">Standard Deviation</label>
                    <input type="number" id="settingStdDev" value="${settings.stdDev}" min="0.5" max="5" step="0.1" style="padding:8px 12px; background:var(--bg-primary); border:1px solid var(--border); border-radius:6px; color:var(--text-primary); font-size:13px;">
                </div>
            `;
        }
        if (settings.color !== undefined) {
            html += `
                <div style="display:flex; flex-direction:column; gap:6px;">
                    <label style="font-size:12px; font-weight:600; color:var(--text-secondary);">Line Color</label>
                    <input type="color" id="settingColor" value="${settings.color}" style="width:100%; height:38px; padding:2px; background:var(--bg-primary); border:1px solid var(--border); border-radius:6px; cursor:pointer;">
                </div>
            `;
        }
        if (settings.width !== undefined) {
            html += `
                <div style="display:flex; flex-direction:column; gap:6px;">
                    <label style="font-size:12px; font-weight:600; color:var(--text-secondary);">Line Width</label>
                    <input type="number" id="settingWidth" value="${settings.width}" min="1" max="4" style="padding:8px 12px; background:var(--bg-primary); border:1px solid var(--border); border-radius:6px; color:var(--text-primary); font-size:13px;">
                </div>
            `;
        }

        if (html === '') {
            html = `<div style="font-size:13px; color:var(--text-muted); text-align:center; padding:16px;">This indicator uses standard default parameters.</div>`;
        }

        formBody.innerHTML = html;
        if (this.settingsModalEl) this.settingsModalEl.style.display = 'flex';
    },

    closeSettings() {
        if (this.settingsModalEl) this.settingsModalEl.style.display = 'none';
        this.editingKey = null;
    },

    saveSettings() {
        const reg = this.registry();
        const key = this.editingKey;
        if (!reg || !key) return;
        const entry = (reg.catalog || []).find(i => i.id === key);
        if (!entry) return;

        const readNumber = (id) => {
            const el = document.getElementById(id);
            if (!el) return undefined;
            const n = Number(el.value);
            return Number.isFinite(n) ? n : undefined;
        };

        const patch = {};
        const period = readNumber('settingPeriod');
        if (period !== undefined) patch.period = Math.max(1, Math.round(period));
        const fast = readNumber('settingFast');
        if (fast !== undefined) patch.fast = Math.max(1, Math.round(fast));
        const slow = readNumber('settingSlow');
        if (slow !== undefined) patch.slow = Math.max(2, Math.round(slow));
        const signal = readNumber('settingSignal');
        if (signal !== undefined) patch.signal = Math.max(1, Math.round(signal));
        const stdDev = readNumber('settingStdDev');
        if (stdDev !== undefined) patch.stdDev = stdDev;
        const width = readNumber('settingWidth');
        if (width !== undefined) patch.width = Math.max(1, Math.min(4, Math.round(width)));
        const colorEl = document.getElementById('settingColor');
        if (colorEl) patch.color = colorEl.value;

        Object.assign(entry.settings, patch);
        const instance = this.activeList().find(i => i && i.id === key);
        if (instance) instance.settings = Object.assign({}, instance.settings, patch);

        reg.saveState();
        this.closeSettings();
        this.renderPickerList();
        this.renderController();
    },

    applyTemplate(templateName) {
        const reg = this.registry();
        if (!reg) return;
        const canonical = {
            trend: 'Trend',
            intraday: 'Intraday',
            orb: 'ORB',
            minimal: 'Minimal'
        }[String(templateName).toLowerCase()] || templateName;
        const ids = (reg.templates && reg.templates[canonical]) || [];
        const catalog = reg.catalog || [];

        reg.activeIndicators = ids
            .map(id => catalog.find(c => c.id === id))
            .filter(Boolean)
            .map(c => ({
                id: c.id,
                type: c.type,
                settings: Object.assign({}, c.settings),
                visible: true
            }));

        reg.saveState();
        this.renderPickerList();
        this.renderController();
    },

    resetAll() {
        const reg = this.registry();
        if (!reg) return;
        reg.activeIndicators = [];
        reg.saveState();
        this.renderPickerList();
        this.renderController();
    },

    renderController() {
        const controller = this.controller || window.chartController;
        if (controller && typeof controller.renderActiveIndicators === 'function') {
            controller.renderActiveIndicators();
        }
    }
};

window.ChartIndicatorPicker = ChartIndicatorPicker;
