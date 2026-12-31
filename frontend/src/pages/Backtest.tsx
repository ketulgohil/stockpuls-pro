import { useState, type FormEvent } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { BarChart2, Play } from 'lucide-react';
import { api, ApiError } from '@/api/client';
import { formatQuotePrice } from '@/api/liveQuotes';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { TradeModeBadge } from '@/features/trading/tradeLabels';
import '@/features/trading/trading.css';

const STRATEGIES = {
  rsi: 'RSI mean reversion',
  macd: 'MACD crossover',
  sma: 'SMA crossover',
  orb: 'Opening-range breakout',
  confluence: 'Intraday confluence',
  breakout_20d: '20-session breakout',
  reclaim_ma20: 'MA20 reclaim',
  bull_flag: 'Bull flag',
  oversold_bounce: 'Oversold bounce',
} as const;
type Strategy = keyof typeof STRATEGIES;

const DAILY = new Set<Strategy>(['rsi', 'macd', 'sma']);
const IST_DATE = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata', dateStyle: 'short' });

interface EquityPoint {
  date: string;
  equity: number;
}

interface DailyTrade {
  date: string;
  type: 'BUY' | 'SELL';
  shares: number;
  price: number;
  pnl?: number;
}

interface ReplayTrade {
  session: string;
  qty: number;
  entry: number;
  exit_price: number;
  outcome: string;
  net_pnl: number;
}

interface ReplaySummary {
  fills: number;
  skips: number;
  gross_pnl: number;
  estimated_costs: number;
  net_pnl: number;
  win_rate: number;
  max_drawdown: number;
}

interface DailyResult {
  error?: string;
  symbol: string;
  strategy: string;
  coverage: { from_date: string; to_date: string; candles: number; evaluated_from: string; open_shares: number };
  initial_capital: number;
  final_equity: number;
  total_return: number;
  total_trades: number;
  win_rate: number;
  equity_curve: EquityPoint[];
  trades: DailyTrade[];
}

interface ReplayResult {
  sessions: string[];
  starting_capital: number;
  slippage_rate: number;
  strategies: Record<string, ReplaySummary & {
    label: string;
    ending_capital: number;
    equity_curve: EquityPoint[];
    trades: ReplayTrade[];
  }>;
  walk_forward: {
    out_of_sample: { sessions: string[]; comparison: ReplaySummary[] };
  } | null;
}

interface RunInput {
  strategy: Strategy;
  symbol: string;
  capital: number;
  period: string;
  from: string;
  to: string;
  rsiBuy: number;
  rsiSell: number;
  fast: number;
  slow: number;
}

async function runSimulation(input: RunInput) {
  if (DAILY.has(input.strategy)) {
    const data = await api.post<DailyResult>('/backtest', {
      symbol: input.symbol, strategy: input.strategy, period: input.period, initial_capital: input.capital,
      rsi_buy: input.rsiBuy, rsi_sell: input.rsiSell, fast_period: input.fast, slow_period: input.slow,
    }, { timeout: 45_000 });
    if (data.error) throw new Error(data.error);
    return { kind: 'daily' as const, data };
  }

  const data = await api.post<ReplayResult>('/timemachine/replay', {
    symbols: [input.symbol], strategies: [input.strategy], starting_capital: input.capital,
    from_date: input.from || undefined, to_date: input.to || undefined,
  }, { timeout: 60_000 });
  const report = data.strategies[input.strategy];
  if (!report || !data.sessions.length) throw new Error('No completed sessions found for this replay.');
  return { kind: 'intraday' as const, data, report, symbol: input.symbol };
}

function currency(value: number | undefined) {
  return value === undefined ? '—' : formatQuotePrice(value);
}

function percent(value: number) {
  return `${value.toFixed(2)}%`;
}

function message(error: Error) {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Connect your StockPulse API key in Paper Trading → Auto Trade to run an intraday replay.';
    const detail = (error.details as { detail?: unknown } | undefined)?.detail;
    return typeof detail === 'string' ? detail : 'The backtest request failed. Check the symbol and data availability.';
  }
  return error.message;
}

const FIELD = 'rounded border border-border bg-background px-3 py-2 text-sm';

