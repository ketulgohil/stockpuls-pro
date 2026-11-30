/**
 * Trades Store - Paper Trading Trade History Management
 */

import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type { Trade } from '@/api/endpoints';

interface TradesState {
  trades: Trade[];
  addTrade: (trade: Omit<Trade, 'id'>) => void;
  getTradesBySymbol: (symbol: string) => Trade[];
  getTradesByDateRange: (start: number, end: number) => Trade[];
  getWinningTrades: () => Trade[];
  getLosingTrades: () => Trade[];
  clearTrades: () => void;
}

const generateId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;

export const useTradesStore = create<TradesState>()(
  persist(
    (set, get) => ({
      trades: [],

      addTrade: (trade) =>
        set((state) => ({
          trades: [{ ...trade, id: generateId() }, ...state.trades],
        })),

      getTradesBySymbol: (symbol) => get().trades.filter((t) => t.symbol === symbol),

      getTradesByDateRange: (start, end) =>
        get().trades.filter((t) => t.entryTime >= start && t.entryTime <= end),

      getWinningTrades: () => get().trades.filter((t) => t.pnl > 0),

      getLosingTrades: () => get().trades.filter((t) => t.pnl < 0),

      clearTrades: () => set({ trades: [] }),
    }),
    {
      name: 'stockpulse-paper-trading-trades',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({ trades: state.trades }),
    }
  )
);