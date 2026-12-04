import * as React from 'react';
import { cn } from './cn';

interface TabsContextValue {
  value: string;
  onValueChange: (value: string) => void;
  orientation: 'horizontal' | 'vertical';
  activationMode: 'auto' | 'manual';
}

const TabsContext = React.createContext<TabsContextValue | null>(null);

function useTabsContext() {
  const context = React.useContext(TabsContext);
  if (!context) {
    throw new Error('Tabs components must be used within Tabs');
  }
  return context;
}

export interface TabsProps {
  value: string;
  onValueChange: (value: string) => void;
  defaultValue?: string;
  orientation?: 'horizontal' | 'vertical';
  activationMode?: 'auto' | 'manual';
  children: React.ReactNode;
  className?: string;
}

export function Tabs({
  value,
  onValueChange,
  orientation = 'horizontal',
  activationMode = 'auto',
  children,
  className,
}: TabsProps) {
  return (
    <TabsContext.Provider
      value={{ value, onValueChange, orientation, activationMode }}
    >
      <div
        className={cn(
          'flex flex-col',
          orientation === 'horizontal' ? 'w-full' : 'flex-row',
          className,
        )}
        data-orientation={orientation}
      >
        {children}
      </div>
    </TabsContext.Provider>
  );
}

export interface TabListProps extends React.HTMLAttributes<HTMLDivElement> {}

export const TabList = React.forwardRef<HTMLDivElement, TabListProps>(
  ({ className, children, ...props }, ref) => {
    const { orientation, activationMode } = useTabsContext();

    const handleKeyDown = (e: React.KeyboardEvent) => {
      const tabs = Array.from(
        e.currentTarget.querySelectorAll<HTMLButtonElement>(
          '[role="tab"]:not(:disabled)',
        ),
      );
      const currentIndex = tabs.findIndex((tab) => tab === document.activeElement);
      let nextIndex = currentIndex;

      const isHorizontal = orientation === 'horizontal';
      const isRTL = document.dir === 'rtl';

      switch (e.key) {
        case isHorizontal ? (isRTL ? 'ArrowLeft' : 'ArrowRight') : 'ArrowDown':
          e.preventDefault();
          nextIndex = (currentIndex + 1) % tabs.length;
          break;
        case isHorizontal ? (isRTL ? 'ArrowRight' : 'ArrowLeft') : 'ArrowUp':
          e.preventDefault();
          nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
          break;
        case 'Home':
          e.preventDefault();
          nextIndex = 0;
          break;
        case 'End':
          e.preventDefault();
          nextIndex = tabs.length - 1;
          break;
        default:
          return;
      }

      tabs[nextIndex]?.focus();
      if (activationMode === 'auto') {
        tabs[nextIndex]?.click();
      }
    };

    return (
      <div
        ref={ref}
        role="tablist"
        aria-orientation={orientation}
        className={cn(
          'inline-flex items-center gap-1 bg-muted p-1 rounded-md',
          orientation === 'horizontal' ? 'w-fit' : 'flex-col',
          className,
        )}
        onKeyDown={handleKeyDown}
        {...props}
      >
        {children}
      </div>
    );
  },
);

TabList.displayName = 'TabList';

export interface TabTriggerProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  value: string;
  disabled?: boolean;
}

export const TabTrigger = React.forwardRef<HTMLButtonElement, TabTriggerProps>(
  ({ className, value, disabled, children, ...props }, ref) => {
    const { value: activeValue, onValueChange, orientation } =
      useTabsContext();

    const isActive = activeValue === value;

    const handleClick = () => {
      if (!disabled) {
        onValueChange(value);
      }
    };

    const handleKeyDown = (e: React.KeyboardEvent) => {
      if ((e.key === 'Enter' || e.key === ' ') && !disabled) {
        e.preventDefault();
        onValueChange(value);
      }
    };

    return (
      <button
        ref={ref}
        role="tab"
        id={`tab-${value}`}
        aria-selected={isActive}
        aria-controls={`panel-${value}`}
        tabIndex={isActive ? 0 : -1}
        disabled={disabled}
        className={cn(
          'relative inline-flex items-center justify-center font-medium text-sm transition-[color,background-color,box-shadow] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:pointer-events-none disabled:opacity-50',
          isActive
            ? 'bg-background text-foreground shadow-1'
            : 'text-muted-foreground hover:text-foreground',
          orientation === 'horizontal' ? 'px-4 py-2' : 'px-4 py-2 w-full text-left',
          className,
        )}
        onClick={handleClick}
        onKeyDown={handleKeyDown}
        data-state={isActive ? 'active' : 'inactive'}
        data-orientation={orientation}
        {...props}
      >
        {children}
      </button>
    );
  },
);

TabTrigger.displayName = 'TabTrigger';

export interface TabContentProps
  extends React.HTMLAttributes<HTMLDivElement> {
  value: string;
  forceMount?: boolean;
}

export const TabContent = React.forwardRef<HTMLDivElement, TabContentProps>(
  ({ className, value, forceMount, children, ...props }, ref) => {
    const { value: activeValue } = useTabsContext();
    const isActive = activeValue === value;

    if (!forceMount && !isActive) {
      return null;
    }

    return (
      <div
        ref={ref}
        role="tabpanel"
        id={`panel-${value}`}
        aria-labelledby={`tab-${value}`}
        hidden={!isActive}
        className={cn(
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2',
          className,
        )}
        tabIndex={0}
        {...props}
      >
        {isActive && children}
      </div>
    );
  },
);

TabContent.displayName = 'TabContent';