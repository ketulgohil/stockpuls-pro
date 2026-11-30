/**
 * Orders Store - Paper Trading Orders Management
 */

import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type { Order, OrderStatus } from '@/api/endpoints';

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