/**
 * API Endpoints - Typed API endpoint definitions
 * Following REST conventions with proper TypeScript types
 */

import { z } from 'zod';
import { api, createQueryOptions, createQueryOptionsWithSelect, createMutationOptions } from './client';

// ============================================================================
// Schema Definitions (Zod for runtime validation + TypeScript inference)
// ============================================================================

export const SymbolSchema = z.object({
  symbol: z.string(),
  name: z.string(),
  exchange: z.string(),
  sector: z.string().optional(),
  industry: z.string().optional(),
  marketCap: z.number().optional(),
  lotSize: z.number().optional(),
  tickSize: z.number().optional(),
});

export type SymbolInfo = z.infer<typeof SymbolSchema>;

export const QuoteSchema = z.object({
  symbol: z.string(),
  ltp: z.number(),
  open: z.number(),
  high: z.number(),
  low: z.number(),
  close: z.number(),
  change: z.number(),
  changePct: z.number(),
  volume: z.number(),
  value: z.number().optional(),
  vwap: z.number().optional(),
  oi: z.number().optional(),
  timestamp: z.number(),
});

export type Quote = z.infer<typeof QuoteSchema>;

export const CandleSchema = z.object({
  time: z.number(),
  open: z.number(),
  high: z.number(),
  low: z.number(),
  close: z.number(),
  volume: z.number(),
});

export type Candle = z.infer<typeof CandleSchema>;

export const MarketIndexSchema = z.object({
  symbol: z.string(),
  name: z.string(),
  exchange: z.string().optional(),
  price: z.number(),
  change: z.number(),
  changePct: z.number(),
  changePercent: z.number().optional(),
  isPositive: z.boolean().optional(),
  dayHigh: z.number().optional(),
  dayLow: z.number().optional(),
  previousClose: z.number().optional(),
  timestamp: z.number().optional(),
});

export type MarketIndex = z.infer<typeof MarketIndexSchema>;

export const MarketMoverSchema = z.object({
  symbol: z.string(),
  name: z.string(),
  ltp: z.number(),
  change: z.number(),
  changePct: z.number(),
  volume: z.number(),
  signal: z.enum(['BULLISH', 'BEARISH', 'NEUTRAL']),
});

export type MarketMover = z.infer<typeof MarketMoverSchema>;

export const SentinelAlertSchema = z.object({
  id: z.string(),
  type: z.enum(['ORB_BREAKOUT', 'CONFLUENCE_ALERT', 'VOL_SURGE', 'VWAP_RETEST', 'SUPERTREND_FLIP']),
  symbol: z.string(),
  name: z.string(),
  message: z.string(),
  severity: z.enum(['info', 'warning', 'success', 'critical']),
  timestamp: z.number(),
  metadata: z.record(z.unknown()).optional(),
});

export type SentinelAlert = z.infer<typeof SentinelAlertSchema>;

export const ScreenerFilterSchema = z.object({
  exchange: z.string().optional(),
  sector: z.string().optional(),
  marketCapMin: z.number().optional(),
  marketCapMax: z.number().optional(),
  priceMin: z.number().optional(),
  priceMax: z.number().optional(),
  volumeMin: z.number().optional(),
  rsiMin: z.number().optional(),
  rsiMax: z.number().optional(),
  smaAbove: z.array(z.number()).optional(), // e.g., [20, 50] for price above SMA20 and SMA50
  smaBelow: z.array(z.number()).optional(),
  pattern: z.string().optional(),
  limit: z.number().default(50),
  offset: z.number().default(0),
});

export type ScreenerFilter = z.infer<typeof ScreenerFilterSchema>;

export const ScreenerResultSchema = z.object({
  symbol: z.string(),
  name: z.string(),
  ltp: z.number(),
  changePct: z.number(),
  volume: z.number(),
  marketCap: z.number(),
  rsi: z.number().optional(),
  sma20: z.number().optional(),
  sma50: z.number().optional(),
  pattern: z.string().optional(),
  score: z.number(),
});

export type ScreenerResult = z.infer<typeof ScreenerResultSchema>;

export const PortfolioHoldingSchema = z.object({
  symbol: z.string(),
  name: z.string(),
  quantity: z.number(),
  avgPrice: z.number(),
  ltp: z.number(),
  currentValue: z.number(),
  pnl: z.number(),
  pnlPct: z.number(),
  dayChange: z.number(),
  dayChangePct: z.number(),
  allocation: z.number(), // percentage of portfolio
});

export type PortfolioHolding = z.infer<typeof PortfolioHoldingSchema>;

