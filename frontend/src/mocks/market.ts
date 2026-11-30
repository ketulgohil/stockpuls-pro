/**
 * Mock Market Data
 * Used for development and testing
 */

import type { SymbolInfo, Quote, MarketIndex, MarketMover, SentinelAlert, NewsItem, Ipo, MutualFund, GoldPrice } from '@/api/endpoints';

// ============================================================================
// Symbols
// ============================================================================

export const MOCK_SYMBOLS: SymbolInfo[] = [
  { symbol: 'RELIANCE', name: 'Reliance Industries Ltd', exchange: 'NSE', sector: 'Oil & Gas', industry: 'Refineries', marketCap: 1800000, lotSize: 250, tickSize: 0.05 },
  { symbol: 'TCS', name: 'Tata Consultancy Services Ltd', exchange: 'NSE', sector: 'IT', industry: 'Software Services', marketCap: 1350000, lotSize: 150, tickSize: 0.05 },
  { symbol: 'HDFCBANK', name: 'HDFC Bank Ltd', exchange: 'NSE', sector: 'Banking', industry: 'Private Banks', marketCap: 950000, lotSize: 550, tickSize: 0.05 },
  { symbol: 'INFY', name: 'Infosys Ltd', exchange: 'NSE', sector: 'IT', industry: 'Software Services', marketCap: 650000, lotSize: 600, tickSize: 0.05 },
  { symbol: 'ICICIBANK', name: 'ICICI Bank Ltd', exchange: 'NSE', sector: 'Banking', industry: 'Private Banks', marketCap: 720000, lotSize: 1375, tickSize: 0.05 },
  { symbol: 'SBIN', name: 'State Bank of India', exchange: 'NSE', sector: 'Banking', industry: 'Public Banks', marketCap: 580000, lotSize: 3000, tickSize: 0.05 },
  { symbol: 'BHARTIARTL', name: 'Bharti Airtel Ltd', exchange: 'NSE', sector: 'Telecom', industry: 'Wireless', marketCap: 550000, lotSize: 1851, tickSize: 0.05 },
  { symbol: 'ITC', name: 'ITC Ltd', exchange: 'NSE', sector: 'FMCG', industry: 'Cigarettes', marketCap: 520000, lotSize: 3200, tickSize: 0.05 },
  { symbol: 'LT', name: 'Larsen & Toubro Ltd', exchange: 'NSE', sector: 'Construction', industry: 'Infrastructure', marketCap: 480000, lotSize: 375, tickSize: 0.05 },
  { symbol: 'AXISBANK', name: 'Axis Bank Ltd', exchange: 'NSE', sector: 'Banking', industry: 'Private Banks', marketCap: 320000, lotSize: 1200, tickSize: 0.05 },
  { symbol: 'KOTAKBANK', name: 'Kotak Mahindra Bank Ltd', exchange: 'NSE', sector: 'Banking', industry: 'Private Banks', marketCap: 380000, lotSize: 400, tickSize: 0.05 },
  { symbol: 'BAJFINANCE', name: 'Bajaj Finance Ltd', exchange: 'NSE', sector: 'Financial Services', industry: 'NBFC', marketCap: 420000, lotSize: 250, tickSize: 0.05 },
  { symbol: 'MARUTI', name: 'Maruti Suzuki India Ltd', exchange: 'NSE', sector: 'Auto', industry: 'Passenger Cars', marketCap: 350000, lotSize: 100, tickSize: 0.05 },
  { symbol: 'ASIANPAINT', name: 'Asian Paints Ltd', exchange: 'NSE', sector: 'FMCG', industry: 'Paints', marketCap: 280000, lotSize: 300, tickSize: 0.05 },
  { symbol: 'HINDUNILVR', name: 'Hindustan Unilever Ltd', exchange: 'NSE', sector: 'FMCG', industry: 'Personal Care', marketCap: 580000, lotSize: 300, tickSize: 0.05 },
];

// ============================================================================
// Market Indices
// ============================================================================

