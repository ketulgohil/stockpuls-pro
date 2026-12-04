import { describe, expect, it } from 'vitest';
import { formatStockSymbol } from './stockSymbol';

describe('formatStockSymbol', () => {
  it('removes a trailing NSE provider suffix', () => {
    expect(formatStockSymbol('TATACHEM.NS')).toBe('TATACHEM');
    expect(formatStockSymbol('TCS.ns')).toBe('TCS');
  });

  it('keeps other exchanges and unqualified symbols intact', () => {
    for (const symbol of ['TCS.BO', 'TCS', 'ABC.NSE', '^NSEI']) {
      expect(formatStockSymbol(symbol)).toBe(symbol);
    }
  });
});
