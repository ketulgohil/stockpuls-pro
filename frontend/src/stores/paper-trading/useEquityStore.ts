/**
 * Equity Store - Paper Trading Equity Curve Management
 */

import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type { EquityPoint } from '@/api/endpoints';

interface EquityState {
  equityCurve: EquityPoint[];
  addEquityPoint: (point: EquityPoint) => void;
  getEquityCurve: (limit?: number) => EquityPoint[];
  getLatestEquity: () => EquityPoint | undefined;
  getMaxDrawdown: () => number;
  clearEquityCurve: () => void;
  resetEquityCurve: (initialCapital: number) => void;
}

export const useEquityStore = create<EquityState>()(
  persist(
    (set, get) => ({
      equityCurve: [],

      addEquityPoint: (point) =>
        set((state) => ({
          equityCurve: [...state.equityCurve.slice(-500), point],
        })),

      getEquityCurve: (limit) => {
        const curve = get().equityCurve;
        return limit ? curve.slice(-limit) : curve;
      },

      getLatestEquity: () => {
        const curve = get().equityCurve;
        return curve[curve.length - 1];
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

      clearEquityCurve: () => set({ equityCurve: [] }),

      resetEquityCurve: (initialCapital) =>
        set({
          equityCurve: [{
            timestamp: Date.now(),
            equity: initialCapital,
            cash: initialCapital,
            positionsValue: 0,
            drawdown: 0,
            drawdownPct: 0,
          }],
        }),
    }),
    {
      name: 'stockpulse-paper-trading-equity',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({ equityCurve: state.equityCurve.slice(-100) }),
    }
  )
);