export const MOCK_MARKET_INDICES: MarketIndex[] = [
  { symbol: 'NIFTY50', name: 'NIFTY 50', price: 24180.80, change: 129.45, changePct: 0.54, isPositive: true, timestamp: Date.now() },
  { symbol: 'BANKNIFTY', name: 'BANK NIFTY', price: 52140.25, change: 403.15, changePct: 0.78, isPositive: true, timestamp: Date.now() },
  { symbol: 'SENSEX', name: 'SENSEX', price: 79720.15, change: 381.20, changePct: 0.48, isPositive: true, timestamp: Date.now() },
  { symbol: 'INDIAVIX', name: 'INDIA VIX', price: 13.45, change: -0.30, changePct: -2.18, isPositive: false, timestamp: Date.now() },
  { symbol: 'NIFTYIT', name: 'NIFTY IT', price: 42180.50, change: -120.30, changePct: -0.28, isPositive: false, timestamp: Date.now() },
  { symbol: 'NIFTYPHARMA', name: 'NIFTY PHARMA', price: 18950.75, change: 210.45, changePct: 1.12, isPositive: true, timestamp: Date.now() },
];

// ============================================================================
// Market Movers
// ============================================================================

export const MOCK_MARKET_MOVERS: MarketMover[] = [
  { symbol: 'TATAMOTORS', name: 'Tata Motors', ltp: 980.40, change: 42.10, changePct: 4.49, volume: 8500000, signal: 'BULLISH' },
  { symbol: 'ADANIENT', name: 'Adani Enterprises', ltp: 3120.00, change: 125.50, changePct: 4.19, volume: 3200000, signal: 'BULLISH' },
  { symbol: 'TATASTEEL', name: 'Tata Steel', ltp: 145.60, change: 5.20, changePct: 3.70, volume: 12000000, signal: 'BULLISH' },
  { symbol: 'JSWSTEEL', name: 'JSW Steel', ltp: 890.20, change: 28.40, changePct: 3.30, volume: 2100000, signal: 'BULLISH' },
  { symbol: 'HINDALCO', name: 'Hindalco Industries', ltp: 580.10, change: 15.80, changePct: 2.80, volume: 4500000, signal: 'BULLISH' },
  { symbol: 'COALINDIA', name: 'Coal India', ltp: 420.50, change: -12.30, changePct: -2.84, volume: 6800000, signal: 'BEARISH' },
  { symbol: 'ONGC', name: 'ONGC', ltp: 285.00, change: -8.50, changePct: -2.89, volume: 3400000, signal: 'BEARISH' },
  { symbol: 'BPCL', name: 'BPCL', ltp: 340.20, change: -9.10, changePct: -2.61, volume: 2800000, signal: 'BEARISH' },
  { symbol: 'POWERGRID', name: 'Power Grid Corp', ltp: 320.00, change: -7.20, changePct: -2.20, volume: 1500000, signal: 'BEARISH' },
  { symbol: 'NTPC', name: 'NTPC', ltp: 350.80, change: -6.50, changePct: -1.82, volume: 2200000, signal: 'BEARISH' },
];

// ============================================================================
// Sentinel Alerts
// ============================================================================

export const MOCK_SENTINEL_ALERTS: SentinelAlert[] = [
  {
    id: 'alert-1',
    type: 'ORB_BREAKOUT',
    symbol: 'TATAMOTORS',
    name: 'Tata Motors',
    message: 'Crossed 15m opening range high with 3.4x average volume',
    severity: 'success',
    timestamp: Date.now() - 300000,
    metadata: { orbHigh: 975.20, volume: 8500000, avgVolume: 2500000 },
  },
  {
    id: 'alert-2',
    type: 'CONFLUENCE_ALERT',
    symbol: 'SBIN',
    name: 'State Bank of India',
    message: 'VWAP retest + Supertrend bullish confirmation on 15m',
    severity: 'warning',
    timestamp: Date.now() - 480000,
    metadata: { vwap: 798.50, supertrend: 795.00, rsi: 58.2 },
  },
  {
    id: 'alert-3',
    type: 'VOL_SURGE',
    symbol: 'BHARTIARTL',
    name: 'Bharti Airtel',
    message: 'Sudden institutional sweep: 450k shares in 1 minute',
    severity: 'info',
    timestamp: Date.now() - 1200000,
    metadata: { volume: 450000, timeframe: '1m', avgVolume: 50000 },
  },
  {
    id: 'alert-4',
    type: 'VWAP_RETEST',
    symbol: 'ICICIBANK',
    name: 'ICICI Bank',
    message: 'Price retested VWAP from above with buying pressure',
    severity: 'success',
    timestamp: Date.now() - 1800000,
    metadata: { vwap: 1180.00, bounceCount: 3 },
  },
  {
    id: 'alert-5',
    type: 'SUPERTREND_FLIP',
    symbol: 'AXISBANK',
    name: 'Axis Bank',
    message: 'Supertrend flipped bullish on 1h timeframe',
    severity: 'warning',
    timestamp: Date.now() - 3600000,
    metadata: { timeframe: '1h', atr: 12.5, factor: 3 },
  },
];

