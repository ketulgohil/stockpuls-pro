/**
 * Paper Trading Stores - Barrel Export
 */

export { useOrdersStore } from './useOrdersStore';
export { usePositionsStore } from './usePositionsStore';
export { useTradesStore } from './useTradesStore';
export { useEquityStore } from './useEquityStore';
export { useJournalStore } from './useJournalStore';
export { useCapitalStore } from './useCapitalStore';

// Re-export types
export type { Order, OrderType, OrderSide, OrderStatus } from '@/api/endpoints';
export type { Position, PositionType } from '@/api/endpoints';
export type { Trade } from '@/api/endpoints';
export type { EquityPoint } from '@/api/endpoints';
export type { JournalEntry } from '@/api/endpoints';
export type { CapitalConfig, AutoTradeConfig } from '@/api/endpoints';