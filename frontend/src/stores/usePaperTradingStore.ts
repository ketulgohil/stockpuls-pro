/**
 * Paper Trading Store - Combined Interface (Legacy Compatibility)
 *
 * This file provides a unified interface that mimics the old monolithic store
 * but delegates to the new split stores. This allows gradual migration.
 *
 * @deprecated Use individual stores from '@/stores/paper-trading' instead
 */

import { useOrdersStore } from './paper-trading/useOrdersStore';
import { usePositionsStore } from './paper-trading/usePositionsStore';
import { useTradesStore } from './paper-trading/useTradesStore';
import { useEquityStore } from './paper-trading/useEquityStore';
import { useJournalStore } from './paper-trading/useJournalStore';
import { useCapitalStore } from './paper-trading/useCapitalStore';
import type {
  Order,
  Position,
  Trade,
  EquityPoint,
  JournalEntry,
  CapitalConfig,
  AutoTradeConfig,
  OrderType,
  OrderSide,
  OrderStatus,
  PositionType,
} from '@/api/endpoints';

// Re-export types for backward compatibility
export type {
  Order,
  Position,
  Trade,
  EquityPoint,
  JournalEntry,
  CapitalConfig,
  AutoTradeConfig,
  OrderType,
  OrderSide,
  OrderStatus,
  PositionType,
};

/**
 * Combined hook that provides the same interface as the old usePaperTradingStore
 * but uses the new split stores internally.
 */
export function usePaperTradingStore() {
  // Orders
  const orders = useOrdersStore((state) => state.orders);
  const addOrder = useOrdersStore((state) => state.addOrder);
  const updateOrder = useOrdersStore((state) => state.updateOrder);
  const cancelOrder = useOrdersStore((state) => state.cancelOrder);

  // Positions
  const positions = usePositionsStore((state) => state.positions);
  const updatePosition = usePositionsStore((state) => state.updatePosition);
  const closePosition = usePositionsStore((state) => state.closePosition);

  // Trades
  const trades = useTradesStore((state) => state.trades);
  const addTrade = useTradesStore((state) => state.addTrade);

  // Equity Curve
  const equityCurve = useEquityStore((state) => state.equityCurve);
  const addEquityPoint = useEquityStore((state) => state.addEquityPoint);

  // Journal
  const journalEntries = useJournalStore((state) => state.journalEntries);
  const addJournalEntry = useJournalStore((state) => state.addJournalEntry);
  const updateJournalEntry = useJournalStore((state) => state.updateJournalEntry);
  const deleteJournalEntry = useJournalStore((state) => state.deleteJournalEntry);

  // Capital & Config
  const cash = useCapitalStore((state) => state.cash);
  const initialCapital = useCapitalStore((state) => state.initialCapital);
  const capitalConfig = useCapitalStore((state) => state.capitalConfig);
  const setCapitalConfig = useCapitalStore((state) => state.setCapitalConfig);
  const autoTradeConfig = useCapitalStore((state) => state.autoTradeConfig);
  const setAutoTradeConfig = useCapitalStore((state) => state.setAutoTradeConfig);
  const toggleAutoTrade = useCapitalStore((state) => state.toggleAutoTrade);
  const resetAccount = useCapitalStore((state) => state.resetAccount);
  const deposit = useCapitalStore((state) => state.deposit);
  const withdraw = useCapitalStore((state) => state.withdraw);

  // Analytics
  const getTotalPnl = useCapitalStore((state) => state.getTotalPnl);
  const getTotalPnlPct = useCapitalStore((state) => state.getTotalPnlPct);
  const getWinRate = useCapitalStore((state) => state.getWinRate);
  const getProfitFactor = useCapitalStore((state) => state.getProfitFactor);
  const getSharpeRatio = useCapitalStore((state) => state.getSharpeRatio);
  const getMaxDrawdown = useCapitalStore((state) => state.getMaxDrawdown);
  const getAvgWin = useCapitalStore((state) => state.getAvgWin);
  const getAvgLoss = useCapitalStore((state) => state.getAvgLoss);
  const getExpectancy = useCapitalStore((state) => state.getExpectancy);

  return {
    // Cash & Capital
    cash,
    initialCapital,
    capitalConfig,
    setCapitalConfig,

    // Orders
    orders,
    addOrder,
    updateOrder,
    cancelOrder,

    // Positions
    positions,
    updatePosition,
    closePosition,

    // Trades
    trades,
    addTrade,

    // Equity Curve
    equityCurve,
    addEquityPoint,

    // Journal
    journalEntries,
    addJournalEntry,
    updateJournalEntry,
    deleteJournalEntry,

    // Auto-Trade
    autoTradeConfig,
    setAutoTradeConfig,
    toggleAutoTrade,

    // Analytics
    getTotalPnl,
    getTotalPnlPct,
    getWinRate,
    getProfitFactor,
    getSharpeRatio,
    getMaxDrawdown,
    getAvgWin,
    getAvgLoss,
    getExpectancy,

    // Account Actions
    resetAccount,
    deposit,
    withdraw,
  };
}

// Default export for backward compatibility
export default usePaperTradingStore;