import { chartThemeStyle } from '@/styles/terminalTheme';

import * as React from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { cn } from '@/components/ui/cn';
import { Sidebar } from './Sidebar';
import { Topbar } from './Topbar';
import { useAppStore } from '@/stores/useAppStore';
import { NAV_ITEMS } from '@/config/navigation';
import { usePWA } from '@/hooks/usePWA';
import { PWAStatusToast } from '@/components/pwa/PWAStatus';

const QUICK_SEARCH_SYMBOLS = [
  'RELIANCE', 'TCS', 'HDFCBANK', 'INFY', 'ICICIBANK',
  'SBIN', 'TATAMOTORS', 'BHARTIARTL', 'ITC', 'LT', 'XAUUSD',
];

export interface AppShellProps {
  children: React.ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const chartRoute = location.pathname.replace(/\/$/, '') === '/chart';

  const [chartNavExpanded, setChartNavExpanded] = React.useState(false);
  const mainRef = React.useRef<HTMLElement>(null);
  const {
    sidebarCollapsed,
    toggleSidebar,
    mobileDrawerOpen,
    setMobileDrawerOpen,
    theme,
    setTheme,
    chartIndexTicker,
    setChartIndexTicker,
    density,
    setDensity,
    reducedMotion,
    setReducedMotion,
  } = useAppStore();
  const navCollapsed = chartRoute ? !chartNavExpanded : sidebarCollapsed;
  const toggleNavigation = React.useCallback(() => {
    if (chartRoute) setChartNavExpanded(expanded => !expanded);
    else toggleSidebar();
  }, [chartRoute, toggleSidebar]);

  const routeTheme = theme === 'light' ? 'light' : 'dark';
  React.useLayoutEffect(() => {
    const root = document.documentElement;
    const { colorScheme, ...variables } = chartThemeStyle(routeTheme);
    const previousScheme = root.style.colorScheme;
    const previousValues = Object.keys(variables).map(property => [property, root.style.getPropertyValue(property)] as const);
    root.style.colorScheme = colorScheme ?? '';
    for (const [property, value] of Object.entries(variables)) root.style.setProperty(property, String(value));
    return () => {
      root.style.colorScheme = previousScheme;
      for (const [property, value] of previousValues) root.style.setProperty(property, value);
    };
  }, [routeTheme]);

  const [shellDialog, setShellDialog] = React.useState<'help' | 'search' | null>(null);
  const helpOpen = shellDialog === 'help';
  const searchOpen = shellDialog === 'search';
  const shellDialogRef = React.useRef<HTMLDialogElement>(null);
  const closeShellDialog = React.useCallback(() => {
    shellDialogRef.current?.close();
    setShellDialog(null);
  }, []);
  React.useLayoutEffect(() => {
    const dialog = shellDialogRef.current;
    if (!shellDialog || !dialog) return;
    dialog.showModal();
    return () => dialog.close();
  }, [shellDialog]);
  const navigationDialog = React.useRef<HTMLDialogElement>(null);
  const closeNavigation = React.useCallback(() => {
    navigationDialog.current?.close();
    setMobileDrawerOpen(false);
  }, [setMobileDrawerOpen]);
  React.useLayoutEffect(() => {
    const dialog = navigationDialog.current;
    if (!mobileDrawerOpen || !dialog) return;
    const desktop = window.matchMedia('(min-width: 1024px)');
    if (desktop.matches) { closeNavigation(); return; }
    const onViewportChange = () => { if (desktop.matches) closeNavigation(); };
    desktop.addEventListener('change', onViewportChange);
    dialog.showModal();
    return () => {
      desktop.removeEventListener('change', onViewportChange);
      dialog.close();
    };
  }, [closeNavigation, mobileDrawerOpen]);
  const [settingsOpen, setSettingsOpen] = React.useState(false);
  const pwa = usePWA();
  const settingsDialog = React.useRef<HTMLDialogElement>(null);
  const settingsOpener = React.useRef<HTMLElement | null>(null);
  const openSettings = () => {
    settingsOpener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setSettingsOpen(true);
  };
  const closeSettings = React.useCallback(() => {
    settingsDialog.current?.close();
    setSettingsOpen(false);
    if (settingsOpener.current?.isConnected) settingsOpener.current.focus({ preventScroll: true });
    else document.querySelector<HTMLElement>('[aria-label="Open mobile navigation menu"]')?.focus({ preventScroll: true });
  }, []);
  React.useLayoutEffect(() => {
    const dialog = settingsDialog.current;
    if (!settingsOpen || !dialog) return;
    dialog.showModal();
    return () => dialog.close();
  }, [settingsOpen]);
  const [searchQuery, setSearchQuery] = React.useState('');
  const [selectedIndex, setSelectedIndex] = React.useState(0);