export const PortfolioSummarySchema = z.object({
  totalValue: z.number(),
  totalInvested: z.number(),
  totalPnl: z.number(),
  totalPnlPct: z.number(),
  dayChange: z.number(),
  dayChangePct: z.number(),
  holdingsCount: z.number(),
  topGainer: PortfolioHoldingSchema.optional(),
  topLoser: PortfolioHoldingSchema.optional(),
});

export type PortfolioSummary = z.infer<typeof PortfolioSummarySchema>;

export const WatchlistItemSchema = z.object({
  id: z.string(),
  symbol: z.string(),
  name: z.string(),
  addedAt: z.number(),
  alertPrice: z.number().optional(),
  alertType: z.enum(['above', 'below']).optional(),
});

export type WatchlistItem = z.infer<typeof WatchlistItemSchema>;

export type OrderType = 'MARKET' | 'LIMIT' | 'SL' | 'SL-M';
export type OrderSide = 'BUY' | 'SELL';
export type OrderStatus = 'PENDING' | 'OPEN' | 'FILLED' | 'PARTIAL' | 'CANCELLED' | 'REJECTED';

export const OrderSchema = z.object({
  id: z.string(),
  symbol: z.string(),
  name: z.string(),
  type: z.enum(['MARKET', 'LIMIT', 'SL', 'SL-M']),
  side: z.enum(['BUY', 'SELL']),
  quantity: z.number(),
  price: z.number(),
  triggerPrice: z.number().optional(),
  status: z.enum(['PENDING', 'OPEN', 'FILLED', 'PARTIAL', 'CANCELLED', 'REJECTED']),
  filledQuantity: z.number(),
  averagePrice: z.number(),
  timestamp: z.number(),
  tag: z.string().optional(),
});

export type Order = z.infer<typeof OrderSchema>;

export const PositionSchema = z.object({
  id: z.string(),
  symbol: z.string(),
  name: z.string(),
  type: z.enum(['LONG', 'SHORT']),
  quantity: z.number(),
  entryPrice: z.number(),
  currentPrice: z.number(),
  mtm: z.number(),
  unrealizedPnl: z.number(),
  realizedPnl: z.number(),
  dayChange: z.number(),
  dayChangePct: z.number(),
  timestamp: z.number(),
});

export type PositionType = 'LONG' | 'SHORT';

export type Position = z.infer<typeof PositionSchema>;

export const TradeSchema = z.object({
  id: z.string(),
  symbol: z.string(),
  name: z.string(),
  side: z.enum(['BUY', 'SELL']),
  quantity: z.number(),
  entryPrice: z.number(),
  exitPrice: z.number(),
  pnl: z.number(),
  pnlPct: z.number(),
  entryTime: z.number(),
  exitTime: z.number(),
  duration: z.number(),
  tags: z.array(z.string()),
  notes: z.string(),
});

export type Trade = z.infer<typeof TradeSchema>;

export const EquityPointSchema = z.object({
  timestamp: z.number(),
  equity: z.number(),
  cash: z.number(),
  positionsValue: z.number(),
  drawdown: z.number(),
  drawdownPct: z.number(),
});

export type EquityPoint = z.infer<typeof EquityPointSchema>;

export const AnalyticsSchema = z.object({
  totalPnl: z.number(),
  totalPnlPct: z.number(),
  winRate: z.number(),
  profitFactor: z.number(),
  sharpeRatio: z.number(),
  maxDrawdown: z.number(),
  avgWin: z.number(),
  avgLoss: z.number(),
  expectancy: z.number(),
  totalTrades: z.number(),
  winningTrades: z.number(),
  losingTrades: z.number(),
});

export type Analytics = z.infer<typeof AnalyticsSchema>;

export const NewsItemSchema = z.object({
  id: z.string(),
  title: z.string(),
  summary: z.string(),
  source: z.string(),
  url: z.string().url(),
  publishedAt: z.number(),
  symbols: z.array(z.string()),
  sentiment: z.enum(['positive', 'negative', 'neutral']),
  imageUrl: z.string().url().optional(),
});

export type NewsItem = z.infer<typeof NewsItemSchema>;

export const IpoSchema = z.object({
  id: z.string(),
  symbol: z.string(),
  name: z.string(),
  issueSize: z.number(),
  priceBand: z.string(),
  openDate: z.number(),
  closeDate: z.number(),
  listingDate: z.number().optional(),
  status: z.enum(['upcoming', 'open', 'closed', 'listed']),
  subscription: z.number().optional(),
  gmp: z.number().optional(), // Grey market premium
});

