import { Routes, Route } from 'react-router-dom';
import { Suspense, lazy } from 'react';
import { AppShell } from '@/components/layout/AppShell';
import { Card, CardBody } from '@/components/ui/card';
import { Spinner } from '@/components/ui/spinner';
import { ErrorBoundary } from '@/components/ErrorBoundary';

// Page imports
import Dashboard from '@/pages/Dashboard';
import Chart from '@/pages/Chart';
import UpstoxIntraday from '@/pages/UpstoxIntraday';
import TraderDesk from '@/pages/TraderDesk';

// Lazy-loaded pages for code splitting
const Portfolio = lazy(() => import('@/pages/Portfolio').then(m => ({ default: m.default || m.Portfolio })));
const Market = lazy(() => import('@/pages/Market').then(m => ({ default: m.default || m.Market })));
const Screener = lazy(() => import('@/pages/Screener').then(m => ({ default: m.default || m.Screener })));
const Signals = lazy(() => import('@/pages/Signals').then(m => ({ default: m.default || m.Signals })));
const Sentinel = lazy(() => import('@/pages/Sentinel').then(m => ({ default: m.default || m.Sentinel })));
const PaperTrading = lazy(() => import('@/pages/PaperTrading').then(m => ({ default: m.default || m.PaperTrading })));
const Watchlist = lazy(() => import('@/pages/Watchlist').then(m => ({ default: m.default || m.Watchlist })));
const Sectors = lazy(() => import('@/pages/Sectors').then(m => ({ default: m.default || m.Sectors })));
const Heatmap = lazy(() => import('@/pages/Heatmap').then(m => ({ default: m.default || m.Heatmap })));
const Compare = lazy(() => import('@/pages/Compare').then(m => ({ default: m.default || m.Compare })));
const Backtest = lazy(() => import('@/pages/Backtest').then(m => ({ default: m.default || m.Backtest })));
const News = lazy(() => import('@/pages/News').then(m => ({ default: m.default || m.News })));
const AIAnalysis = lazy(() => import('@/pages/AIAnalysis').then(m => ({ default: m.default || m.AIAnalysis })));
const IPO = lazy(() => import('@/pages/IPO').then(m => ({ default: m.default || m.IPO })));
const Calculators = lazy(() => import('@/pages/Calculators').then(m => ({ default: m.default || m.Calculators })));
const Tools = lazy(() => import('@/pages/Tools').then(m => ({ default: m.default || m.Tools })));
const Gold = lazy(() => import('@/pages/Gold').then(m => ({ default: m.default || m.Gold })));
const MutualFunds = lazy(() => import('@/pages/MutualFunds').then(m => ({ default: m.default || m.MutualFunds })));
const Results = lazy(() => import('@/pages/Results').then(m => ({ default: m.default || m.Results })));
const Invest = lazy(() => import('@/pages/Invest').then(m => ({ default: m.default || m.Invest })));
const Analysis = lazy(() => import('@/pages/Analysis').then(m => ({ default: m.default || m.Analysis })));

// Suspense fallback
function LoadingFallback() {
  return (
    <Card className="h-[400px]">
      <CardBody className="h-full flex items-center justify-center">
        <Spinner size="lg" />
      </CardBody>
    </Card>
  );
}

function App() {
  return (
    <AppShell>
      <ErrorBoundary name="App">
        <Suspense fallback={<LoadingFallback />}>
          <Routes>
            <Route path="/" element={<ErrorBoundary name="Dashboard"><Dashboard /></ErrorBoundary>} />
            <Route path="/portfolio" element={<ErrorBoundary name="Portfolio"><Portfolio /></ErrorBoundary>} />
            <Route path="/market" element={<ErrorBoundary name="Market"><Market /></ErrorBoundary>} />
            <Route path="/chart" element={<ErrorBoundary name="Chart"><Chart /></ErrorBoundary>} />
            <Route path="/screener" element={<ErrorBoundary name="Screener"><Screener /></ErrorBoundary>} />
            <Route path="/signals" element={<ErrorBoundary name="Signals"><Signals /></ErrorBoundary>} />
            <Route path="/sentinel" element={<ErrorBoundary name="Sentinel"><Sentinel /></ErrorBoundary>} />
            <Route path="/upstox" element={<ErrorBoundary name="UpstoxIntraday"><UpstoxIntraday /></ErrorBoundary>} />
            <Route path="/traderdesk" element={<ErrorBoundary name="TraderDesk"><TraderDesk /></ErrorBoundary>} />
            <Route path="/paper-trading" element={<ErrorBoundary name="PaperTrading"><PaperTrading /></ErrorBoundary>} />
            <Route path="/watchlist" element={<ErrorBoundary name="Watchlist"><Watchlist /></ErrorBoundary>} />
            <Route path="/sectors" element={<ErrorBoundary name="Sectors"><Sectors /></ErrorBoundary>} />
            <Route path="/heatmap" element={<ErrorBoundary name="Heatmap"><Heatmap /></ErrorBoundary>} />
            <Route path="/compare" element={<ErrorBoundary name="Compare"><Compare /></ErrorBoundary>} />
            <Route path="/backtest" element={<ErrorBoundary name="Backtest"><Backtest /></ErrorBoundary>} />
            <Route path="/news" element={<ErrorBoundary name="News"><News /></ErrorBoundary>} />
            <Route path="/ai-analysis" element={<ErrorBoundary name="AIAnalysis"><AIAnalysis /></ErrorBoundary>} />
            <Route path="/ipo" element={<ErrorBoundary name="IPO"><IPO /></ErrorBoundary>} />
            <Route path="/calculators" element={<ErrorBoundary name="Calculators"><Calculators /></ErrorBoundary>} />
            <Route path="/tools" element={<ErrorBoundary name="Tools"><Tools /></ErrorBoundary>} />
            <Route path="/gold" element={<ErrorBoundary name="Gold"><Gold /></ErrorBoundary>} />
            <Route path="/mutual-funds" element={<ErrorBoundary name="MutualFunds"><MutualFunds /></ErrorBoundary>} />
            <Route path="/results" element={<ErrorBoundary name="Results"><Results /></ErrorBoundary>} />
            <Route path="/invest" element={<ErrorBoundary name="Invest"><Invest /></ErrorBoundary>} />
            <Route path="/analysis" element={<ErrorBoundary name="Analysis"><Analysis /></ErrorBoundary>} />
          </Routes>
        </Suspense>
      </ErrorBoundary>
    </AppShell>
  );
}

export default App;