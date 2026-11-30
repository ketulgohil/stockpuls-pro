
import { NavLink, useLocation } from 'react-router-dom';
import { ChevronLeft, ChevronRight, Settings } from 'lucide-react';
import { cn } from '@/components/ui/cn';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Tooltip } from '@/components/ui/tooltip';
import { NAV_CATEGORIES, NAV_ITEMS } from '@/config/navigation';
import { useAppStore } from '@/stores/useAppStore';
import { memo, useCallback } from 'react';

interface SidebarProps {
  isMobile?: boolean;
  onClose?: () => void;
}

const collapseTransitions = 'transition-all duration-base ease-out';

// Sub-tab configuration - extracted for memoization
const SUB_TAB_MAP: Record<string, string[]> = {
  upstox: ['scanner', 'orb', 'signals', 'paper', 'backtest'],
  traderdesk: ['step-1', 'step-2', 'step-3', 'step-4', 'step-5', 'step-6', 'step-7', 'step-8', 'step-9', 'step-10'],
  'paper-trading': ['positions', 'orders', 'analytics', 'journal', 'equity', 'capital', 'auto-trade'],
};

const SUB_TAB_LABELS: Record<string, string> = {
  scanner: 'Scanner',
  orb: 'ORB Tracker',
  signals: 'Signals',
  paper: 'Paper Trade',
  backtest: 'Backtest',
  'step-1': '1. Scanner',
  'step-2': '2. Entry',
  'step-3': '3. Exit',
  'step-4': '4. Sizing',
  'step-5': '5. Risk',
  'step-6': '6. Orders',
  'step-7': '7. Time Machine',
  'step-8': '8. Institutional',
  'step-9': '9. Analyst',
  'step-10': '10. Alerts',
  positions: 'Positions',
  orders: 'Orders',
  analytics: 'Analytics',
  journal: 'Journal',
  equity: 'Equity Curve',
  capital: 'Capital Mgmt',
  'auto-trade': 'Auto Trade',
};

// Memoized NavItem component
interface NavItemProps {
  item: typeof NAV_ITEMS[0];
  active: boolean;
  hasSubTabs: boolean;
  subTabs: string[];
  sidebarCollapsed: boolean;
  isMobile: boolean;
  density: 'compact' | 'comfortable';
  onClick: (parentId?: string) => void;
  onSubTabClick: () => void;
  renderSubTabs?: boolean;
  level?: number;
  getSubTabLabel: (subId: string) => string;
  isSubTabActive: (subId: string) => boolean;
}

const NavItem = memo(function NavItem({
  item,
  active,
  hasSubTabs,
  subTabs,
  sidebarCollapsed,
  isMobile,
  density,
  onClick,
  onSubTabClick,
  renderSubTabs = false,
  level = 0,
  getSubTabLabel,
  isSubTabActive,
}: NavItemProps) {
  const tooltipContent = sidebarCollapsed && !isMobile ? item.label : '';

  const handleClick = () => onClick(item.id);

  return (
    <div key={item.id} className="w-full">
      <Tooltip content={tooltipContent} side="right" delayDuration={200}>
        {hasSubTabs ? (
          <div
            onClick={handleClick}
            className={cn(
              'relative w-full flex items-center gap-3 rounded-lg px-3 py-2.5',
              'text-sm font-medium transition-colors',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background',
              active ? 'bg-primary/10 text-primary' : 'text-muted-foreground hover:bg-accent hover:text-foreground',
              density === 'comfortable' && 'py-3',
            )}
            style={{ paddingLeft: level === 1 ? '12px' : undefined }}
            role="button"
            tabIndex={0}
            aria-current={active ? 'page' : undefined}
            aria-expanded={active && !sidebarCollapsed && !isMobile}
          >
            <item.icon className="h-5 w-5 flex-shrink-0" aria-hidden="true" />
            {!sidebarCollapsed && !isMobile && (
              <>
                <span className="flex-1 truncate">{item.label}</span>
                {item.badge && (
                  <Badge variant={item.badgeVariant || 'default'} size="sm" className="flex-shrink-0">
                    {item.badge}
                  </Badge>
                )}
                {item.featured && (
                  <span className="flex-shrink-0" aria-hidden="true">
                    <span className="relative flex h-2 w-2">
                      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-primary opacity-75" />
                      <span className="relative inline-flex rounded-full h-2 w-2 bg-primary" />
                    </span>
                  </span>
                )}
                {hasSubTabs && (
                  <ChevronRight className={cn(
                    'h-4 w-4 flex-shrink-0 transition-transform',
                    active && 'rotate-90',
                  )} aria-hidden="true" />
                )}
              </>
            )}
          </div>
        ) : (
          <NavLink
            to={item.path}
            onClick={handleClick}
            className={cn(
              'relative w-full flex items-center gap-3 rounded-lg px-3 py-2.5',
              'text-sm font-medium transition-colors',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background',
              active ? 'bg-primary/10 text-primary' : 'text-muted-foreground hover:bg-accent hover:text-foreground',
              density === 'comfortable' && 'py-3',
            )}
            style={{ paddingLeft: level === 1 ? '12px' : undefined }}
            aria-current={active ? 'page' : undefined}
          >
            <item.icon className="h-5 w-5 flex-shrink-0" aria-hidden="true" />
            {!sidebarCollapsed && !isMobile && (
              <>
                <span className="flex-1 truncate">{item.label}</span>
                {item.badge && (
                  <Badge variant={item.badgeVariant || 'default'} size="sm" className="flex-shrink-0">
                    {item.badge}
                  </Badge>
                )}
                {item.featured && (
                  <span className="flex-shrink-0" aria-hidden="true">
                    <span className="relative flex h-2 w-2">
                      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-primary opacity-75" />
                      <span className="relative inline-flex rounded-full h-2 w-2 bg-primary" />
                    </span>
                  </span>
                )}
                {hasSubTabs && (
                  <ChevronRight className={cn(
                    'h-4 w-4 flex-shrink-0 transition-transform',
                    active && 'rotate-90',
                  )} aria-hidden="true" />
                )}
              </>
            )}
          </NavLink>
        )}
      </Tooltip>

      {!sidebarCollapsed && !isMobile && hasSubTabs && active && renderSubTabs && (
        <div className="mt-1 space-y-1 pl-8 border-l border-border/50 animate-in fade-in slide-in-from-top-2 duration-fast">
          {subTabs.map((subId) => (
            <Tooltip key={subId} content={sidebarCollapsed ? getSubTabLabel(subId) : ''} side="right" delayDuration={200}>
              <NavLink
                to={`${item.path}/${subId}`}
                onClick={onSubTabClick}
                className={cn(
                  'w-full flex items-center gap-3 rounded-lg px-2.5 py-1.5',
                  'text-xs font-medium transition-colors',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background',
                  isSubTabActive(subId) ? 'bg-primary/10 text-primary' : 'text-muted-foreground hover:bg-accent hover:text-foreground',
                )}
                aria-current={isSubTabActive(subId) ? 'page' : undefined}
              >
                <span className="flex-1 truncate">{getSubTabLabel(subId)}</span>
                {isSubTabActive(subId) && (
                  <span className="flex-shrink-0 h-1.5 w-1.5 rounded-full bg-primary" aria-hidden="true" />
                )}
              </NavLink>
            </Tooltip>
          ))}
        </div>
      )}
    </div>
  );
});

