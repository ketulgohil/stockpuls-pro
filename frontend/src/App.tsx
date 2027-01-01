import { Routes, Route, useParams } from 'react-router-dom';
import { Suspense, lazy, type ComponentType } from 'react';
import { AppShell } from '@/components/layout/AppShell';
import { Card, CardBody } from '@/components/ui/card';
import { Spinner } from '@/components/ui/spinner';
import { ErrorBoundary } from '@/components/ErrorBoundary';
import { NAV_ITEMS } from '@/config/navigation';
import { SUB_TAB_MAP } from '@/config/sub-tabs';
import NoMatch from '@/pages/NoMatch';

// Eager-loaded pages (critical for initial render)
import Dashboard from '@/pages/Dashboard';

// Suspense fallback
function LoadingFallback() {
  return (
    <Card className="h-[400px]">
      <CardBody className="h-full flex items-center justify-center gap-2" role="status">
        <Spinner size="lg" />
        Loading page…
      </CardBody>
    </Card>
  );
}

// Map of page ID to lazy-loaded component
const pageComponents: Record<string, ComponentType> = {
  dashboard: Dashboard,
};

// Lazy load all other pages
const lazyPages: Record<string, () => Promise<{ default: ComponentType }>> = {
  chart: () => import('@/pages/Chart'),
  upstox: () => import('@/pages/UpstoxIntraday'),
  traderdesk: () => import('@/pages/TraderDesk'),
  portfolio: () => import('@/pages/Portfolio'),
  market: () => import('@/pages/Market'),
  screener: () => import('@/pages/Screener'),
  sentinel: () => import('@/pages/Sentinel'),
  'paper-trading': () => import('@/pages/PaperTrading'),
  watchlist: () => import('@/pages/Watchlist'),
  heatmap: () => import('@/pages/Heatmap'),
  compare: () => import('@/pages/Compare'),
  backtest: () => import('@/pages/Backtest'),
  'strategy-lab': () => import('@/pages/StrategyLab'),
  news: () => import('@/pages/News'),
  'ai-analysis': () => import('@/pages/AIAnalysis'),
  ipo: () => import('@/pages/IPO'),
  'system-health': () => import('@/pages/SystemHealth'),
  tools: () => import('@/pages/Tools'),
};

const CHUNK_RELOAD_KEY = 'stockpulse_chunk_reload';

function isChunkLoadError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error ?? '');
  return (
    /Failed to fetch dynamically imported module/i.test(message) ||
    /Loading chunk [\w-]+ failed/i.test(message) ||
    /Importing a module script failed/i.test(message)
  );
}

// Create lazy components for non-eager pages with one-time reload on stale chunk errors
const lazyComponents: Record<string, ComponentType> = {};

Object.entries(lazyPages).forEach(([key, loader]) => {
  lazyComponents[key] = lazy(() =>
    loader()
      .then((m) => {
        try {
          sessionStorage.removeItem(CHUNK_RELOAD_KEY);
        } catch {
          // Ignore storage errors in restricted browsing contexts.
        }
        const componentName = key.charAt(0).toUpperCase() + key.slice(1).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
        const moduleExports = m as Record<string, ComponentType>;
        return { default: m.default || moduleExports[componentName] };
      })
      .catch((error) => {
        if (isChunkLoadError(error) && typeof window !== 'undefined') {
          let alreadyReloaded = false;
          try {
            alreadyReloaded = sessionStorage.getItem(CHUNK_RELOAD_KEY) === '1';
            if (!alreadyReloaded) {
              sessionStorage.setItem(CHUNK_RELOAD_KEY, '1');
            }
          } catch {
            alreadyReloaded = false;
          }
          if (!alreadyReloaded) {
            window.location.reload();
            return new Promise<{ default: ComponentType }>(() => {});
          }
        }
        throw error;
      })
  );
});

// Merge all components
const allComponents = { ...pageComponents, ...lazyComponents };

// Helper to get component for a nav item
function getComponentForPath(path: string): ComponentType | null {
  const item = NAV_ITEMS.find((i) => i.path === path);
  if (!item) return null;
  return allComponents[item.id] || null;
}

function NestedPage({ Page, tabs }: { Page: ComponentType; tabs: readonly string[] }) {
  const { subTab } = useParams();
  return subTab && tabs.includes(subTab) ? <Page /> : <NoMatch />;
}

// Generate routes from NAV_ITEMS
function generateRoutes() {
  const routes: React.ReactElement[] = [];

  NAV_ITEMS.forEach((item) => {
    const Component = getComponentForPath(item.path);
    if (!Component) {
      console.warn(`[App] No component found for route: ${item.path} (id: ${item.id})`);
      return;
    }

    const subTabs = SUB_TAB_MAP[item.id] || [];
    const hasSubTabs = subTabs.length > 0;

    routes.push(
      <Route
        key={item.id}
        path={item.path}
        element={
          <ErrorBoundary name={item.label}>
            <Component />
          </ErrorBoundary>
        }
      />
    );

    // Nested sub-tab route: /parent/:subTab (e.g. /upstox/scanner, /paper-trading/orders)
    if (hasSubTabs) {
      routes.push(
        <Route
          key={`${item.id}-subtab`}
          path={`${item.path}/:subTab`}
          element={
            <ErrorBoundary name={item.label}>
              <NestedPage Page={Component} tabs={subTabs} />
            </ErrorBoundary>
          }
        />
      );
    }
  });

  // 404 fallback
  routes.push(
    <Route key="not-found" path="*" element={<NoMatch />} />
  );

  return routes as React.ReactElement[];
}

function App() {
  return (
    <AppShell>
      <ErrorBoundary name="App">
        <Suspense fallback={<LoadingFallback />}>
          <Routes>
            {generateRoutes()}
          </Routes>
        </Suspense>
      </ErrorBoundary>
    </AppShell>
  );
}

export default App;