// ============================================================================
// News
// ============================================================================

export const MOCK_NEWS: NewsItem[] = [
  {
    id: 'news-1',
    title: 'Reliance Industries Q3 Net Profit Jumps 12% to ₹19,641 Cr',
    summary: 'Reliance Industries reported a 12% year-on-year increase in consolidated net profit for Q3 FY25, driven by strong performance in oil-to-chemicals and retail segments.',
    source: 'Economic Times',
    url: 'https://economictimes.indiatimes.com/markets/stocks/news/reliance-q3-profit',
    publishedAt: Date.now() - 3600000,
    symbols: ['RELIANCE'],
    sentiment: 'positive',
    imageUrl: 'https://images.unsplash.com/photo-1581091226825-a6a2a5aee158?w=400',
  },
  {
    id: 'news-2',
    title: 'HDFC Bank Merger with HDFC Ltd Complete, Creating Banking Behemoth',
    summary: 'The merger of HDFC Ltd with HDFC Bank has been completed, creating the world\'s fourth-largest bank by market capitalization.',
    source: 'Moneycontrol',
    url: 'https://www.moneycontrol.com/news/business/hdfc-merger-complete',
    publishedAt: Date.now() - 7200000,
    symbols: ['HDFCBANK'],
    sentiment: 'positive',
    imageUrl: 'https://images.unsplash.com/photo-1563013544-824ae1b704d3?w=400',
  },
  {
    id: 'news-3',
    title: 'IT Sector Faces Headwinds as US Clients Delay Discretionary Spend',
    summary: 'Major IT companies including TCS, Infosys, and Wipro warn of delayed decision-making by US clients impacting near-term revenue visibility.',
    source: 'Business Standard',
    url: 'https://www.business-standard.com/it-sector-headwinds',
    publishedAt: Date.now() - 10800000,
    symbols: ['TCS', 'INFY', 'WIPRO'],
    sentiment: 'negative',
  },
  {
    id: 'news-4',
    title: 'RBI Keeps Repo Rate Unchanged at 6.5%, Maintains Withdrawal of Accommodation',
    summary: 'The Reserve Bank of India\'s Monetary Policy Committee voted to keep the policy repo rate unchanged at 6.5% for the sixth consecutive meeting.',
    source: 'RBI Official',
    url: 'https://rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx',
    publishedAt: Date.now() - 14400000,
    symbols: ['SBIN', 'ICICIBANK', 'KOTAKBANK', 'AXISBANK'],
    sentiment: 'neutral',
  },
  {
    id: 'news-5',
    title: 'Adani Group Stocks Rally on GQG Partners Investment',
    summary: 'GQG Partners increased stake in Adani Group companies, boosting investor sentiment and driving sharp recovery in group stocks.',
    source: 'Reuters',
    url: 'https://reuters.com/markets/asia/adani-gqg-investment',
    publishedAt: Date.now() - 18000000,
    symbols: ['ADANIENT', 'ADANIPORTS', 'ADANIGREEN', 'ADANITRANS'],
    sentiment: 'positive',
  },
];

// ============================================================================
// IPOs
// ============================================================================

