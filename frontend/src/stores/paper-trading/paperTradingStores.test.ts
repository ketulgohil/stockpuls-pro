import { beforeEach, describe, expect, it } from 'vitest';
import { useCapitalStore } from './useCapitalStore';
import { useEquityStore } from './useEquityStore';
import { useJournalStore } from './useJournalStore';
import { useOrdersStore } from './useOrdersStore';
import { usePositionsStore } from './usePositionsStore';
import { useTradesStore } from './useTradesStore';

const INITIAL_CAPITAL = 1_000_000;

function resetPaperTradingStores() {
  localStorage.clear();
  useCapitalStore.setState({
    cash: INITIAL_CAPITAL,
    initialCapital: INITIAL_CAPITAL,
  });
  usePositionsStore.setState({ positions: [] });
  useOrdersStore.setState({ orders: [] });
  useTradesStore.setState({ trades: [] });
  useJournalStore.setState({ journalEntries: [] });
  useEquityStore.setState({ equityCurve: [] });
}

describe('paper trading stores', () => {
  beforeEach(resetPaperTradingStores);

  it('fills a market order, deducts cash and opens a position', () => {
    const id = useOrdersStore.getState().addOrder({
      symbol: 'RELIANCE',
      name: 'Reliance Industries',
      type: 'MARKET',
      side: 'BUY',
      quantity: 10,
      price: 100,
    });

    const order = useOrdersStore.getState().orders.find((o) => o.id === id);
    expect(order?.status).toBe('FILLED');
    expect(order?.filledQuantity).toBe(10);
    expect(order?.averagePrice).toBe(100);

    expect(useCapitalStore.getState().cash).toBe(INITIAL_CAPITAL - 1000);
    expect(usePositionsStore.getState().positions).toHaveLength(1);
    expect(usePositionsStore.getState().positions[0]).toMatchObject({
      symbol: 'RELIANCE',
      type: 'LONG',
      quantity: 10,
      entryPrice: 100,
    });
    expect(useEquityStore.getState().equityCurve.at(-1)?.equity).toBe(INITIAL_CAPITAL);
  });

  it('keeps a limit order pending without touching cash or positions', () => {
    useOrdersStore.getState().addOrder({
      symbol: 'TCS',
      name: 'Tata Consultancy Services',
      type: 'LIMIT',
      side: 'BUY',
      quantity: 5,
      price: 3500,
    });

    expect(useOrdersStore.getState().orders[0].status).toBe('PENDING');
    expect(useCapitalStore.getState().cash).toBe(INITIAL_CAPITAL);
    expect(usePositionsStore.getState().positions).toHaveLength(0);
  });

  it('credits proceeds and records the trade when closing a position', () => {
    useCapitalStore.setState({ cash: 500_000, initialCapital: INITIAL_CAPITAL });
    usePositionsStore.setState({
      positions: [
        {
          id: 'pos-1',
          symbol: 'INFY',
          name: 'Infosys',
          type: 'LONG',
          quantity: 100,
          entryPrice: 100,
          currentPrice: 110,
          mtm: 1000,
          unrealizedPnl: 1000,
          realizedPnl: 0,
          dayChange: 1000,
          dayChangePct: 10,
          timestamp: Date.now() - 60_000,
        },
      ],
    });

    usePositionsStore.getState().closePosition('INFY', 120);

    expect(usePositionsStore.getState().positions).toHaveLength(0);
    expect(useCapitalStore.getState().cash).toBe(500_000 + 12_000);

    const trade = useTradesStore.getState().trades[0];
    expect(trade).toMatchObject({
      symbol: 'INFY',
      side: 'SELL',
      quantity: 100,
      entryPrice: 100,
      exitPrice: 120,
      pnl: 2000,
    });

    const equity = useEquityStore.getState().equityCurve.at(-1);
    expect(equity?.cash).toBe(512_000);
    expect(equity?.positionsValue).toBe(0);
    expect(equity?.equity).toBe(512_000);
    expect(equity?.drawdown).toBe(488_000);
    expect(equity?.drawdownPct).toBeCloseTo(48.8, 5);
  });

  it('resetAccount clears every paper-trading store and restores capital', () => {
    useCapitalStore.setState({ cash: 123_456 });
    usePositionsStore.setState({
      positions: [
        {
          id: 'pos-1',
          symbol: 'SBIN',
          name: 'State Bank of India',
          type: 'LONG',
          quantity: 1,
          entryPrice: 1,
          currentPrice: 1,
          mtm: 0,
          unrealizedPnl: 0,
          realizedPnl: 0,
          dayChange: 0,
          dayChangePct: 0,
          timestamp: Date.now(),
        },
      ],
    });
    useOrdersStore.setState({
      orders: [
        {
          id: 'order-1',
          symbol: 'SBIN',
          name: 'State Bank of India',
          type: 'LIMIT',
          side: 'BUY',
          quantity: 1,
          price: 1,
          status: 'PENDING',
          filledQuantity: 0,
          averagePrice: 0,
          timestamp: Date.now(),
        },
      ],
    });
    useTradesStore.setState({
      trades: [
        {
          id: 'trade-1',
          symbol: 'SBIN',
          name: 'State Bank of India',
          side: 'SELL',
          quantity: 1,
          entryPrice: 1,
          exitPrice: 1,
          pnl: 0,
          pnlPct: 0,
          entryTime: Date.now(),
          exitTime: Date.now(),
          duration: 0,
          tags: [],
          notes: '',
        },
      ],
    });
    useJournalStore.setState({
      journalEntries: [
        {
          id: 'journal-1',
          tradeId: '',
          symbol: 'SBIN',
          date: Date.now(),
          setup: 'Test',
          thesis: 'Test',
          emotions: 'Neutral',
          lessons: '',
          rating: 3,
          tags: [],
        },
      ],
    });

    useCapitalStore.getState().resetAccount();

    expect(useCapitalStore.getState().cash).toBe(INITIAL_CAPITAL);
    expect(useCapitalStore.getState().initialCapital).toBe(INITIAL_CAPITAL);
    expect(usePositionsStore.getState().positions).toHaveLength(0);
    expect(useOrdersStore.getState().orders).toHaveLength(0);
    expect(useTradesStore.getState().trades).toHaveLength(0);
    expect(useJournalStore.getState().journalEntries).toHaveLength(0);
    expect(useEquityStore.getState().equityCurve).toHaveLength(1);
    expect(useEquityStore.getState().equityCurve[0].equity).toBe(INITIAL_CAPITAL);
  });

  it('merges partial capital config updates', () => {
    useCapitalStore.getState().setCapitalConfig({ maxPositions: 7 });
    expect(useCapitalStore.getState().capitalConfig.maxPositions).toBe(7);
    expect(useCapitalStore.getState().capitalConfig.maxDrawdownPct).toBeGreaterThan(0);
  });
});