export type Ipo = z.infer<typeof IpoSchema>;

export const MutualFundSchema = z.object({
  id: z.string(),
  name: z.string(),
  amc: z.string(),
  category: z.string(),
  nav: z.number(),
  navDate: z.number(),
  aum: z.number(),
  expenseRatio: z.number(),
  returns: z.object({
    '1m': z.number().optional(),
    '3m': z.number().optional(),
    '6m': z.number().optional(),
    '1y': z.number().optional(),
    '3y': z.number().optional(),
    '5y': z.number().optional(),
  }),
  rating: z.number().optional(),
  minSip: z.number().optional(),
  minLumpSum: z.number().optional(),
});

export type MutualFund = z.infer<typeof MutualFundSchema>;

export const GoldPriceSchema = z.object({
  symbol: z.string(),
  name: z.string(),
  price: z.number(),
  change: z.number(),
  changePct: z.number(),
  unit: z.string(), // '1g', '10g', '1kg'
  timestamp: z.number(),
});

export type GoldPrice = z.infer<typeof GoldPriceSchema>;

export const CalculatorInputSchema = z.object({
  type: z.enum(['position_size', 'risk_reward', 'pivot_points', 'fibonacci', 'option_greeks']),
  inputs: z.record(z.unknown()),
});

export type CalculatorInput = z.infer<typeof CalculatorInputSchema>;

export const CalculatorResultSchema = z.object({
  type: z.string(),
  results: z.record(z.unknown()),
  timestamp: z.number(),
});

export type CalculatorResult = z.infer<typeof CalculatorResultSchema>;

// ============================================================================
// Query Keys Factory (for React Query cache management)
// ============================================================================

export const queryKeys = {
  // Market data
  symbols: () => ['symbols'] as const,
  symbol: (symbol: string) => ['symbols', symbol] as const,
  quotes: (symbols: string[]) => ['quotes', symbols.sort().join(',')] as const,
  quote: (symbol: string) => ['quotes', symbol] as const,
  candles: (symbol: string, timeframe: string) => ['candles', symbol, timeframe] as const,
  marketIndices: () => ['market-indices'] as const,
  marketMovers: (index: string) => ['market-movers', index] as const,
  sentinelAlerts: () => ['sentinel-alerts'] as const,

  // Screener
  screener: (filters: ScreenerFilter) => ['screener', filters] as const,

  // Portfolio
  portfolio: () => ['portfolio'] as const,
  portfolioSummary: () => ['portfolio', 'summary'] as const,
  holdings: () => ['portfolio', 'holdings'] as const,
  holding: (symbol: string) => ['portfolio', 'holdings', symbol] as const,

  // Watchlist
  watchlist: (id?: string) => id ? ['watchlist', id] : ['watchlist'] as const,
  watchlistItems: (id: string) => ['watchlist', id, 'items'] as const,

  // Paper Trading
  orders: () => ['paper-trading', 'orders'] as const,
  order: (id: string) => ['paper-trading', 'orders', id] as const,
  positions: () => ['paper-trading', 'positions'] as const,
  position: (symbol: string) => ['paper-trading', 'positions', symbol] as const,
  trades: () => ['paper-trading', 'trades'] as const,
  equityCurve: () => ['paper-trading', 'equity-curve'] as const,
  analytics: () => ['paper-trading', 'analytics'] as const,
  journal: () => ['paper-trading', 'journal'] as const,
  capitalConfig: () => ['paper-trading', 'capital-config'] as const,
  autoTradeConfig: () => ['paper-trading', 'auto-trade-config'] as const,

  // News
  news: (params?: { symbols?: string[]; limit?: number }) => ['news', params] as const,
  newsItem: (id: string) => ['news', id] as const,

  // IPO
  ipos: (status?: string) => ['ipos', status] as const,
  ipo: (id: string) => ['ipos', id] as const,

  // Mutual Funds
  mutualFunds: (params?: { category?: string; amc?: string }) => ['mutual-funds', params] as const,
  mutualFund: (id: string) => ['mutual-funds', id] as const,

  // Gold/Commodities
  goldPrices: () => ['gold-prices'] as const,

  // Analysis
  analysis: (symbol: string) => ['analysis', symbol] as const,
  compare: (symbols: string[]) => ['compare', symbols.sort().join(',')] as const,
  sectors: () => ['sectors'] as const,
  heatmap: (index: string) => ['heatmap', index] as const,

  // Calculators
  calculator: (input: CalculatorInput) => ['calculator', input] as const,
} as const;

// ============================================================================
// Query Options (React Query configuration per endpoint)
// ============================================================================

