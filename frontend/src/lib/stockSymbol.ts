/** Format an NSE symbol for display without changing the instrument identifier. */
export function formatStockSymbol(symbol: string): string {
  return symbol.replace(/\.NS$/i, '');
}
