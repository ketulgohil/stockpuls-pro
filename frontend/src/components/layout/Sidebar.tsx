
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { ChevronLeft, ChevronRight, Settings } from 'lucide-react';
import { cn } from '@/components/ui/cn';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Tooltip } from '@/components/ui/tooltip';
import { NAV_CATEGORIES, NAV_ITEMS } from '@/config/navigation';
import { SUB_TAB_MAP, SUB_TAB_LABELS } from '@/config/sub-tabs';
import { useAppStore } from '@/stores/useAppStore';
import { memo, useCallback } from 'react';

interface SidebarProps {
  isMobile?: boolean;
  collapsed?: boolean;
  onToggle?: () => void;
  onClose?: () => void;
  onOpenSettings?: () => void;
}

const collapseTransitions = 'transition-[width,padding,margin] duration-base ease-out';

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

  const containerClasses = cn(
    'relative w-full flex items-center transition-all duration-base',
    sidebarCollapsed && !isMobile
      ? 'justify-center h-10 w-10 mx-auto rounded-xl'
      : 'gap-3 rounded-lg px-3 py-2.5',
    isMobile && 'min-h-[44px]',
    'text-sm font-medium',
    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background',
    active ? 'bg-primary/15 text-primary' : 'text-muted-foreground hover:bg-accent hover:text-foreground',
    !sidebarCollapsed && density === 'comfortable' && 'py-3',
  );

  return (
    <div key={item.id} className="w-full">
      <Tooltip content={tooltipContent} side="right" delayDuration={200}>
        {hasSubTabs ? (
          <div
            onClick={handleClick}
            className={containerClasses}
            style={{ paddingLeft: !sidebarCollapsed && level === 1 ? '12px' : undefined }}
            role="button"
            tabIndex={0}
            aria-current={active ? 'page' : undefined}
            aria-expanded={active && !sidebarCollapsed && !isMobile}
          >
            <item.icon className="h-5 w-5 flex-shrink-0" aria-hidden="true" />
            {(!sidebarCollapsed || isMobile) && (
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
            className={containerClasses}
            style={{ paddingLeft: !sidebarCollapsed && level === 1 ? '12px' : undefined }}
            aria-current={active ? 'page' : undefined}
          >
            <item.icon className="h-5 w-5 flex-shrink-0" aria-hidden="true" />
            {(!sidebarCollapsed || isMobile) && (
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
    <div key={category.key} className="space-y-1 py-1">
      {!sidebarCollapsed && !isMobile && (
        <h3 className="px-3 py-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground animate-in fade-in duration-fast">
          {category.label}
        </h3>
      )}
      {sidebarCollapsed && !isMobile && (
        <div className="px-3 py-1">
          <div className="h-px bg-border/40 w-full" />
        </div>
      )}
      <div className="space-y-1">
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
    </div>
  );
});

Category.displayName = 'Category';

export function Sidebar({ isMobile = false, collapsed, onToggle, onClose, onOpenSettings }: SidebarProps) {
  const location = useLocation();
  const {
    sidebarCollapsed: storedCollapse,
    setSidebarCollapsed,
    density,
  } = useAppStore();
  const sidebarCollapsed = collapsed ?? storedCollapse;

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

  const navigate = useNavigate();

  const handleNavClick = useCallback((parentId?: string) => {
    if (isMobile && onClose) onClose();
    if (!parentId) return;
    const item = NAV_ITEMS.find((i) => i.id === parentId);
    if (item) navigate(item.path);
  }, [isMobile, onClose, navigate]);

  const handleSubTabClick = useCallback(() => {
    if (isMobile && onClose) onClose();
  }, [isMobile, onClose]);
  if (isMobile) {
    return (
      <aside
        className="h-full w-full border-r border-border bg-background"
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
            <Button
              variant="outline"
              className="w-full justify-start gap-2 min-h-[44px]"
              size="md"
              onClick={() => {
                onClose?.();
                onOpenSettings?.();
              }}
            >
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
        'fixed inset-y-0 left-0 z-[calc(var(--z-sticky)+1)] bg-background border-r border-border',
        'flex flex-col transition-[width] duration-base ease-out',
        sidebarCollapsed ? 'w-14' : 'w-64',
      )}
      role="navigation"
      aria-label="Main navigation"
    >
      <div className="flex h-full flex-col">
        {/* Header */}
        <div className={cn(
          'flex h-16 items-center border-b border-border',
          sidebarCollapsed ? 'justify-center px-0' : 'justify-between px-4',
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
            onClick={onToggle ?? (() => setSidebarCollapsed(!sidebarCollapsed))}
            aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className={cn('flex-shrink-0 h-10 w-10', sidebarCollapsed && 'mx-auto', collapseTransitions)}
          >
            {sidebarCollapsed ? (
              <ChevronRight className="h-5 w-5" />
            ) : (
              <ChevronLeft className="h-5 w-5" />
            )}
          </Button>
        </div>

        {/* Navigation */}
        <nav className={cn('flex-1 overflow-y-auto space-y-1', sidebarCollapsed ? 'p-1' : 'p-3')} role="list">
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
          sidebarCollapsed && 'px-0',
          collapseTransitions,
        )}>
          {!sidebarCollapsed ? (
            <Button variant="outline" className="w-full justify-start gap-2" size="sm" onClick={onOpenSettings}>
              <Settings className="h-4 w-4" />
              Settings
            </Button>
          ) : (
            <Tooltip content="Settings" side="right">
              <Button
                variant="ghost"
                size="icon"
                className="mx-auto h-10 w-10 flex items-center justify-center rounded-xl hover:bg-primary/10 transition-colors"
                onClick={onOpenSettings}
                aria-label="Settings"
              >
                <Settings className="h-5 w-5" />
              </Button>
            </Tooltip>
          )}
        </div>
      </div>
    </aside>
  );
}