NavItem.displayName = 'NavItem';

// Memoized Category component
interface CategoryProps {
  category: typeof NAV_CATEGORIES[0];
  sidebarCollapsed: boolean;
  isMobile: boolean;
  density: 'compact' | 'comfortable';
  onNavClick: (parentId?: string) => void;
  onSubTabClick: () => void;
  getSubTabs: (parentId: string) => string[];
  getSubTabLabel: (subId: string) => string;
  isActive: (path: string) => boolean;
  isSubTabActive: (parentId: string, subId: string) => boolean;
}

const Category = memo(function Category({
  category,
  sidebarCollapsed,
  isMobile,
  density,
  onNavClick,
  onSubTabClick,
  getSubTabs,
  getSubTabLabel,
  isActive,
  isSubTabActive,
}: CategoryProps) {
  return (
    <div key={category.key} className="space-y-1">
      {!sidebarCollapsed && !isMobile && (
        <h3 className="px-3 py-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground animate-in fade-in duration-fast">
          {category.label}
        </h3>
      )}
      {category.items.map((item) => {
        const active = isActive(item.path);
        const subTabs = getSubTabs(item.id);
        const hasSubTabs = subTabs.length > 0;
        const shouldRenderSubTabs = hasSubTabs && active && !sidebarCollapsed && !isMobile;

        return (
          <NavItem
            key={item.id}
            item={item}
            active={active}
            hasSubTabs={hasSubTabs}
            subTabs={subTabs}
            sidebarCollapsed={sidebarCollapsed}
            isMobile={isMobile}
            density={density}
            onClick={onNavClick}
            onSubTabClick={onSubTabClick}
            renderSubTabs={shouldRenderSubTabs}
            getSubTabLabel={getSubTabLabel}
            isSubTabActive={(subId) => isSubTabActive(item.id, subId)}
          />
        );
      })}
    </div>
  );
});

Category.displayName = 'Category';

