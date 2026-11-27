import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';

export type OrderType = 'MARKET' | 'LIMIT' | 'SL' | 'SL-M';
export type OrderSide = 'BUY' | 'SELL';
export type OrderStatus = 'PENDING' | 'OPEN' | 'FILLED' | 'PARTIAL' | 'CANCELLED' | 'REJECTED';
export type PositionType = 'LONG' | 'SHORT';

export interface Order {
  id: string;
  symbol: string;
  name: string;
  type: OrderType;
  side: OrderSide;
  quantity: number;
  price: number;
  triggerPrice?: number;
  status: OrderStatus;
  filledQuantity: number;
  averagePrice: number;
  timestamp: number;
  tag?: string;
}

export interface Position {
  id: string;
  symbol: string;
  name: string;
  type: PositionType;
  quantity: number;
  entryPrice: number;
  currentPrice: number;
  mtm: number;
  unrealizedPnl: number;
  realizedPnl: number;
  dayChange: number;
  dayChangePct: number;
  timestamp: number;
}

export interface Trade {
  id: string;
  symbol: string;
  name: string;
  side: OrderSide;
  quantity: number;
  entryPrice: number;
  exitPrice: number;
  pnl: number;
  pnlPct: number;
  entryTime: number;
  exitTime: number;
  duration: number; // minutes
  tags: string[];
  notes: string;
}

export interface EquityPoint {
  timestamp: number;
  equity: number;
  cash: number;
  positionsValue: number;
  drawdown: number;
  drawdownPct: number;
}

export interface JournalEntry {
  id: string;
  tradeId: string;
  symbol: string;
  date: number;
  setup: string;
  thesis: string;
  emotions?: string;
  lessons?: string;
  rating: number; // 1-5
  tags: string[];
}

export interface CapitalConfig {
  initialCapital: number;
  maxPositions: number;
  maxPositionSizePct: number;
  maxDailyLossPct: number;
  maxDrawdownPct: number;
  riskPerTradePct: number;
}

export interface AutoTradeConfig {
  enabled: boolean;
  strategy: string;
  symbols: string[];
  capitalAllocation: number;
  maxOrdersPerDay: number;
  riskParams: {
    stopLossPct: number;
    takeProfitPct: number;
    trailingStopPct: number;
  };
  schedule: {
    startTime: string; // HH:mm
    endTime: string;
    timezone: string;
  };
  filters: {
    minVolume: number;
    maxSpreadPct: number;
    requireOrbBreakout: boolean;
    requireVwapAbove: boolean;
  };
}

interface PaperTradingState {
  // Cash & Capital
  cash: number;
  initialCapital: number;
  capitalConfig: CapitalConfig;

  // Orders
  orders: Order[];
  addOrder: (order: Omit<Order, 'id' | 'timestamp' | 'filledQuantity' | 'averagePrice' | 'status'>) => string;
  updateOrder: (id: string, updates: Partial<Order>) => void;
  cancelOrder: (id: string) => void;

  // Positions
  positions: Position[];
  updatePosition: (symbol: string, updates: Partial<Position>) => void;
  closePosition: (symbol: string, exitPrice: number) => void;

  // Trades (History)
  trades: Trade[];
  addTrade: (trade: Omit<Trade, 'id'>) => void;

  // Equity Curve
  equityCurve: EquityPoint[];
  addEquityPoint: (point: EquityPoint) => void;

  // Journal
  journalEntries: JournalEntry[];
  addJournalEntry: (entry: Omit<JournalEntry, 'id'>) => void;
  updateJournalEntry: (id: string, updates: Partial<JournalEntry>) => void;
  deleteJournalEntry: (id: string) => void;

  // Auto-Trade
  autoTradeConfig: AutoTradeConfig;
  setAutoTradeConfig: (config: Partial<AutoTradeConfig>) => void;
  toggleAutoTrade: () => void;

