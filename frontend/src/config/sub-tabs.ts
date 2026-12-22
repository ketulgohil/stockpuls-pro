// Sub-tab configuration for navigation desks

export const SUB_TAB_MAP: Record<string, string[]> = {
  upstox: ['scanner', 'orb', 'signals', 'paper', 'backtest'],
  traderdesk: ['step-1', 'step-2', 'step-3', 'step-4', 'step-5', 'step-6', 'step-7', 'step-8', 'step-9', 'step-10'],
  'paper-trading': ['positions', 'orders', 'eligible', 'analytics', 'journal', 'equity', 'capital', 'auto-trade', 'experiment'],
};

export const SUB_TAB_LABELS: Record<string, string> = {
  scanner: 'Scanner',
  orb: 'ORB Tracker',
  signals: 'Signals',
  paper: 'Paper Trade',
  backtest: 'Backtest',
  'step-1': '1. Scanner',
  'step-2': '2. Entry',
  'step-3': '3. Exit',
  'step-4': '4. Sizing',
  'step-5': '5. Risk',
  'step-6': '6. Orders',
  'step-7': '7. Time Machine',
  'step-8': '8. Institutional',
  'step-9': '9. Analyst',
  'step-10': '10. Alerts',
  positions: 'Positions',
  orders: 'Orders',
  analytics: 'Analytics',
  journal: 'Journal',
  equity: 'Equity Curve',
  capital: 'Capital Mgmt',
  experiment: 'Experiment',
  eligible: 'Eligible Stocks',
  'auto-trade': 'Auto Trade',
};