export const MOCK_IPOS: Ipo[] = [
  {
    id: 'ipo-1',
    symbol: 'SWIGGY',
    name: 'Swiggy Ltd',
    issueSize: 11000,
    priceBand: '₹375 - ₹395',
    openDate: Date.now() + 86400000 * 5,
    closeDate: Date.now() + 86400000 * 8,
    status: 'upcoming',
    subscription: 0,
    gmp: 45,
  },
  {
    id: 'ipo-2',
    symbol: 'OYO',
    name: 'Oravel Stays Ltd (OYO)',
    issueSize: 8500,
    priceBand: '₹450 - ₹480',
    openDate: Date.now() + 86400000 * 12,
    closeDate: Date.now() + 86400000 * 15,
    status: 'upcoming',
    subscription: 0,
    gmp: 30,
  },
  {
    id: 'ipo-3',
    symbol: 'MOBIKWIK',
    name: 'MobiKwik Systems Ltd',
    issueSize: 5500,
    priceBand: '₹265 - ₹279',
    openDate: Date.now() - 86400000 * 2,
    closeDate: Date.now() + 86400000,
    status: 'open',
    subscription: 2.34,
    gmp: 25,
  },
  {
    id: 'ipo-4',
    symbol: 'FIRSTCRY',
    name: 'Brainbees Solutions Ltd (FirstCry)',
    issueSize: 4200,
    priceBand: '₹440 - ₹465',
    openDate: Date.now() - 86400000 * 10,
    closeDate: Date.now() - 86400000 * 7,
    status: 'closed',
    subscription: 12.8,
    gmp: 85,
  },
  {
    id: 'ipo-5',
    symbol: 'UNICOMMERCE',
    name: 'Unicommerce eSolutions Ltd',
    issueSize: 2800,
    priceBand: '₹102 - ₹108',
    openDate: Date.now() - 86400000 * 20,
    closeDate: Date.now() - 86400000 * 17,
    status: 'listed',
    subscription: 168.5,
    gmp: 40,
  },
];

// ============================================================================
// Mutual Funds
// ============================================================================

export const MOCK_MUTUAL_FUNDS: MutualFund[] = [
  {
    id: 'mf-1',
    name: 'HDFC Flexi Cap Fund',
    amc: 'HDFC Mutual Fund',
    category: 'Flexi Cap',
    nav: 1245.67,
    navDate: Date.now() - 86400000,
    aum: 45000,
    expenseRatio: 0.85,
    returns: { '1m': 2.1, '3m': 8.5, '6m': 15.2, '1y': 28.4, '3y': 18.5, '5y': 16.2 },
    rating: 5,
    minSip: 500,
    minLumpSum: 5000,
  },
  {
    id: 'mf-2',
    name: 'SBI Small Cap Fund',
    amc: 'SBI Mutual Fund',
    category: 'Small Cap',
    nav: 189.45,
    navDate: Date.now() - 86400000,
    aum: 28000,
    expenseRatio: 1.02,
    returns: { '1m': 4.2, '3m': 12.8, '6m': 22.5, '1y': 45.6, '3y': 28.5, '5y': 22.8 },
    rating: 5,
    minSip: 500,
    minLumpSum: 5000,
  },
  {
    id: 'mf-3',
    name: 'Nippon India Large Cap Fund',
    amc: 'Nippon India Mutual Fund',
    category: 'Large Cap',
    nav: 56.78,
    navDate: Date.now() - 86400000,
    aum: 32000,
    expenseRatio: 0.72,
    returns: { '1m': 1.8, '3m': 6.5, '6m': 12.8, '1y': 22.4, '3y': 15.2, '5y': 14.5 },
    rating: 4,
    minSip: 500,
    minLumpSum: 5000,
  },
  {
    id: 'mf-4',
    name: 'ICICI Prudential Bluechip Fund',
    amc: 'ICICI Prudential Mutual Fund',
    category: 'Large Cap',
    nav: 72.34,
    navDate: Date.now() - 86400000,
    aum: 48000,
    expenseRatio: 0.68,
    returns: { '1m': 1.5, '3m': 7.2, '6m': 14.5, '1y': 24.8, '3y': 16.8, '5y': 15.5 },
    rating: 5,
    minSip: 100,
    minLumpSum: 1000,
  },
  {
    id: 'mf-5',
    name: 'Kotak Emerging Equity Fund',
    amc: 'Kotak Mutual Fund',
    category: 'Mid Cap',
    nav: 89.12,
    navDate: Date.now() - 86400000,
    aum: 35000,
    expenseRatio: 0.89,
    returns: { '1m': 3.2, '3m': 10.5, '6m': 19.8, '1y': 38.4, '3y': 24.5, '5y': 20.2 },
    rating: 5,
    minSip: 500,
    minLumpSum: 5000,
  },
  {
    id: 'mf-6',
    name: 'Axis Midcap Fund',
    amc: 'Axis Mutual Fund',
    category: 'Mid Cap',
    nav: 78.56,
    navDate: Date.now() - 86400000,
    aum: 22000,
    expenseRatio: 0.94,
    returns: { '1m': 2.8, '3m': 9.2, '6m': 17.5, '1y': 34.2, '3y': 22.8, '5y': 19.5 },
    rating: 4,
    minSip: 500,
    minLumpSum: 5000,
  },
];

