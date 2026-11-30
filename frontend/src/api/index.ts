/**
 * API Module - Barrel exports for the API layer
 */

// Core client
export * from './client';

// Endpoints
export * from './endpoints';

// WebSocket
export * from './websocket';

// Re-export commonly used types
export type {
  SymbolInfo as Symbol,
  Quote,
  Candle,
  MarketIndex,
  MarketMover,
  SentinelAlert,
  ScreenerFilter,
  ScreenerResult,
  PortfolioHolding,
  PortfolioSummary,
  WatchlistItem,
  Order,
  Position,
  Trade,
  EquityPoint,
  Analytics,
  NewsItem,
  Ipo,
  MutualFund,
  GoldPrice,
  CalculatorInput,
  CalculatorResult,
  AnalysisResult,
  CompareResult,
  SectorPerformance,
  HeatmapData,
  JournalEntry,
  CapitalConfig,
  AutoTradeConfig,
} from './endpoints';

export { queryKeys, queries, mutations } from './endpoints';