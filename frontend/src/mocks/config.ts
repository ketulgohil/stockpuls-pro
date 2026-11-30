/**
 * Mock Configuration Data
 * Default configurations for paper trading
 */

import type { CapitalConfig, AutoTradeConfig } from '@/api/endpoints';

export const DEFAULT_CAPITAL_CONFIG: CapitalConfig = {
  initialCapital: 1000000,
  maxPositions: 10,
  maxPositionSizePct: 10,
  maxDailyLossPct: 5,
  maxDrawdownPct: 15,
  riskPerTradePct: 2,
};

export const DEFAULT_AUTO_TRADE_CONFIG: AutoTradeConfig = {
  enabled: false,
  strategy: 'ORB_Momentum',
  symbols: ['RELIANCE', 'TCS', 'HDFCBANK', 'INFY', 'ICICIBANK'],
  capitalAllocation: 500000,
  maxOrdersPerDay: 20,
  riskParams: {
    stopLossPct: 1.5,
    takeProfitPct: 3.0,
    trailingStopPct: 1.0,
  },
  schedule: {
    startTime: '09:15',
    endTime: '15:15',
    timezone: 'Asia/Kolkata',
  },
  filters: {
    minVolume: 500000,
    maxSpreadPct: 0.1,
    requireOrbBreakout: true,
    requireVwapAbove: true,
  },
};

export const CONSERVATIVE_CAPITAL_CONFIG: CapitalConfig = {
  initialCapital: 1000000,
  maxPositions: 5,
  maxPositionSizePct: 5,
  maxDailyLossPct: 2,
  maxDrawdownPct: 8,
  riskPerTradePct: 1,
};

export const AGGRESSIVE_CAPITAL_CONFIG: CapitalConfig = {
  initialCapital: 1000000,
  maxPositions: 15,
  maxPositionSizePct: 15,
  maxDailyLossPct: 8,
  maxDrawdownPct: 20,
  riskPerTradePct: 3,
};

export const SCALPING_AUTO_TRADE_CONFIG: AutoTradeConfig = {
  enabled: false,
  strategy: 'Scalping_VWAP',
  symbols: ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK', 'SBIN', 'BHARTIARTL'],
  capitalAllocation: 300000,
  maxOrdersPerDay: 50,
  riskParams: {
    stopLossPct: 0.5,
    takeProfitPct: 1.0,
    trailingStopPct: 0.3,
  },
  schedule: {
    startTime: '09:30',
    endTime: '14:30',
    timezone: 'Asia/Kolkata',
  },
  filters: {
    minVolume: 1000000,
    maxSpreadPct: 0.05,
    requireOrbBreakout: false,
    requireVwapAbove: true,
  },
};

export const SWING_AUTO_TRADE_CONFIG: AutoTradeConfig = {
  enabled: false,
  strategy: 'Swing_Trend_Follow',
  symbols: ['RELIANCE', 'TCS', 'HDFCBANK', 'INFY', 'ICICIBANK', 'KOTAKBANK', 'BAJFINANCE'],
  capitalAllocation: 700000,
  maxOrdersPerDay: 5,
  riskParams: {
    stopLossPct: 3.0,
    takeProfitPct: 8.0,
    trailingStopPct: 2.0,
  },
  schedule: {
    startTime: '09:15',
    endTime: '15:30',
    timezone: 'Asia/Kolkata',
  },
  filters: {
    minVolume: 500000,
    maxSpreadPct: 0.2,
    requireOrbBreakout: false,
    requireVwapAbove: false,
  },
};