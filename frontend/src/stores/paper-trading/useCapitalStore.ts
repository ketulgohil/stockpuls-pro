/**
 * Capital Store - Paper Trading Capital Configuration & Account Management
 */

import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type { CapitalConfig, AutoTradeConfig } from '@/api/endpoints';
import { DEFAULT_CAPITAL_CONFIG, DEFAULT_AUTO_TRADE_CONFIG } from '@/mocks/config';
import { useEquityStore } from './useEquityStore';
import { usePositionsStore } from './usePositionsStore';
import { useTradesStore } from './useTradesStore';
import { useOrdersStore } from './useOrdersStore';
import { useJournalStore } from './useJournalStore';

interface CapitalState {
  // Cash & Capital
  cash: number;
  initialCapital: number;
  capitalConfig: CapitalConfig;

  // Auto-Trade
  autoTradeConfig: AutoTradeConfig;

  // Actions
  setCash: (amount: number) => void;
  deposit: (amount: number) => void;
  withdraw: (amount: number) => void;
  resetAccount: () => void;
  setCapitalConfig: (config: Partial<CapitalConfig>) => void;
  setAutoTradeConfig: (config: Partial<AutoTradeConfig>) => void;
  toggleAutoTrade: () => void;

  // Analytics (computed)
  getTotalPnl: () => number;
  getTotalPnlPct: () => number;
  getWinRate: () => number;
  getProfitFactor: () => number;
  getSharpeRatio: () => number;
  getMaxDrawdown: () => number;
  getAvgWin: () => number;
  getAvgLoss: () => number;
  getExpectancy: () => number;
}

export const useCapitalStore = create<CapitalState>()(
  persist(
    (set, get) => ({
      // Initial State
      cash: DEFAULT_CAPITAL_CONFIG.initialCapital,
      initialCapital: DEFAULT_CAPITAL_CONFIG.initialCapital,
      capitalConfig: DEFAULT_CAPITAL_CONFIG,
      autoTradeConfig: DEFAULT_AUTO_TRADE_CONFIG,

      // Cash Actions
      setCash: (amount) => set({ cash: amount }),

      deposit: (amount) =>
        set((state) => ({
          cash: state.cash + amount,
          initialCapital: state.initialCapital + amount,
        })),

      withdraw: (amount) =>
        set((state) => ({
          cash: Math.max(0, state.cash - amount),
        })),

      resetAccount: () => {
        usePositionsStore.getState().clearPositions();
        useOrdersStore.getState().clearOrders();
        useTradesStore.getState().clearTrades();
        useJournalStore.getState().clearJournal();
        useEquityStore.getState().resetEquityCurve(DEFAULT_CAPITAL_CONFIG.initialCapital);
        set({
          cash: DEFAULT_CAPITAL_CONFIG.initialCapital,
          initialCapital: DEFAULT_CAPITAL_CONFIG.initialCapital,
        });
      },

      // Config Actions
      setCapitalConfig: (config) =>
        set((state) => {
          const nextConfig = { ...state.capitalConfig, ...config };
          if (
            typeof config.initialCapital === 'number'
            && Number.isFinite(config.initialCapital)
            && config.initialCapital > 0
            && config.initialCapital !== state.initialCapital
          ) {
            const delta = config.initialCapital - state.initialCapital;
            const nextCash = Math.max(0, Math.round((state.cash + delta) * 100) / 100);
            return {
              capitalConfig: nextConfig,
              initialCapital: config.initialCapital,
              cash: nextCash,
            };
          }
          return { capitalConfig: nextConfig };
        }),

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
        const positions = usePositionsStore.getState().positions;
        const trades = useTradesStore.getState().trades;
        const unrealized = positions.reduce((sum: number, p: { unrealizedPnl: number }) => sum + p.unrealizedPnl, 0);
        const realized = trades.reduce((sum: number, t: { pnl: number }) => sum + t.pnl, 0);
        return unrealized + realized;
      },

      getTotalPnlPct: () => {
        const totalPnl = get().getTotalPnl();
        return (totalPnl / get().initialCapital) * 100;
      },

      getWinRate: () => {
        const trades = useTradesStore.getState().trades;
        if (trades.length === 0) return 0;
        const wins = trades.filter((t: { pnl: number }) => t.pnl > 0).length;
        return (wins / trades.length) * 100;
      },

      getProfitFactor: () => {
        const trades = useTradesStore.getState().trades;
        const grossProfit = trades.filter((t: { pnl: number }) => t.pnl > 0).reduce((sum: number, t: { pnl: number }) => sum + t.pnl, 0);
        const grossLoss = Math.abs(trades.filter((t: { pnl: number }) => t.pnl < 0).reduce((sum: number, t: { pnl: number }) => sum + t.pnl, 0));
        return grossLoss === 0 ? (grossProfit > 0 ? Infinity : 0) : grossProfit / grossLoss;
      },

      getSharpeRatio: () => {
        const trades = useTradesStore.getState().trades;
        if (trades.length < 2) return 0;
        const returns = trades.map((t: { pnlPct: number }) => t.pnlPct / 100);
        const avgReturn = returns.reduce((sum: number, r: number) => sum + r, 0) / returns.length;
        const stdDev = Math.sqrt(returns.reduce((sum: number, r: number) => sum + Math.pow(r - avgReturn, 2), 0) / returns.length);
        return stdDev === 0 ? 0 : (avgReturn / stdDev) * Math.sqrt(252);
      },

      getMaxDrawdown: () => {
        return useEquityStore.getState().getMaxDrawdown();
      },

      getAvgWin: () => {
        const wins = useTradesStore.getState().trades.filter((t: { pnl: number }) => t.pnl > 0);
        if (wins.length === 0) return 0;
        return wins.reduce((sum: number, t: { pnl: number }) => sum + t.pnl, 0) / wins.length;
      },

      getAvgLoss: () => {
        const losses = useTradesStore.getState().trades.filter((t: { pnl: number }) => t.pnl < 0);
        if (losses.length === 0) return 0;
        return losses.reduce((sum: number, t: { pnl: number }) => sum + t.pnl, 0) / losses.length;
      },

      getExpectancy: () => {
        const winRate = get().getWinRate() / 100;
        const avgWin = get().getAvgWin();
        const avgLoss = Math.abs(get().getAvgLoss());
        return winRate * avgWin - (1 - winRate) * avgLoss;
      },
    }),
    {
      name: 'stockpulse-paper-trading-capital',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({
        cash: state.cash,
        initialCapital: state.initialCapital,
        capitalConfig: state.capitalConfig,
        autoTradeConfig: state.autoTradeConfig,
      }),
    }
  )
);