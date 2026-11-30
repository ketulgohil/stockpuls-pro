/**
 * Positions Store - Paper Trading Positions Management
 */

import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type { Position, PositionType, Trade } from '@/api/endpoints';
import { useTradesStore } from './useTradesStore';
import { useEquityStore } from './useEquityStore';

interface PositionsState {
  positions: Position[];
  updatePosition: (symbol: string, updates: Partial<Position>) => void;
  closePosition: (symbol: string, exitPrice: number) => void;
  getPosition: (symbol: string) => Position | undefined;
  getPositionsByType: (type: PositionType) => Position[];
  getTotalUnrealizedPnl: () => number;
  getTotalDayChange: () => number;
  clearPositions: () => void;
}

export const usePositionsStore = create<PositionsState>()(
  persist(
    (set, get) => ({
      positions: [],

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

          const newTrade: Omit<Trade, 'id'> = {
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
            tags: [] as string[],
            notes: '',
          };

          // Add trade to trades store
          useTradesStore.getState().addTrade(newTrade);

          // Update equity curve
          const remainingPositions = state.positions.filter((p) => p.symbol !== symbol);
          const positionsValue = remainingPositions.reduce((sum, p) => sum + p.quantity * p.currentPrice, 0);
          const newCash = state.positions.find((p) => p.symbol === symbol)?.quantity
            ? state.positions.find((p) => p.symbol === symbol)!.quantity * exitPrice
            : 0;

          useEquityStore.getState().addEquityPoint({
            timestamp: Date.now(),
            equity: state.positions.reduce((sum, p) => sum + p.quantity * p.currentPrice, 0) + newCash,
            cash: newCash,
            positionsValue,
            drawdown: Math.max(0, 1000000 - (positionsValue + newCash)), // Using initial capital
            drawdownPct: 0,
          });

          return {
            positions: remainingPositions,
          };
        }),

      getPosition: (symbol) => get().positions.find((p) => p.symbol === symbol),

      getPositionsByType: (type) => get().positions.filter((p) => p.type === type),

      getTotalUnrealizedPnl: () => get().positions.reduce((sum, p) => sum + p.unrealizedPnl, 0),

      getTotalDayChange: () => get().positions.reduce((sum, p) => sum + p.dayChange, 0),

      clearPositions: () => set({ positions: [] }),
    }),
    {
      name: 'stockpulse-paper-trading-positions',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({ positions: state.positions }),
    }
  )
);