  // Analytics computed
  getTotalPnl: () => number;
  getTotalPnlPct: () => number;
  getWinRate: () => number;
  getProfitFactor: () => number;
  getSharpeRatio: () => number;
  getMaxDrawdown: () => number;
  getAvgWin: () => number;
  getAvgLoss: () => number;
  getExpectancy: () => number;

  // Actions
  resetAccount: () => void;
  deposit: (amount: number) => void;
  withdraw: (amount: number) => void;
}

const generateId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;

const DEFAULT_CAPITAL_CONFIG: CapitalConfig = {
  initialCapital: 1000000,
  maxPositions: 10,
  maxPositionSizePct: 10,
  maxDailyLossPct: 5,
  maxDrawdownPct: 15,
  riskPerTradePct: 2,
};

const DEFAULT_AUTO_TRADE_CONFIG: AutoTradeConfig = {
  enabled: false,
  strategy: 'ORB_Momentum',
  symbols: ['RELIANCE', 'TCS', 'HDFCBANK', 'INFY', 'ICICIBANK'],
  capitalAllocation: 500000,
  maxOrdersPerDay: 20,
  riskParams: {
    stopLossPct: 1.5,
    takeProfitPct: 3.0,
    trailingStopPct: 1.0,
  },
  schedule: {
    startTime: '09:15',
    endTime: '15:15',
    timezone: 'Asia/Kolkata',
  },
  filters: {
    minVolume: 500000,
    maxSpreadPct: 0.1,
    requireOrbBreakout: true,
    requireVwapAbove: true,
  },
};

const MOCK_POSITIONS: Position[] = [
  {
    id: 'pos-1',
    symbol: 'RELIANCE',
    name: 'Reliance Industries',
    type: 'LONG',
    quantity: 50,
    entryPrice: 2945.20,
    currentPrice: 2980.40,
    mtm: 1760.00,
    unrealizedPnl: 1760.00,
    realizedPnl: 0,
    dayChange: 35.20,
    dayChangePct: 1.19,
    timestamp: Date.now() - 86400000,
  },
  {
    id: 'pos-2',
    symbol: 'TCS',
    name: 'Tata Consultancy',
    type: 'LONG',
    quantity: 25,
    entryPrice: 4080.50,
    currentPrice: 4120.10,
    mtm: 990.00,
    unrealizedPnl: 990.00,
    realizedPnl: 0,
    dayChange: 39.60,
    dayChangePct: 0.97,
    timestamp: Date.now() - 172800000,
  },
  {
    id: 'pos-3',
    symbol: 'INFY',
    name: 'Infosys',
    type: 'LONG',
    quantity: 30,
    entryPrice: 1860.00,
    currentPrice: 1845.00,
    mtm: -450.00,
    unrealizedPnl: -450.00,
    realizedPnl: 0,
    dayChange: -15.00,
    dayChangePct: -0.81,
    timestamp: Date.now() - 259200000,
  },
];