export const queries = {
  // Market Data
  symbols: () => createQueryOptions<SymbolInfo[]>(queryKeys.symbols(), '/symbols', { retries: 2 }),
  symbol: (symbol: string) => createQueryOptions<SymbolInfo>(queryKeys.symbol(symbol), `/symbols/${symbol}`),
  quotes: (symbols: string[]) => createQueryOptions<Record<string, Quote>>(queryKeys.quotes(symbols), '/quotes', { params: { symbols: symbols.join(',') } }),
  quote: (symbol: string) => createQueryOptions<Quote>(queryKeys.quote(symbol), `/quotes/${symbol}`),
  candles: (symbol: string, timeframe: string) => createQueryOptions<Candle[]>(queryKeys.candles(symbol, timeframe), `/candles/${symbol}`, { params: { timeframe } }),
  marketIndices: () => createQueryOptionsWithSelect<{ indices: MarketIndex[] }, MarketIndex[]>(queryKeys.marketIndices(), '/market', {
    retries: 0,
    select: (data: { indices: MarketIndex[] }) => data.indices ?? [],
  }),
  marketMovers: (index: string = 'NIFTY50') => createQueryOptions<MarketMover[]>(queryKeys.marketMovers(index), '/market/top-movers', { params: { index } }),
  sentinelAlerts: () => createQueryOptions<SentinelAlert[]>(queryKeys.sentinelAlerts(), '/sentinel/alerts', { retries: 1 }),

  // Screener
  screener: (filters: ScreenerFilter) => createQueryOptions<{ results: ScreenerResult[]; total: number }>(
    queryKeys.screener(filters),
    '/screen',
    { params: filters, retries: 1 }
  ),

  // Portfolio
  portfolioSummary: () => createQueryOptions<PortfolioSummary>(queryKeys.portfolioSummary(), '/portfolio/summary'),
  holdings: () => createQueryOptions<PortfolioHolding[]>(queryKeys.holdings(), '/portfolio/holdings'),

  // Watchlist
  watchlists: () => createQueryOptions<WatchlistItem[]>(queryKeys.watchlist(), '/watchlists'),
  watchlistItems: (id: string) => createQueryOptions<WatchlistItem[]>(queryKeys.watchlistItems(id), `/watchlists/${id}/items`),

  // Paper Trading (these will be backed by Zustand store primarily, but API for sync)
  orders: () => createQueryOptions<Order[]>(queryKeys.orders(), '/paper/orders'),
  positions: () => createQueryOptions<Position[]>(queryKeys.positions(), '/paper/positions'),
  trades: () => createQueryOptions<Trade[]>(queryKeys.trades(), '/paper/trades'),
  equityCurve: () => createQueryOptions<EquityPoint[]>(queryKeys.equityCurve(), '/paper/equity-curve'),
  analytics: () => createQueryOptions<Analytics>(queryKeys.analytics(), '/paper/analytics'),
  journal: () => createQueryOptions<JournalEntry[]>(queryKeys.journal(), '/paper/journal'),

  // News
  news: (params?: { symbols?: string[]; limit?: number }) => createQueryOptions<NewsItem[]>(queryKeys.news(params), '/news', { params }),

  // IPO
  ipos: (status?: string) => createQueryOptions<Ipo[]>(queryKeys.ipos(status), '/ipos', { params: { status } }),

  // Mutual Funds
  mutualFunds: (params?: { category?: string; amc?: string }) => createQueryOptions<MutualFund[]>(queryKeys.mutualFunds(params), '/mutual-funds', { params }),

  // Gold
  goldPrices: () => createQueryOptions<GoldPrice[]>(queryKeys.goldPrices(), '/gold'),

  // Analysis
  analysis: (symbol: string) => createQueryOptions<AnalysisResult>(queryKeys.analysis(symbol), `/analysis/${symbol}`),
  compare: (symbols: string[]) => createQueryOptions<CompareResult>(queryKeys.compare(symbols), '/compare', { params: { symbols: symbols.join(',') } }),
  sectors: () => createQueryOptions<SectorPerformance[]>(queryKeys.sectors(), '/sector'),
  heatmap: (index: string) => createQueryOptions<HeatmapData>(queryKeys.heatmap(index), `/advanced/heatmap`),

  // Calculators
  calculator: (input: CalculatorInput) => ({
    queryKey: queryKeys.calculator(input),
    queryFn: () => api.post<CalculatorResult>('/calculators', input),
  }),
} as const;

// ============================================================================
// Mutation Options
// ============================================================================