export function Sidebar({ isMobile = false, onClose }: SidebarProps) {
  const location = useLocation();
  const {
    sidebarCollapsed,
    setSidebarCollapsed,
    density,
    wsStatus,
    wsLatency,
  } = useAppStore();

  const isActive = useCallback((path: string) => {
    return location.pathname === path || (path !== '/' && location.pathname.startsWith(path + '/'));
  }, [location.pathname]);

  const getSubTabs = useCallback((parentId: string): string[] => {
    return SUB_TAB_MAP[parentId] || [];
  }, []);

  const getSubTabLabel = useCallback((subId: string) => {
    return SUB_TAB_LABELS[subId] || subId;
  }, []);

  const isSubTabActive = useCallback((parentId: string, subId: string) => {
    const fullPath = `/${parentId}/${subId}`.replace('//', '/');
    return isActive(fullPath);
  }, [isActive]);

  const handleNavClick = useCallback((_parentId?: string) => {
    if (isMobile && onClose) onClose();
  }, [isMobile, onClose]);

  const handleSubTabClick = useCallback(() => {
    if (isMobile && onClose) onClose();
  }, [isMobile, onClose]);

  if (isMobile) {
    return (
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-[var(--z-modal)] w-72 bg-background border-r border-border',
          'transform transition-transform duration-base ease-out',
          onClose ? 'translate-x-0' : '-translate-x-full',
        )}
        role="navigation"
        aria-label="Main navigation"
      >
        <div className="flex h-full flex-col">
          {/* Header */}
          <div className="flex h-16 items-center justify-between border-b border-border px-4">
            <span className="font-semibold text-lg truncate">StockPulse Pro</span>
            <Button
              variant="ghost"
              size="icon"
              onClick={onClose}
              aria-label="Close sidebar"
              className="lg:hidden"
            >
              <ChevronLeft className="h-5 w-5" />
            </Button>
          </div>

          {/* Navigation */}
          <nav className="flex-1 overflow-y-auto p-3 space-y-1" role="list">
            {NAV_CATEGORIES.map((category) => (
              <Category
                key={category.key}
                category={category}
                sidebarCollapsed={false}
                isMobile={true}
                density={density}
                onNavClick={handleNavClick}
                onSubTabClick={handleSubTabClick}
                getSubTabs={getSubTabs}
                getSubTabLabel={getSubTabLabel}
                isActive={isActive}
                isSubTabActive={isSubTabActive}
              />
            ))}
          </nav>

          {/* Footer */}
          <div className="border-t border-border p-3 space-y-2">
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              <span className={cn(
                'h-2 w-2 rounded-full',
                wsStatus === 'connected' && 'bg-bullish',
                wsStatus === 'connecting' && 'bg-warning animate-pulse',
                wsStatus === 'disconnected' && 'bg-muted-foreground',
                wsStatus === 'error' && 'bg-destructive',
              )} aria-hidden="true" />
              <span>{wsStatus === 'connected' ? `WS: ${wsLatency}ms` : `WS: ${wsStatus}`}</span>
            </div>
            <Button variant="outline" className="w-full justify-start gap-2" size="sm">
              <Settings className="h-4 w-4" />
              Settings
            </Button>
          </div>
        </div>
      </aside>
    );
  }

  return (
    <aside
      className={cn(
        'fixed inset-y-0 left-0 z-[var(--z-sticky)] bg-background border-r border-border',
        'flex flex-col transition-all duration-base ease-out',
        sidebarCollapsed ? 'w-16' : 'w-64',
      )}
      role="navigation"
      aria-label="Main navigation"
    >
      <div className="flex h-full flex-col">
        {/* Header */}
        <div className={cn(
          'flex h-16 items-center justify-between border-b border-border px-4',
          collapseTransitions,
        )}>
          {!sidebarCollapsed && (
            <span className="font-semibold text-lg truncate animate-in fade-in slide-in-from-left-2 duration-fast">
              StockPulse Pro
            </span>
          )}
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
            aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className={cn('flex-shrink-0', collapseTransitions)}
          >
            {sidebarCollapsed ? (
              <ChevronRight className="h-5 w-5" />
            ) : (
              <ChevronLeft className="h-5 w-5" />
            )}
          </Button>
        </div>

        {/* Navigation */}
        <nav className="flex-1 overflow-y-auto p-3 space-y-1" role="list">
          {NAV_CATEGORIES.map((category) => (
            <Category
              key={category.key}
              category={category}
              sidebarCollapsed={sidebarCollapsed}
              isMobile={false}
              density={density}
              onNavClick={handleNavClick}
              onSubTabClick={handleSubTabClick}
              getSubTabs={getSubTabs}
              getSubTabLabel={getSubTabLabel}
              isActive={isActive}
              isSubTabActive={isSubTabActive}
            />
          ))}
        </nav>

        {/* Footer */}
        <div className={cn(
          'border-t border-border p-3 space-y-2',
          collapseTransitions,
        )}>
          {!sidebarCollapsed ? (
            <>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <span className={cn(
                  'h-2 w-2 rounded-full',
                  wsStatus === 'connected' && 'bg-bullish',
                  wsStatus === 'connecting' && 'bg-warning animate-pulse',
                  wsStatus === 'disconnected' && 'bg-muted-foreground',
                  wsStatus === 'error' && 'bg-destructive',
                )} aria-hidden="true" />
                <span>{wsStatus === 'connected' ? `WS: ${wsLatency}ms` : `WS: ${wsStatus}`}</span>
              </div>
              <Button variant="outline" className="w-full justify-start gap-2" size="sm">
                <Settings className="h-4 w-4" />
                Settings
              </Button>
            </>
          ) : (
            <Tooltip content="Settings" side="right">
              <Button variant="ghost" size="icon" className="mx-auto">
                <Settings className="h-5 w-5" />
              </Button>
            </Tooltip>
          )}
        </div>
      </div>
    </aside>
  );
}