const MOCK_TRADES: Trade[] = [
  {
    id: 'trade-1',
    symbol: 'HDFCBANK',
    name: 'HDFC Bank',
    side: 'BUY',
    quantity: 40,
    entryPrice: 1720.00,
    exitPrice: 1755.00,
    pnl: 1400.00,
    pnlPct: 2.03,
    entryTime: Date.now() - 604800000,
    exitTime: Date.now() - 432000000,
    duration: 2880,
    tags: ['ORB', 'VWAP_Bounce'],
    notes: 'Clean ORB breakout with volume confirmation',
  },
  {
    id: 'trade-2',
    symbol: 'SBIN',
    name: 'State Bank of India',
    side: 'BUY',
    quantity: 100,
    entryPrice: 810.00,
    exitPrice: 795.00,
    pnl: -1500.00,
    pnlPct: -1.85,
    entryTime: Date.now() - 1209600000,
    exitTime: Date.now() - 1036800000,
    duration: 2880,
    tags: ['Breakout_Fail'],
    notes: 'False breakout, reversed at resistance',
  },
  {
    id: 'trade-3',
    symbol: 'BHARTIARTL',
    name: 'Bharti Airtel',
    side: 'BUY',
    quantity: 60,
    entryPrice: 1420.00,
    exitPrice: 1465.00,
    pnl: 2700.00,
    pnlPct: 3.17,
    entryTime: Date.now() - 1814400000,
    exitTime: Date.now() - 1641600000,
    duration: 2880,
    tags: ['Trend_Follow', 'EMA_Cross'],
    notes: 'EMA 20/50 golden cross, strong trend',
  },
  {
    id: 'trade-4',
    symbol: 'ITC',
    name: 'ITC Ltd',
    side: 'SELL',
    quantity: 200,
    entryPrice: 455.00,
    exitPrice: 440.00,
    pnl: 3000.00,
    pnlPct: 3.30,
    entryTime: Date.now() - 2419200000,
    exitTime: Date.now() - 2246400000,
    duration: 2880,
    tags: ['Short', 'Resistance_Rejection'],
    notes: 'Rejected at 52-week high, bearish divergence',
  },
  {
    id: 'trade-5',
    symbol: 'LT',
    name: 'Larsen & Toubro',
    side: 'BUY',
    quantity: 20,
    entryPrice: 3400.00,
    exitPrice: 3350.00,
    pnl: -1000.00,
    pnlPct: -1.47,
    entryTime: Date.now() - 3024000000,
    exitTime: Date.now() - 2851200000,
    duration: 2880,
    tags: ['Gap_Down'],
    notes: 'Gap down on weak guidance, stopped out',
  },
];

const MOCK_EQUITY_CURVE: EquityPoint[] = (() => {
  const data: EquityPoint[] = [];
  let equity = 1000000;
  let cash = 1000000;
  const now = Date.now();

  for (let i = 30; i >= 0; i--) {
    const timestamp = now - i * 86400000;
    const dailyChange = (Math.random() - 0.48) * 25000; // Slight positive drift
    equity += dailyChange;
    cash = equity - 50000; // Approx positions value
    const drawdown = Math.max(0, 1000000 - equity);
    const drawdownPct = (drawdown / 1000000) * 100;

    data.push({
      timestamp,
      equity: Number(equity.toFixed(2)),
      cash: Number(cash.toFixed(2)),
      positionsValue: 50000,
      drawdown: Number(drawdown.toFixed(2)),
      drawdownPct: Number(drawdownPct.toFixed(2)),
    });
  }
  return data;
})();

const MOCK_JOURNAL: JournalEntry[] = [
  {
    id: 'journal-1',
    tradeId: 'trade-1',
    symbol: 'HDFCBANK',
    date: Date.now() - 432000000,
    setup: 'ORB Breakout on 15m timeframe',
    thesis: 'Price broke 15m opening range high with 3.2x average volume. VWAP acting as support.',
    emotions: 'Confident, followed plan',
    lessons: 'Volume confirmation is key for ORB trades',
    rating: 5,
    tags: ['ORB', 'Win'],
  },
  {
    id: 'journal-2',
    tradeId: 'trade-2',
    symbol: 'SBIN',
    date: Date.now() - 1036800000,
    setup: 'Breakout above resistance',
    thesis: 'Stock breaking 52-week high on news',
    emotions: 'FOMO, chased the breakout',
    lessons: 'Wait for pullback to VWAP, don\'t chase',
    rating: 2,
    tags: ['Breakout', 'Loss', 'Lesson'],
  },
];