// ============================================================================
// Gold/Commodities
// ============================================================================

export const MOCK_GOLD_PRICES: GoldPrice[] = [
  { symbol: 'GOLD1G', name: 'Gold 1 Gram', price: 7245.00, change: 25.00, changePct: 0.35, unit: '1g', timestamp: Date.now() },
  { symbol: 'GOLD10G', name: 'Gold 10 Gram', price: 72450.00, change: 250.00, changePct: 0.35, unit: '10g', timestamp: Date.now() },
  { symbol: 'GOLD1KG', name: 'Gold 1 Kg', price: 7245000.00, change: 25000.00, changePct: 0.35, unit: '1kg', timestamp: Date.now() },
  { symbol: 'SILVER1KG', name: 'Silver 1 Kg', price: 89500.00, change: -450.00, changePct: -0.50, unit: '1kg', timestamp: Date.now() },
  { symbol: 'SILVER100G', name: 'Silver 100 Gram', price: 8950.00, change: -45.00, changePct: -0.50, unit: '100g', timestamp: Date.now() },
];

// ============================================================================
// Helper functions
// ============================================================================

export function generateMockQuotes(symbols: string[]): Record<string, Quote> {
  const quotes: Record<string, Quote> = {};
  const now = Date.now();

  symbols.forEach((symbol) => {
    const basePrice = 500 + Math.random() * 3500;
    const change = (Math.random() - 0.5) * 100;
    quotes[symbol] = {
      symbol,
      ltp: Number(basePrice.toFixed(2)),
      open: Number((basePrice - change).toFixed(2)),
      high: Number((basePrice + Math.abs(change) * 1.5).toFixed(2)),
      low: Number((basePrice - Math.abs(change) * 1.5).toFixed(2)),
      close: Number((basePrice - change).toFixed(2)),
      change: Number(change.toFixed(2)),
      changePct: Number((change / basePrice * 100).toFixed(2)),
      volume: Math.floor(100000 + Math.random() * 10000000),
      value: Math.floor(10000000 + Math.random() * 1000000000),
      vwap: Number((basePrice + (Math.random() - 0.5) * 10).toFixed(2)),
      oi: Math.floor(10000 + Math.random() * 1000000),
      timestamp: now,
    };
  });

  return quotes;
}

export function generateMockCandles(_symbol: string, count: number = 500, timeframe: string = '15m'): Array<{ time: number; open: number; high: number; low: number; close: number; volume: number }> {
  const candles = [];
  let close = 500 + Math.random() * 3500;
  const now = Date.now();
  const intervalMs = timeframe === '1m' ? 60000 : timeframe === '5m' ? 300000 : timeframe === '15m' ? 900000 : timeframe === '1h' ? 3600000 : 86400000;

  for (let i = count; i >= 0; i--) {
    const timestamp = now - i * intervalMs;
    const volatility = close * 0.015;
    const open = close + (Math.random() - 0.5) * volatility;
    const high = Math.max(open, close) + Math.random() * volatility;
    const low = Math.min(open, close) - Math.random() * volatility;
    close = open + (Math.random() - 0.5) * volatility * 2;
    const volume = Math.floor(10000 + Math.random() * 1000000);

    candles.push({
      time: timestamp,
      open: Number(open.toFixed(2)),
      high: Number(high.toFixed(2)),
      low: Number(low.toFixed(2)),
      close: Number(close.toFixed(2)),
      volume,
    });
  }

  return candles;
}