export const mutations = {
  // Watchlist
  createWatchlist: () => createMutationOptions<WatchlistItem, { name: string }>('/watchlists', 'POST'),
  addWatchlistItem: (id: string) => createMutationOptions<WatchlistItem, { symbol: string }>(`/watchlists/${id}/items`, 'POST'),
  removeWatchlistItem: (id: string, itemId: string) => createMutationOptions<void, void>(`/watchlists/${id}/items/${itemId}`, 'DELETE'),

  // Paper Trading
  placeOrder: () => createMutationOptions<Order, Omit<Order, 'id' | 'timestamp' | 'filledQuantity' | 'averagePrice' | 'status'>>('/paper/orders', 'POST'),
  cancelOrder: (id: string) => createMutationOptions<void, void>(`/paper/orders/${id}`, 'DELETE'),
  closePosition: (symbol: string) => createMutationOptions<Trade, { exitPrice: number }>(`/paper/positions/${symbol}/close`, 'POST'),
  addJournalEntry: () => createMutationOptions<JournalEntry, Omit<JournalEntry, 'id'>>('/paper/journal', 'POST'),
  updateJournalEntry: (id: string) => createMutationOptions<JournalEntry, Partial<JournalEntry>>(`/paper/journal/${id}`, 'PATCH'),
  deleteJournalEntry: (id: string) => createMutationOptions<void, void>(`/paper/journal/${id}`, 'DELETE'),
  updateCapitalConfig: () => createMutationOptions<CapitalConfig, Partial<CapitalConfig>>('/paper/capital-config', 'PATCH'),
  updateAutoTradeConfig: () => createMutationOptions<AutoTradeConfig, Partial<AutoTradeConfig>>('/paper/auto-trade-config', 'PATCH'),

  // Portfolio
  syncPortfolio: () => createMutationOptions<PortfolioSummary, void>('/portfolio/sync', 'POST'),
} as const;

// ============================================================================
// Additional Types for Complex Responses
// ============================================================================

export interface AnalysisResult {
  symbol: string;
  overview: {
    recommendation: 'STRONG_BUY' | 'BUY' | 'HOLD' | 'SELL' | 'STRONG_SELL';
    score: number; // 0-100
    summary: string;
  };
  technical: {
    trend: 'BULLISH' | 'BEARISH' | 'NEUTRAL';
    support: number[];
    resistance: number[];
    indicators: Record<string, { value: number; signal: 'BUY' | 'SELL' | 'NEUTRAL' }>;
  };
  fundamental: {
    peRatio: number;
    pbRatio: number;
    debtToEquity: number;
    roe: number;
    revenueGrowth: number;
    profitGrowth: number;
  };
  valuation: {
    fairValue: number;
    upside: number;
    method: 'DCF' | 'RELATIVE' | 'ASSET_BASED';
  };
  risks: string[];
  catalysts: string[];
}

export interface CompareResult {
  symbols: string[];
  metrics: Record<string, Record<string, number>>;
  correlation: number[][];
  period: string;
}

export interface SectorPerformance {
  sector?: string;
  name?: string;
  changePct?: number;
  change?: number;
  marketCap?: number;
  peRatio?: number;
  stocks?: number;
  stockCount?: number;
  symbols?: string[];
  advancing?: number;
  declining?: number;
  unchanged?: number;
  topGainer?: { symbol: string; changePct: number } | null;
  topLoser?: { symbol: string; changePct: number } | null;
}

export interface HeatmapData {
  index: string;
  cells: Array<{
    symbol: string;
    name: string;
    weight: number;
    changePct: number;
    ltp: number;
    sector: string;
  }>;
}

export interface JournalEntry {
  id: string;
  tradeId: string;
  symbol: string;
  date: number;
  setup: string;
  thesis: string;
  emotions?: string;
  lessons?: string;
  rating: number;
  tags: string[];
}

export interface CapitalConfig {
  initialCapital: number;
  maxPositions: number;
  maxPositionSizePct: number;
  maxDailyLossPct: number;
  maxDrawdownPct: number;
  riskPerTradePct: number;
}

export interface AutoTradeConfig {
  enabled: boolean;
  strategy: string;
  symbols: string[];
  capitalAllocation: number;
  maxOrdersPerDay: number;
  riskParams: {
    stopLossPct: number;
    takeProfitPct: number;
    trailingStopPct: number;
  };
  schedule: {
    startTime: string;
    endTime: string;
    timezone: string;
  };
  filters: {
    minVolume: number;
    maxSpreadPct: number;
    requireOrbBreakout: boolean;
    requireVwapAbove: boolean;
  };
}