export function Backtest() {
  const [symbol, setSymbol] = useState('RELIANCE');
  const [strategy, setStrategy] = useState<Strategy>('rsi');
  const [validation, setValidation] = useState('');
  const run = useMutation({ mutationFn: runSimulation });
  const eligible = useQuery({
    queryKey: ['paper-eligible-stocks'],
    queryFn: () => api.get<{
      stocks: Array<{ symbol: string; video_watch: boolean }>;
    }>('/api/paper/eligible-stocks'),
    staleTime: 30_000,
  });
  const quickPicks = (eligible.data?.stocks ?? []).slice(0, 8);
  const daily = DAILY.has(strategy);
  const result = run.data;
  const equity = result?.kind === 'daily' ? result.data.equity_curve : result?.report.equity_curve;
  const equityLabel = result?.kind === 'daily' ? 'Equity marked at daily closes' : 'Equity at session close';

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const ticker = String(fields.get('symbol') ?? '').trim().toUpperCase();
    const from = String(fields.get('from') ?? '');
    const to = String(fields.get('to') ?? '');
    const rsiBuy = Number(fields.get('rsi-buy') ?? 30);
    const rsiSell = Number(fields.get('rsi-sell') ?? 70);
    const fast = Number(fields.get('fast') ?? 20);
    const slow = Number(fields.get('slow') ?? 50);
    let problem = '';
    if (!ticker) problem = 'Enter an NSE symbol.';
    else if (strategy === 'rsi' && rsiBuy >= rsiSell) problem = 'The buy threshold must be below the sell threshold.';
    else if (strategy === 'sma' && fast >= slow) problem = 'The fast SMA window must be shorter than the slow window.';
    else if (!daily && from && to && from > to) problem = 'The start date must be on or before the end date.';
    else if (!daily && from && Date.parse(to || IST_DATE.format(new Date())) - Date.parse(from) > 366 * 86_400_000)
      problem = 'Choose an intraday window of one year or less.';
    setValidation(problem);
    if (!problem) run.mutate({
      strategy, symbol: ticker, capital: Number(fields.get('capital')),
      period: String(fields.get('period') ?? '1y'), from, to, rsiBuy, rsiSell, fast, slow,
    });
  }

  const dailyResult = result?.kind === 'daily' ? result.data : null;
  const replayResult = result?.kind === 'intraday' ? result : null;
  const holdout = replayResult?.data.walk_forward?.out_of_sample;
  const holdoutStats = holdout?.comparison[0];

  return (
    <div className="trading-workspace space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2 text-2xl font-bold">
          <BarChart2 className="h-6 w-6 text-primary" aria-hidden="true" /> Strategy Backtest
        </h1>
        {symbol.trim() && (
          <Button asChild size="sm" variant="outline">
            <Link to={`/chart?symbol=${encodeURIComponent(symbol.trim().toUpperCase())}`}>
              View {symbol.trim().toUpperCase()} chart
            </Link>
          </Button>
        )}
      </div>

      <Card className="card-dashboard">
        <CardBody className="space-y-3 p-4">
          {quickPicks.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-muted-foreground mr-1">Quick pick:</span>
              {quickPicks.map(item => (
                <button
                  key={item.symbol}
                  type="button"
                  onClick={() => setSymbol(item.symbol)}
                  className={`rounded-full px-2.5 py-0.5 text-xs font-mono font-medium transition-colors ${
                    symbol.toUpperCase() === item.symbol
                      ? 'bg-primary text-primary-foreground'
                      : 'bg-muted text-foreground hover:bg-primary/15 hover:text-primary'
                  }`}
                >
                  {item.video_watch ? '★ ' : ''}{item.symbol}
                </button>
              ))}
            </div>
          )}
          <form className="flex flex-wrap items-end gap-3" onSubmit={submit}>
            <label className="flex flex-col gap-1 text-sm">NSE symbol
              <Input name="symbol" value={symbol} onChange={e => setSymbol(e.target.value.toUpperCase())} required maxLength={30} />
            </label>
            <label className="flex flex-col gap-1 text-sm">Strategy
              <select className={FIELD} value={strategy} onChange={event => {
                setStrategy(event.target.value as Strategy);
                setValidation('');
              }}>
                <optgroup label="Daily candles">
                  {Object.entries(STRATEGIES).filter(([id]) => DAILY.has(id as Strategy)).map(([id, name]) =>
                    <option key={id} value={id}>{name}</option>)}
                </optgroup>
                <optgroup label="Intraday replay · five-minute candles">
                  {Object.entries(STRATEGIES).filter(([id]) => !DAILY.has(id as Strategy)).map(([id, name]) =>
                    <option key={id} value={id}>{name}</option>)}
                </optgroup>
              </select>
            </label>
            <label className="flex flex-col gap-1 text-sm">Starting capital (₹)
              <Input name="capital" type="number" min="1" step="0.01" defaultValue="50000" required />
            </label>
            {daily ? <label className="flex flex-col gap-1 text-sm">Lookback
              <select className={FIELD} name="period" defaultValue="1y">
                <option value="3mo">3 months</option><option value="6mo">6 months</option>
                <option value="1y">1 year</option><option value="2y">2 years</option>
              </select>
            </label> : <>
              <label className="flex flex-col gap-1 text-sm">From date (optional)
                <Input name="from" type="date" max={IST_DATE.format(new Date())} />
              </label>
              <label className="flex flex-col gap-1 text-sm">To date (optional)
                <Input name="to" type="date" max={IST_DATE.format(new Date())} />
              </label>
            </>}
            {strategy === 'rsi' && <>
              <label className="flex flex-col gap-1 text-sm">Buy below RSI
                <Input name="rsi-buy" type="number" min="0" max="100" step="0.1" defaultValue="30" required />
              </label>
              <label className="flex flex-col gap-1 text-sm">Sell above RSI
                <Input name="rsi-sell" type="number" min="0" max="100" step="0.1" defaultValue="70" required />
              </label>
            </>}
            {strategy === 'sma' && <>
              <label className="flex flex-col gap-1 text-sm">Fast SMA days
                <Input name="fast" type="number" min="1" max="250" defaultValue="20" required />
              </label>
              <label className="flex flex-col gap-1 text-sm">Slow SMA days
                <Input name="slow" type="number" min="2" max="250" defaultValue="50" required />
              </label>
            </>}
            <Button type="submit" disabled={run.isPending}>
              <Play className="h-4 w-4" aria-hidden="true" /> {run.isPending ? 'Running…' : 'Run backtest'}
            </Button>
          </form>
          <p className="mt-3 text-sm text-muted-foreground">
            {daily
              ? 'Uses completed daily candles. Simulated entries and exits use the signal close and exclude fees and slippage.'
              : 'Uses completed five-minute sessions, with the latest 60 calendar days by default. The replay fills at the next available bar open and estimates fees and slippage.'}
          </p>
          {(validation || run.error) && <p className="mt-2 text-sm text-warning" role="alert">
            {validation || (run.error && message(run.error))}
          </p>}
        </CardBody>
      </Card>

      {result && <Card className="card-dashboard">
        <CardHeader className="flex flex-wrap items-center justify-between gap-2 p-4">
          <CardTitle>
            {dailyResult ? `${dailyResult.symbol} · ${dailyResult.strategy}`
              : replayResult ? `${replayResult.symbol} · ${replayResult.report.label}` : ''}
          </CardTitle>
          <TradeModeBadge mode="backtest" />
        </CardHeader>
        <CardBody className="space-y-4 px-4 pb-4">
          {dailyResult && <>
            <p className="text-sm text-muted-foreground">
              {dailyResult.coverage.candles} daily candles · {dailyResult.coverage.from_date} to {dailyResult.coverage.to_date}
              {' · '}Evaluation starts {dailyResult.coverage.evaluated_from}
            </p>
            <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
              {[
                ['Starting capital', currency(dailyResult.initial_capital)], ['Ending equity', currency(dailyResult.final_equity)],
                ['Return before costs', percent(dailyResult.total_return)], ['Closed trades', dailyResult.total_trades],
                ['Win rate', dailyResult.total_trades ? percent(dailyResult.win_rate) : '—'],
                ['Open shares marked at last close', dailyResult.coverage.open_shares],
              ].map(([name, value]) => <div key={name}><dt className="text-muted-foreground">{name}</dt><dd className="font-mono font-semibold">{value}</dd></div>)}
            </dl>
          </>}
          {replayResult && <>
            <p className="text-sm text-muted-foreground">
              {replayResult.data.sessions.length} available sessions · {replayResult.data.sessions[0]} to {replayResult.data.sessions.at(-1)}
              {' · '}{percent(replayResult.data.slippage_rate * 100)} slippage per side
            </p>
            <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
              {[
                ['Starting capital', currency(replayResult.data.starting_capital)], ['Ending equity', currency(replayResult.report.ending_capital)],
                ['Gross P&L after slippage', currency(replayResult.report.gross_pnl)], ['Estimated fees', currency(replayResult.report.estimated_costs)],
                ['Net P&L', currency(replayResult.report.net_pnl)], ['Max drawdown', currency(replayResult.report.max_drawdown)],
                ['Fills', replayResult.report.fills], ['Skips', replayResult.report.skips],
              ].map(([name, value]) => <div key={name}><dt className="text-muted-foreground">{name}</dt><dd className="font-mono font-semibold">{value}</dd></div>)}
            </dl>
            {holdout && holdoutStats && <p className="text-sm text-muted-foreground">
              Holdout · {holdout.sessions.length} sessions · {holdoutStats.fills} fills · Net P&L {currency(holdoutStats.net_pnl)}
            </p>}
          </>}
          {!!equity?.length && <section aria-label={equityLabel} className="space-y-2">
            <h2 className="text-sm font-semibold">{equityLabel}</h2>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={equity} margin={{ top: 8, right: 32, left: 0, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                  <XAxis dataKey="date" minTickGap={32} tick={{ fill: 'var(--color-muted-foreground)', fontSize: 11 }} />
                  <YAxis domain={['auto', 'auto']} tick={{ fill: 'var(--color-muted-foreground)', fontSize: 11 }} tickFormatter={value => Number(value).toLocaleString('en-IN')} />
                  <Tooltip
                    formatter={value => [currency(Number(value)), 'Equity']}
                    contentStyle={{
                      backgroundColor: 'var(--color-card)',
                      borderColor: 'var(--color-border)',
                      color: 'var(--color-foreground)',
                      borderRadius: 8,
                    }}
                    labelStyle={{ color: 'var(--color-muted-foreground)' }}
                    itemStyle={{ color: 'var(--color-foreground)' }}
                  />
                  <Area dataKey="equity" type="linear" stroke="var(--color-primary)" fill="var(--color-primary)" fillOpacity={0.12} isAnimationActive={false} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </section>}
          <section aria-label="Simulated trades" className="space-y-2">
            <h2 className="text-sm font-semibold">Simulated trades</h2>
            {dailyResult && (dailyResult.trades.length ? <TradeTable
              columns={['Session', 'Side', 'Shares', 'Price', 'P&L before costs']}
              rows={dailyResult.trades.map(trade => [trade.date, trade.type, trade.shares, currency(trade.price), currency(trade.pnl)])}
            /> : <p className="text-sm text-muted-foreground">No fills in the evaluated sessions.</p>)}
            {replayResult && (replayResult.report.trades.length ? <TradeTable
              columns={['Session', 'Shares', 'Entry', 'Exit', 'Exit reason', 'Net P&L']}
              rows={replayResult.report.trades.map(trade => [trade.session, trade.qty, currency(trade.entry),
                currency(trade.exit_price), trade.outcome.replaceAll('_', ' '), currency(trade.net_pnl)])}
            /> : <p className="text-sm text-muted-foreground">No fills in the replay.</p>)}
          </section>
        </CardBody>
      </Card>}
    </div>
  );
}

function TradeTable({ columns, rows }: { columns: string[]; rows: Array<Array<string | number>> }) {
  return <div className="trading-table" role="region" aria-label="Simulated trades table" tabIndex={0}>
    <table className="w-full text-sm">
      <thead><tr className="border-b border-border bg-muted/30">
        {columns.map(column => <th key={column} scope="col" className="px-3 py-2 text-left">{column}</th>)}
      </tr></thead>
      <tbody className="divide-y divide-border/50">
        {rows.map((row, index) => <tr key={index}>
          {row.map((cell, column) => <td key={columns[column]} className="px-3 py-2 tabular-nums">{cell}</td>)}
        </tr>)}
      </tbody>
    </table>
  </div>;
}

export default Backtest;
