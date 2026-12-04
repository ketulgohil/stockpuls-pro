/**
 * Orders Store - Paper Trading Orders Management
 */

import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type { Order, OrderStatus } from '@/api/endpoints';
import { useCapitalStore } from './useCapitalStore';
import { usePositionsStore } from './usePositionsStore';
import { useEquityStore } from './useEquityStore';

interface OrdersState {
  orders: Order[];
  addOrder: (order: Omit<Order, 'id' | 'timestamp' | 'filledQuantity' | 'averagePrice' | 'status'>) => string;
  updateOrder: (id: string, updates: Partial<Order>) => void;
  cancelOrder: (id: string) => void;
  getOrdersByStatus: (status: OrderStatus) => Order[];
  getOrdersBySymbol: (symbol: string) => Order[];
  clearOrders: () => void;
}

const generateId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;

export const useOrdersStore = create<OrdersState>()(
  persist(
    (set, get) => ({
      orders: [],

      addOrder: (order) => {
        const id = generateId();
        const isMarket = order.type === 'MARKET';
        const newOrder: Order = {
          ...order,
          id,
          timestamp: Date.now(),
          filledQuantity: isMarket ? order.quantity : 0,
          averagePrice: isMarket ? order.price : 0,
          status: isMarket ? 'FILLED' : 'PENDING',
        };
        set((state) => ({ orders: [newOrder, ...state.orders] }));

        if (isMarket) {
          const capitalStore = useCapitalStore.getState();
          const positionsStore = usePositionsStore.getState();
          const orderValue = order.quantity * order.price;
          const updatedCash = order.side === 'BUY'
            ? Math.max(0, capitalStore.cash - orderValue)
            : capitalStore.cash + orderValue;
          capitalStore.setCash(updatedCash);

          positionsStore.openOrUpdatePosition({
            symbol: order.symbol,
            name: order.name,
            type: order.side === 'BUY' ? 'LONG' : 'SHORT',
            quantity: order.quantity,
            price: order.price,
          });

          const positionsValue = usePositionsStore.getState().positions.reduce(
            (sum, p) => sum + p.quantity * p.currentPrice,
            0,
          );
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
        }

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

      getOrdersByStatus: (status) => get().orders.filter((o) => o.status === status),

      getOrdersBySymbol: (symbol) => get().orders.filter((o) => o.symbol === symbol),

      clearOrders: () => set({ orders: [] }),
    }),
    {
      name: 'stockpulse-paper-trading-orders',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({ orders: state.orders }),
    }
  )
);