export const usePaperTradingStore = create<PaperTradingState>()(
  persist(
    (set, get) => ({
      // Initial State
      cash: 950000,
      initialCapital: 1000000,
      capitalConfig: DEFAULT_CAPITAL_CONFIG,

      orders: [],
      positions: MOCK_POSITIONS,
      trades: MOCK_TRADES,
      equityCurve: MOCK_EQUITY_CURVE,
      journalEntries: MOCK_JOURNAL,
      autoTradeConfig: DEFAULT_AUTO_TRADE_CONFIG,

      // Orders
      addOrder: (order) => {
        const id = generateId();
        const newOrder: Order = {
          ...order,
          id,
          timestamp: Date.now(),
          filledQuantity: 0,
          averagePrice: 0,
          status: 'PENDING',
        };
        set((state) => ({ orders: [newOrder, ...state.orders] }));
        return id;
      },

      updateOrder: (id, updates) =>
        set((state) => ({
          orders: state.orders.map((o) => (o.id === id ? { ...o, ...updates } : o)),
        })),

      cancelOrder: (id) =>
        set((state) => ({
          orders: state.orders.map((o) =>
            o.id === id && (o.status === 'PENDING' || o.status === 'OPEN')
              ? { ...o, status: 'CANCELLED' }
              : o
          ),
        })),

      // Positions
      updatePosition: (symbol, updates) =>
        set((state) => ({
          positions: state.positions.map((p) =>
            p.symbol === symbol ? { ...p, ...updates } : p
          ),
        })),

      closePosition: (symbol, exitPrice) =>
        set((state) => {
          const position = state.positions.find((p) => p.symbol === symbol);
          if (!position) return state;

          const pnl = position.type === 'LONG'
            ? (exitPrice - position.entryPrice) * position.quantity
            : (position.entryPrice - exitPrice) * position.quantity;
          const pnlPct = (pnl / (position.entryPrice * position.quantity)) * 100;

          const newTrade: Trade = {
            id: generateId(),
            symbol: position.symbol,
            name: position.name,
            side: position.type === 'LONG' ? 'SELL' : 'BUY',
            quantity: position.quantity,
            entryPrice: position.entryPrice,
            exitPrice,
            pnl,
            pnlPct,
            entryTime: position.timestamp,
            exitTime: Date.now(),
            duration: Math.round((Date.now() - position.timestamp) / 60000),
            tags: [],
            notes: '',
          };

          return {
            positions: state.positions.filter((p) => p.symbol !== symbol),
            trades: [newTrade, ...state.trades],
            cash: state.cash + position.quantity * exitPrice,
            equityCurve: [
              ...state.equityCurve,
              {
                timestamp: Date.now(),
                equity: state.cash + position.quantity * exitPrice + state.positions.reduce((sum, p) => sum + p.quantity * p.currentPrice, 0),
                cash: state.cash + position.quantity * exitPrice,
                positionsValue: state.positions.filter((p) => p.symbol !== symbol).reduce((sum, p) => sum + p.quantity * p.currentPrice, 0),
                drawdown: Math.max(0, state.initialCapital - (state.cash + position.quantity * exitPrice + state.positions.reduce((sum, p) => sum + p.quantity * p.currentPrice, 0))),
                drawdownPct: 0,
              },
            ],
          };
        }),

      // Trades
      addTrade: (trade) =>
        set((state) => ({
          trades: [{ ...trade, id: generateId() }, ...state.trades],
        })),

      // Equity Curve
      addEquityPoint: (point) =>
        set((state) => ({
          equityCurve: [...state.equityCurve.slice(-500), point],
        })),

      // Journal
      addJournalEntry: (entry) =>
        set((state) => ({
          journalEntries: [{ ...entry, id: generateId() }, ...state.journalEntries],
        })),

      updateJournalEntry: (id, updates) =>
        set((state) => ({
          journalEntries: state.journalEntries.map((j) =>
            j.id === id ? { ...j, ...updates } : j
          ),
        })),

      deleteJournalEntry: (id) =>
        set((state) => ({
          journalEntries: state.journalEntries.filter((j) => j.id !== id),
        })),

      // Auto-Trade
      setAutoTradeConfig: (config) =>
        set((state) => ({
          autoTradeConfig: { ...state.autoTradeConfig, ...config },
        })),

      toggleAutoTrade: () =>
        set((state) => ({
          autoTradeConfig: { ...state.autoTradeConfig, enabled: !state.autoTradeConfig.enabled },
        })),

      // Analytics
      getTotalPnl: () => {
        const state = get();
        const unrealized = state.positions.reduce((sum, p) => sum + p.unrealizedPnl, 0);
        const realized = state.trades.reduce((sum, t) => sum + t.pnl, 0);
        return unrealized + realized;
      },

      getTotalPnlPct: () => {
        const state = get();
        const totalPnl = get().getTotalPnl();
        return (totalPnl / state.initialCapital) * 100;
      },

      getWinRate: () => {
        const trades = get().trades;
        if (trades.length === 0) return 0;
        const wins = trades.filter((t) => t.pnl > 0).length;
        return (wins / trades.length) * 100;
      },

      getProfitFactor: () => {
        const trades = get().trades;
        const grossProfit = trades.filter((t) => t.pnl > 0).reduce((sum, t) => sum + t.pnl, 0);
        const grossLoss = Math.abs(trades.filter((t) => t.pnl < 0).reduce((sum, t) => sum + t.pnl, 0));
        return grossLoss === 0 ? grossProfit > 0 ? Infinity : 0 : grossProfit / grossLoss;
      },

      getSharpeRatio: () => {
        const trades = get().trades;
        if (trades.length < 2) return 0;
        const returns = trades.map((t) => t.pnlPct / 100);
        const avgReturn = returns.reduce((sum, r) => sum + r, 0) / returns.length;
        const stdDev = Math.sqrt(returns.reduce((sum, r) => sum + Math.pow(r - avgReturn, 2), 0) / returns.length);
        return stdDev === 0 ? 0 : (avgReturn / stdDev) * Math.sqrt(252); // Annualized
      },

      getMaxDrawdown: () => {
        const equity = get().equityCurve.map((e) => e.equity);
        if (equity.length === 0) return 0;
        let peak = equity[0];
        let maxDD = 0;
        for (const val of equity) {
          if (val > peak) peak = val;
          const dd = ((peak - val) / peak) * 100;
          if (dd > maxDD) maxDD = dd;
        }
        return maxDD;
      },

      getAvgWin: () => {
        const wins = get().trades.filter((t) => t.pnl > 0);
        if (wins.length === 0) return 0;
        return wins.reduce((sum, t) => sum + t.pnl, 0) / wins.length;
      },

      getAvgLoss: () => {
        const losses = get().trades.filter((t) => t.pnl < 0);
        if (losses.length === 0) return 0;
        return losses.reduce((sum, t) => sum + t.pnl, 0) / losses.length;
      },

      getExpectancy: () => {
        const trades = get().trades;
        if (trades.length === 0) return 0;
        const winRate = get().getWinRate() / 100;
        const avgWin = get().getAvgWin();
        const avgLoss = Math.abs(get().getAvgLoss());
        return winRate * avgWin - (1 - winRate) * avgLoss;
      },

      // Account Actions
      resetAccount: () =>
        set({
          cash: 1000000,
          initialCapital: 1000000,
          orders: [],
          positions: [],
          trades: [],
          equityCurve: [{
            timestamp: Date.now(),
            equity: 1000000,
            cash: 1000000,
            positionsValue: 0,
            drawdown: 0,
            drawdownPct: 0,
          }],
          journalEntries: [],
        }),

      deposit: (amount) =>
        set((state) => ({
          cash: state.cash + amount,
          initialCapital: state.initialCapital + amount,
        })),

      withdraw: (amount) =>
        set((state) => ({
          cash: Math.max(0, state.cash - amount),
        })),
    }),
    {
      name: 'stockpulse-paper-trading',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({
        cash: state.cash,
        initialCapital: state.initialCapital,
        capitalConfig: state.capitalConfig,
        orders: state.orders,
        positions: state.positions,
        trades: state.trades,
        equityCurve: state.equityCurve.slice(-100),
        journalEntries: state.journalEntries,
        autoTradeConfig: state.autoTradeConfig,
      }),
    }
  )
);