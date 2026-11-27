'use client';

import * as React from 'react';
import { useLocation } from 'react-router-dom';
import { cn } from '@/components/ui/cn';
import { Sidebar } from './Sidebar';
import { Topbar } from './Topbar';
import { useAppStore } from '@/stores/useAppStore';

export interface AppShellProps {
  children: React.ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const location = useLocation();
  const mainRef = React.useRef<HTMLElement>(null);
  const {
    sidebarCollapsed,
    toggleSidebar,
    mobileDrawerOpen,
    setMobileDrawerOpen,
    density,
  } = useAppStore();

  const [helpOpen, setHelpOpen] = React.useState(false);
  const [searchOpen, setSearchOpen] = React.useState(false);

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
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [toggleSidebar, mobileDrawerOpen, setMobileDrawerOpen, helpOpen, searchOpen]);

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
        <Sidebar />
      </div>

      {/* Mobile Drawer Backdrop & Sidebar */}
      {mobileDrawerOpen && (
        <div className="fixed inset-0 z-[var(--z-modal-backdrop)] lg:hidden">
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-sm animate-fade-in"
            onClick={() => setMobileDrawerOpen(false)}
            aria-hidden="true"
          />
          <Sidebar isMobile onClose={() => setMobileDrawerOpen(false)} />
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
              placeholder="Search symbols (RELIANCE, NIFTY...), tabs, tools..."
              className="w-full bg-background border border-border rounded-lg px-3.5 py-2.5 text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary"
            />
            <div className="mt-3 text-xs text-muted-foreground flex justify-between items-center px-1">
              <span>Press <kbd className="px-1 py-0.5 rounded bg-muted text-[10px]">ESC</kbd> to close</span>
              <span><kbd className="px-1 py-0.5 rounded bg-muted text-[10px]">↑</kbd> <kbd className="px-1 py-0.5 rounded bg-muted text-[10px]">↓</kbd> to navigate</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