  const searchResults = React.useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const pages = NAV_ITEMS.filter((item) =>
      !q || item.label.toLowerCase().includes(q) || item.path.toLowerCase().includes(q)
    ).slice(0, 6).map((item) => ({
      id: `page-${item.id}`,
      label: item.label,
      subtitle: item.path,
      kind: 'Page' as const,
      path: item.path,
    }));

    const symbols = QUICK_SEARCH_SYMBOLS.filter((sym) =>
      !q || sym.toLowerCase().includes(q)
    ).slice(0, 5).map((sym) => ({
      id: `sym-${sym}`,
      label: sym,
      subtitle: 'Open Live Chart',
      kind: 'Symbol' as const,
      path: `/chart?symbol=${sym}`,
    }));

    return [...pages, ...symbols];
  }, [searchQuery]);

  const activeSearchResultId = searchResults[selectedIndex] ? `quick-search-${searchResults[selectedIndex].id}` : undefined;
  React.useEffect(() => {
    setSelectedIndex(0);
  }, [searchQuery, searchOpen]);
  React.useEffect(() => {
    if (searchOpen && activeSearchResultId) {
      document.getElementById(activeSearchResultId)?.scrollIntoView({ block: 'nearest' });
    }
  }, [activeSearchResultId, searchOpen]);

  const handleSelectSearchResult = React.useCallback((path: string) => {
    closeShellDialog();
    setSearchQuery('');
    navigate(path);
  }, [closeShellDialog, navigate]);

  // Focus management on route change
  React.useEffect(() => {
    if (mainRef.current) {
      mainRef.current.focus({ preventScroll: true });
    }
  }, [location.pathname]);

  // Global keyboard shortcuts
  React.useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // Toggle sidebar: Ctrl+B or Cmd+B
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b') {
        e.preventDefault();
        toggleNavigation();
      }

      // Quick Search: Ctrl+K or Cmd+K
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (!settingsOpen) {
          if (searchOpen) closeShellDialog();
          else setShellDialog('search');
        }
      }

      // Keyboard Help: '?' key when not in an input
      if (
        e.key === '?' &&
        !['INPUT', 'TEXTAREA', 'SELECT'].includes((e.target as HTMLElement)?.tagName)
      ) {
        e.preventDefault();
        if (!settingsOpen) {
          if (helpOpen) closeShellDialog();
          else setShellDialog('help');
        }
      }

    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [toggleNavigation, helpOpen, searchOpen, settingsOpen, closeShellDialog]);

  return (
    <div data-reduced-motion={reducedMotion || undefined} className="min-h-screen bg-background text-foreground flex flex-col antialiased">
      {/* Skip to Main Content Link for WCAG 2.2 AA accessibility */}
      <a
        href="#main-content"
        className={cn(
          'sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[var(--z-toast)]',
          'px-4 py-2 bg-primary text-on-primary font-medium rounded-md shadow-3 outline-none ring-2 ring-focus-ring'
        )}
      >
        Skip to main content
      </a>

      {/* Desktop Persistent Sidebar */}
      <div className="hidden lg:block">
        <Sidebar collapsed={navCollapsed} onToggle={toggleNavigation} onOpenSettings={openSettings} />
      </div>

      {mobileDrawerOpen && (
        <dialog ref={navigationDialog} aria-label="Mobile navigation"
          className="fixed inset-y-0 left-0 m-0 h-full max-h-none w-72 max-w-full bg-background p-0 text-foreground backdrop:bg-black/75"
          onCancel={event => { event.preventDefault(); closeNavigation(); }}
          onClick={event => { if (event.target === event.currentTarget) closeNavigation(); }}>
          <Sidebar isMobile onClose={closeNavigation} onOpenSettings={openSettings} />
        </dialog>
      )}

      {/* Sticky Topbar */}
      <Topbar
        sidebarCollapsed={navCollapsed}
        chartWorkspace={chartRoute}
        onOpenMobileMenu={() => setMobileDrawerOpen(true)}
        onOpenSearch={() => setShellDialog('search')}
        onOpenHelp={() => setShellDialog('help')}
      />

      {/* Main Content Area */}
      <main
        ref={mainRef}
        id="main-content"
        tabIndex={-1}
        className={cn(
          'flex-1 min-w-0 flex flex-col duration-base outline-none',
          chartRoute ? 'transition-[margin]' : 'transition-[padding]',
          chartRoute
            ? navCollapsed ? 'lg:ml-14' : 'lg:ml-64'
            : navCollapsed ? 'lg:pl-14' : 'lg:pl-64',
          chartRoute ? 'p-0' : density === 'compact' ? 'p-3 md:p-4' : 'p-4 md:p-6'
        )}
        role="main"
      >
        <div className={cn('flex-1 min-w-0 w-full flex flex-col', !chartRoute && 'max-w-7xl mx-auto main-container')}>
          {children}
        </div>
      </main>

      {/* Keyboard Shortcuts Dialog Modal */}
      {helpOpen && (
        <dialog ref={shellDialogRef} aria-labelledby="help-title"
          className="m-auto max-h-[calc(100%-2rem)] w-[calc(100%-2rem)] max-w-md overflow-auto rounded-xl border border-border bg-card p-0 text-foreground shadow-4 backdrop:bg-black/75"
          onCancel={event => { event.preventDefault(); closeShellDialog(); }}
          onClick={event => { if (event.target === event.currentTarget) closeShellDialog(); }}>
          <div className="p-6">
            <h2 id="help-title" className="text-lg font-semibold text-foreground mb-4">
              Keyboard Shortcuts
            </h2>
            <div className="space-y-3 text-sm">
              <div className="flex items-center justify-between py-1 border-b border-border/50">
                <span className="text-muted-foreground">Toggle Sidebar</span>
                <kbd className="px-2 py-0.5 rounded bg-muted border border-border text-xs font-mono">⌘B / Ctrl+B</kbd>
              </div>
              <div className="flex items-center justify-between py-1 border-b border-border/50">
                <span className="text-muted-foreground">Quick Search</span>
                <kbd className="px-2 py-0.5 rounded bg-muted border border-border text-xs font-mono">⌘K / Ctrl+K</kbd>
              </div>
              <div className="flex items-center justify-between py-1 border-b border-border/50">
                <span className="text-muted-foreground">Help / Shortcuts</span>
                <kbd className="px-2 py-0.5 rounded bg-muted border border-border text-xs font-mono">?</kbd>
              </div>
              <div className="flex items-center justify-between py-1 border-b border-border/50">
                <span className="text-muted-foreground">Close Modals / Overlays</span>
                <kbd className="px-2 py-0.5 rounded bg-muted border border-border text-xs font-mono">Esc</kbd>
              </div>
              <div className="flex items-center justify-between py-1">
                <span className="text-muted-foreground">Navigate Controls</span>
                <kbd className="px-2 py-0.5 rounded bg-muted border border-border text-xs font-mono">Tab / Shift+Tab</kbd>
              </div>
            </div>
            <div className="mt-6 flex justify-end">
              <button
                type="button"
                onClick={closeShellDialog}
                className="px-4 py-2 rounded-md bg-primary text-on-primary text-sm font-medium hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Got it
              </button>
            </div>
          </div>
        </dialog>
      )}

      {/* Global Quick Search Modal */}
      {searchOpen && (
        <dialog ref={shellDialogRef} aria-labelledby="search-title"
          className="mx-auto mb-auto mt-[min(5rem,8dvh)] max-h-[calc(100%-6rem)] w-[calc(100%-2rem)] max-w-lg overflow-auto rounded-xl border border-border bg-card p-0 text-foreground shadow-4 backdrop:bg-black/75"
          onCancel={event => { event.preventDefault(); closeShellDialog(); }}
          onClick={event => { if (event.target === event.currentTarget) closeShellDialog(); }}>
          <div className="p-4">
            <h2 id="search-title" className="sr-only">Quick Search</h2>
            <input
              type="text"
              autoFocus
              role="combobox"
              aria-labelledby="search-title"
              aria-autocomplete="list"
              aria-expanded
              aria-controls="quick-search-results"
              aria-activedescendant={activeSearchResultId}
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'ArrowDown') {
                  e.preventDefault();
                  setSelectedIndex((prev) => (searchResults.length > 0 ? (prev + 1) % searchResults.length : 0));
                } else if (e.key === 'ArrowUp') {
                  e.preventDefault();
                  setSelectedIndex((prev) => (searchResults.length > 0 ? (prev - 1 + searchResults.length) % searchResults.length : 0));
                } else if (e.key === 'Enter' && searchResults[selectedIndex]) {
                  e.preventDefault();
                  handleSelectSearchResult(searchResults[selectedIndex].path);
                }
              }}
              placeholder="Search symbols (RELIANCE, NIFTY...), tabs, tools..."
              className="w-full bg-background border border-border rounded-lg px-3.5 py-2.5 text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary"
            />
            <div className="mt-2 max-h-64 overflow-y-auto divide-y divide-border/40" id="quick-search-results" role="listbox" aria-label="Search results">
              {searchResults.length === 0 ? (
                <p className="py-6 text-center text-xs text-muted-foreground">No matching pages or symbols</p>
              ) : (
                searchResults.map((result, idx) => (
                  <button
                    key={result.id}
                    type="button"
                    role="option"
                    id={`quick-search-${result.id}`}
                    tabIndex={-1}
                    aria-selected={idx === selectedIndex}
                    onClick={() => handleSelectSearchResult(result.path)}
                    className={cn(
                      'w-full flex items-center justify-between px-3 py-2 text-left text-sm rounded-md transition-colors',
                      idx === selectedIndex ? 'bg-primary/15 text-primary' : 'text-foreground hover:bg-muted/60',
                    )}
                  >
                    <span className="font-medium truncate">{result.label}</span>
                    <span className="text-xs font-mono text-muted-foreground ml-2 shrink-0">
                      {result.kind} · {result.subtitle}
                    </span>
                  </button>
                ))
              )}
            </div>
            <div className="mt-3 text-xs text-muted-foreground flex flex-wrap justify-between items-center gap-2 px-1">
              <button type="button" onClick={closeShellDialog} className="rounded px-2 py-1 hover:bg-muted">Close search</button>
              <span><kbd className="px-1 py-0.5 rounded bg-muted text-[10px]">↑</kbd> <kbd className="px-1 py-0.5 rounded bg-muted text-[10px]">↓</kbd> to navigate · <kbd className="px-1 py-0.5 rounded bg-muted text-[10px]">↵</kbd> open</span>
            </div>
          </div>
        </dialog>
      )}

      {/* Settings Modal */}
      {settingsOpen && (
        <dialog ref={settingsDialog} aria-labelledby="settings-title"
          className="m-auto max-h-[calc(100%-2rem)] w-[calc(100%-2rem)] max-w-md overflow-auto rounded-xl border border-border bg-card p-0 text-foreground shadow-4 backdrop:bg-black/60"
          onCancel={event => { event.preventDefault(); closeSettings(); }}
          onClick={event => { if (event.target === event.currentTarget) closeSettings(); }}>
          <div className="p-4 sm:p-6">
            <h2 id="settings-title" className="text-lg font-semibold text-foreground mb-4">
              Terminal Settings
            </h2>
            <div className="space-y-4 text-sm">
              <label className="flex items-center justify-between gap-4 border-b border-border pb-3 font-medium">
                Appearance
                <select value={routeTheme} onChange={event => setTheme(event.target.value === 'light' ? 'light' : 'dark')}
                  className="rounded-md border border-[var(--color-control-outline)] bg-card px-2 py-1">
                  <option value="dark">Dark</option>
                  <option value="light">Light</option>
                </select>
              </label>
              <label className="flex items-center justify-between gap-4 border-b border-border pb-3 font-medium">
                Market ticker on charts
                <input type="checkbox" checked={chartIndexTicker} onChange={event => setChartIndexTicker(event.target.checked)} />
              </label>
              <div className="flex items-center justify-between py-2 border-b border-border/50">
                <div>
                  <p className="font-medium text-foreground">Layout Density</p>
                  <p className="text-xs text-muted-foreground">Adjust spacing across tables and cards</p>
                </div>
                <div className="flex gap-1 bg-muted p-1 rounded-md">
                  {(['compact', 'comfortable'] as const).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => setDensity(mode)}
                      aria-pressed={density === mode}
                      className={cn(
                        'px-2.5 py-1 text-xs rounded capitalize transition-colors',
                        density === mode ? 'bg-primary text-on-primary' : 'text-muted-foreground hover:text-foreground',
                      )}
                    >
                      {mode}
                    </button>
                  ))}
                </div>
              </div>
              <div className="flex items-center justify-between py-2">
                <div>
                  <p className="font-medium text-foreground">Reduced Motion</p>
                  <p className="text-xs text-muted-foreground">Minimize UI animations and transitions</p>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-label="Reduced motion"
                  aria-checked={reducedMotion}
                  onClick={() => setReducedMotion(!reducedMotion)}
                  className={cn(
                    'px-3 py-1 text-xs rounded-md border transition-colors',
                    reducedMotion
                      ? 'bg-primary text-on-primary border-primary'
                      : 'bg-muted text-muted-foreground border-border hover:text-foreground',
                  )}
                >
                  {reducedMotion ? 'On' : 'Off'}
                </button>
              </div>
              {pwa.canInstall && (
                <div className="flex items-center justify-between gap-4 border-t border-border/50 pt-3">
                  <div>
                    <p className="font-medium text-foreground">Install App</p>
                    <p className="text-xs text-muted-foreground">Launch StockPulse Pro in its own window</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => void pwa.promptInstall()}
                    className="px-3 py-1.5 text-xs font-medium rounded-md bg-primary text-on-primary hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                  >
                    Install
                  </button>
                </div>
              )}
            </div>
            <div className="mt-6 flex justify-end">
              <button
                type="button"
                onClick={closeSettings}
                className="px-4 py-2 rounded-md bg-primary text-on-primary text-sm font-medium hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Done
              </button>
            </div>
          </div>
        </dialog>
      )}
      <PWAStatusToast
        isOnline={pwa.isOnline}
        updateAvailable={pwa.updateAvailable}
        onApplyUpdate={pwa.applyUpdate}
      />
    </div>
  );
}
