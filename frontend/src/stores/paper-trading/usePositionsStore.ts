/**
 * Positions Store - Paper Trading Positions Management
 */

import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type { Position, PositionType, Trade } from '@/api/endpoints';
import { useTradesStore } from './useTradesStore';
import { useEquityStore } from './useEquityStore';
import { useCapitalStore } from './useCapitalStore';

interface PositionsState {
  positions: Position[];
  openOrUpdatePosition: (params: {
    symbol: string;
    name: string;
    type: PositionType;
    quantity: number;
    price: number;
  }) => void;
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

      openOrUpdatePosition: ({ symbol, name, type, quantity, price }) =>
        set((state) => {
          const existing = state.positions.find((p) => p.symbol === symbol);
          if (!existing) {
            const newPosition: Position = {
              id: `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`,
              symbol,
              name,
              type,
              quantity,
              entryPrice: price,
              currentPrice: price,
              mtm: 0,
              unrealizedPnl: 0,
              realizedPnl: 0,
              dayChange: 0,
              dayChangePct: 0,
              timestamp: Date.now(),
            };
            return { positions: [newPosition, ...state.positions] };
          }

          if (existing.type === type) {
            const totalQty = existing.quantity + quantity;
            const avgEntry = (existing.entryPrice * existing.quantity + price * quantity) / totalQty;
            return {
              positions: state.positions.map((p) =>
                p.symbol === symbol
                  ? { ...p, quantity: totalQty, entryPrice: avgEntry, currentPrice: price }
                  : p
              ),
            };
          }

          // Opposite side reduces or flips position
          if (quantity < existing.quantity) {
            const remainingQty = existing.quantity - quantity;
            return {
              positions: state.positions.map((p) =>
                p.symbol === symbol
                  ? { ...p, quantity: remainingQty, currentPrice: price }
                  : p
              ),
            };
          }
          if (quantity === existing.quantity) {
            return { positions: state.positions.filter((p) => p.symbol !== symbol) };
          }
          const flippedQty = quantity - existing.quantity;
          return {
            positions: state.positions.map((p) =>
              p.symbol === symbol
                ? { ...p, type, quantity: flippedQty, entryPrice: price, currentPrice: price, mtm: 0, unrealizedPnl: 0 }
                : p
            ),
          };
        }),

      updatePosition: (symbol, updates) =>
        set((state) => ({
          positions: state.positions.map((p) =>
            p.symbol === symbol ? { ...p, ...updates } : p
          ),
        })),

      closePosition: (symbol, exitPrice) => {
        const currentPositions = get().positions;
        const position = currentPositions.find((p) => p.symbol === symbol);
        if (!position) return;

        const notional = position.entryPrice * position.quantity;
        const pnl = position.type === 'LONG'
          ? (exitPrice - position.entryPrice) * position.quantity
          : (position.entryPrice - exitPrice) * position.quantity;
        const pnlPct = notional > 0 ? (pnl / notional) * 100 : 0;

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

        const remainingPositions = currentPositions.filter((p) => p.symbol !== symbol);
        set({ positions: remainingPositions });

        useTradesStore.getState().addTrade(newTrade);

        const capitalStore = useCapitalStore.getState();
        const proceeds = position.type === 'LONG'
          ? position.quantity * exitPrice
          : notional + pnl;
        const updatedCash = Math.max(0, capitalStore.cash + proceeds);
        capitalStore.setCash(updatedCash);

        const positionsValue = remainingPositions.reduce((sum, p) => sum + p.quantity * p.currentPrice, 0);
        const equity = updatedCash + positionsValue;
        const equityStore = useEquityStore.getState();
        const peakEquity = Math.max(
          capitalStore.initialCapital,
          ...equityStore.equityCurve.map((pt) => pt.equity),
          equity,
        );
        const drawdown = Math.max(0, peakEquity - equity);
        const drawdownPct = peakEquity > 0 ? (drawdown / peakEquity) * 100 : 0;

        equityStore.addEquityPoint({
          timestamp: Date.now(),
          equity,
          cash: updatedCash,
          positionsValue,
          drawdown,
          drawdownPct,
        });
      },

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