
import * as React from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { cn } from '@/components/ui/cn';
import { Sidebar } from './Sidebar';
import { Topbar } from './Topbar';
import { useAppStore } from '@/stores/useAppStore';
import { NAV_ITEMS } from '@/config/navigation';

const QUICK_SEARCH_SYMBOLS = [
  'RELIANCE', 'TCS', 'HDFCBANK', 'INFY', 'ICICIBANK',
  'SBIN', 'TATAMOTORS', 'BHARTIARTL', 'ITC', 'LT',
];

export interface AppShellProps {
  children: React.ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const mainRef = React.useRef<HTMLElement>(null);
  const {
    sidebarCollapsed,
    toggleSidebar,
    mobileDrawerOpen,
    setMobileDrawerOpen,
    density,
    setDensity,
    reducedMotion,
    setReducedMotion,
  } = useAppStore();

  const [helpOpen, setHelpOpen] = React.useState(false);
  const [searchOpen, setSearchOpen] = React.useState(false);
  const [settingsOpen, setSettingsOpen] = React.useState(false);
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

  React.useEffect(() => {
    setSelectedIndex(0);
  }, [searchQuery, searchOpen]);

  const handleSelectSearchResult = React.useCallback((path: string) => {
    setSearchOpen(false);
    setSearchQuery('');
    navigate(path);
  }, [navigate]);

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
        toggleSidebar();
      }

      // Quick Search: Ctrl+K or Cmd+K
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setSearchOpen((prev) => !prev);
      }

      // Keyboard Help: '?' key when not in an input
      if (
        e.key === '?' &&
        !['INPUT', 'TEXTAREA', 'SELECT'].includes((e.target as HTMLElement)?.tagName)
      ) {
        e.preventDefault();
        setHelpOpen((prev) => !prev);
      }

      // Close mobile drawer on Escape
      if (e.key === 'Escape') {
        if (mobileDrawerOpen) setMobileDrawerOpen(false);
        if (helpOpen) setHelpOpen(false);
        if (searchOpen) setSearchOpen(false);
        if (settingsOpen) setSettingsOpen(false);
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [toggleSidebar, mobileDrawerOpen, setMobileDrawerOpen, helpOpen, searchOpen, settingsOpen]);

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col antialiased">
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
        <Sidebar onOpenSettings={() => setSettingsOpen(true)} />
      </div>

      {/* Mobile Drawer Backdrop & Sidebar */}
      {mobileDrawerOpen && (
        <div className="fixed inset-0 z-[var(--z-modal-backdrop)] lg:hidden">
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-sm animate-fade-in"
            onClick={() => setMobileDrawerOpen(false)}
            aria-hidden="true"
          />
          <Sidebar
            isMobile
            onClose={() => setMobileDrawerOpen(false)}
            onOpenSettings={() => setSettingsOpen(true)}
          />
        </div>
      )}

      {/* Sticky Topbar */}
      <Topbar
        onOpenMobileMenu={() => setMobileDrawerOpen(true)}
        onOpenSearch={() => setSearchOpen(true)}
        onOpenHelp={() => setHelpOpen(true)}
      />

      {/* Main Content Area */}
      <main
        ref={mainRef}
        id="main-content"
        tabIndex={-1}
        className={cn(
          'flex-1 flex flex-col transition-all duration-base outline-none',
          sidebarCollapsed ? 'lg:pl-16' : 'lg:pl-64',
          density === 'compact' ? 'p-3 md:p-4' : 'p-4 md:p-6'
        )}
        role="main"
      >
        <div className="flex-1 w-full max-w-7xl mx-auto flex flex-col main-container">
          {children}
        </div>
      </main>

      {/* Keyboard Shortcuts Dialog Modal */}
      {helpOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="help-title"
          className="fixed inset-0 z-[var(--z-modal)] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-sm"
            onClick={() => setHelpOpen(false)}
            aria-hidden="true"
          />
          <div className="relative w-full max-w-md rounded-xl bg-card border border-border p-6 shadow-4 z-10 animate-scale-in">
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
                onClick={() => setHelpOpen(false)}
                className="px-4 py-2 rounded-md bg-primary text-on-primary text-sm font-medium hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Got it
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Global Quick Search Modal */}
      {searchOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="search-title"
          className="fixed inset-0 z-[var(--z-modal)] flex items-start justify-center pt-20 p-4"
        >
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-sm"
            onClick={() => setSearchOpen(false)}
            aria-hidden="true"
          />
          <div className="relative w-full max-w-lg rounded-xl bg-card border border-border p-4 shadow-4 z-10 animate-scale-in">
            <h2 id="search-title" className="sr-only">Quick Search</h2>
            <input
              type="text"
              autoFocus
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
            <div className="mt-2 max-h-64 overflow-y-auto divide-y divide-border/40" role="listbox" aria-label="Search results">
              {searchResults.length === 0 ? (
                <p className="py-6 text-center text-xs text-muted-foreground">No matching pages or symbols</p>
              ) : (
                searchResults.map((result, idx) => (
                  <button
                    key={result.id}
                    type="button"
                    role="option"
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
            <div className="mt-3 text-xs text-muted-foreground flex justify-between items-center px-1">
              <span>Press <kbd className="px-1 py-0.5 rounded bg-muted text-[10px]">ESC</kbd> to close</span>
              <span><kbd className="px-1 py-0.5 rounded bg-muted text-[10px]">↑</kbd> <kbd className="px-1 py-0.5 rounded bg-muted text-[10px]">↓</kbd> to navigate · <kbd className="px-1 py-0.5 rounded bg-muted text-[10px]">↵</kbd> open</span>
            </div>
          </div>
        </div>
      )}

      {/* Settings Modal */}
      {settingsOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="settings-title"
          className="fixed inset-0 z-[var(--z-modal)] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-sm"
            onClick={() => setSettingsOpen(false)}
            aria-hidden="true"
          />
          <div className="relative w-full max-w-md rounded-xl bg-card border border-border p-6 shadow-4 z-10 animate-scale-in">
            <h2 id="settings-title" className="text-lg font-semibold text-foreground mb-4">
              Terminal Settings
            </h2>
            <div className="space-y-4 text-sm">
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
            </div>
            <div className="mt-6 flex justify-end">
              <button
                type="button"
                onClick={() => setSettingsOpen(false)}
                className="px-4 py-2 rounded-md bg-primary text-on-primary text-sm font-medium hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
