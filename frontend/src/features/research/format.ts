import { formatQuotePrice } from '@/api/liveQuotes';

const indianNumber = new Intl.NumberFormat('en-IN');

export function formatResearchVolume(volume: number | undefined) {
  if (volume === undefined || !Number.isFinite(volume)) return '—';
  if (volume >= 1e7) return `${(volume / 1e7).toFixed(1)} Cr`;
  if (volume >= 1e5) return `${(volume / 1e5).toFixed(1)} L`;
  return indianNumber.format(volume);
}

export function formatResearchMarketCap(cap: number | undefined) {
  if (cap === undefined || !Number.isFinite(cap) || cap <= 0) return '—';
  return `₹${indianNumber.format(Math.round(cap / 1e7))} Cr`;
}

export function formatResearchPriceChange(change: number | undefined) {
  if (change === undefined || !Number.isFinite(change)) return '—';
  return `${change > 0 ? '+' : change < 0 ? '−' : ''}${formatQuotePrice(Math.abs(change))}`;
}
