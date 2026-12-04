interface TrendStock {
  symbol: string;
  history: readonly { date: string; close: number }[];
}

export function comparisonTrend(stocks: readonly TrendStock[]) {
  const withHistory = stocks.filter(stock => stock.history.length > 1);
  if (!withHistory.length) return { rows: [], symbols: [] };
  const histories = withHistory.map(stock => new Map(stock.history.map(({ date, close }) => [date, close])));
  const dates = [...new Set(histories.flatMap(history => [...history.keys()]))].sort();
  const first = dates.findIndex(date => histories.every(history => history.has(date)));
  const symbols = withHistory.map(stock => stock.symbol);
  if (first < 0) return { rows: [], symbols };
  const baseline = histories.map(history => history.get(dates[first])!);
  return {
    symbols,
    rows: dates.slice(first).map(date => ({
      date,
      ...Object.fromEntries(histories.flatMap((history, index) => {
        const close = history.get(date);
        return close === undefined ? [] : [[symbols[index], 100 * close / baseline[index]]];
      })),
    })),
  };
}

