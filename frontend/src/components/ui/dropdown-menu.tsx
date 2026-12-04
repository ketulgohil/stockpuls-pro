
import * as React from 'react';
import * as ReactDOM from 'react-dom';
import { cn } from './cn';
import { Check } from 'lucide-react';

interface DropdownMenuContextValue {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  triggerRef: React.RefObject<HTMLElement | null>;
  contentRef: React.RefObject<HTMLDivElement | null>;
  itemsRef: React.RefObject<HTMLDivElement | null>;
}

const DropdownMenuContext = React.createContext<DropdownMenuContextValue | null>(null);

function useDropdownMenuContext() {
  const context = React.useContext(DropdownMenuContext);
  if (!context) {
    throw new Error('DropdownMenu components must be used within DropdownMenu');
  }
  return context;
}

export interface DropdownMenuProps {
  children: React.ReactNode;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  defaultOpen?: boolean;
  modal?: boolean;
}

export function DropdownMenu({
  children,
  open: controlledOpen,
  onOpenChange,
  defaultOpen = false,
  modal = true,
}: DropdownMenuProps) {
  const [uncontrolledOpen, setUncontrolledOpen] = React.useState(defaultOpen);
  const isControlled = controlledOpen !== undefined;
  const open = isControlled ? controlledOpen : uncontrolledOpen;

  const triggerRef = React.useRef<HTMLElement>(null);
  const contentRef = React.useRef<HTMLDivElement>(null);
  const itemsRef = React.useRef<HTMLDivElement>(null);
  const focusableItemsRef = React.useRef<HTMLButtonElement[]>([]);
  const activeIndexRef = React.useRef(-1);

  const setOpen = React.useCallback(
    (value: boolean) => {
      if (!isControlled) {
        setUncontrolledOpen(value);
      }
      onOpenChange?.(value);
    },
    [isControlled, onOpenChange],
  );

  const updateFocusableItems = React.useCallback(() => {
    if (itemsRef.current) {
      focusableItemsRef.current = Array.from(
        itemsRef.current.querySelectorAll<HTMLButtonElement>(
          '[role="menuitem"]:not([disabled]), [role="menuitemcheckbox"]:not([disabled]), [role="menuitemradio"]:not([disabled])',
        ),
      );
    }
  }, []);

  React.useEffect(() => {
    updateFocusableItems();
  }, [updateFocusableItems]);

  const handleKeyDown = React.useCallback(
    (e: React.KeyboardEvent) => {
      const items = focusableItemsRef.current;
      if (items.length === 0) return;

      let nextIndex = activeIndexRef.current;

      switch (e.key) {
        case 'ArrowDown':
          e.preventDefault();
          nextIndex = (activeIndexRef.current + 1) % items.length;
          break;
        case 'ArrowUp':
          e.preventDefault();
          nextIndex = (activeIndexRef.current - 1 + items.length) % items.length;
          break;
        case 'Home':
          e.preventDefault();
          nextIndex = 0;
          break;
        case 'End':
          e.preventDefault();
          nextIndex = items.length - 1;
          break;
        case 'Escape':
        case 'Tab':
          setOpen(false);
          triggerRef.current?.focus();
          return;
        case 'Enter':
        case ' ':
          if (activeIndexRef.current >= 0) {
            e.preventDefault();
            items[activeIndexRef.current]?.click();
          }
          return;
        default:
          return;
      }

      activeIndexRef.current = nextIndex;
      items[nextIndex]?.focus();
    },
    [setOpen],
  );

  const handleClickOutside = React.useCallback(
    (e: MouseEvent) => {
      if (
        contentRef.current &&
        !contentRef.current.contains(e.target as Node) &&
        triggerRef.current &&
        !triggerRef.current.contains(e.target as Node)
      ) {
        setOpen(false);
      }
    },
    [setOpen],
  );

  React.useEffect(() => {
    if (open) {
      updateFocusableItems();
      activeIndexRef.current = -1;
      const handleKeyDownWrapper = (e: Event) => handleKeyDown(e as unknown as React.KeyboardEvent);
      const handleClickOutsideWrapper = (e: MouseEvent) => handleClickOutside(e);
      document.addEventListener('keydown', handleKeyDownWrapper);
      document.addEventListener('mousedown', handleClickOutsideWrapper);
      if (modal) {
        document.body.style.overflow = 'hidden';
      }
      return () => {
        document.removeEventListener('keydown', handleKeyDownWrapper);
        document.removeEventListener('mousedown', handleClickOutsideWrapper);
        document.body.style.overflow = '';
      };
    }
  }, [open, handleKeyDown, handleClickOutside, modal, updateFocusableItems]);

  const contextValue = React.useMemo(
    () => ({
      open,
      onOpenChange: setOpen,
      triggerRef,
      contentRef,
      itemsRef,
    }),
    [open, setOpen],
  );

  return (
    <DropdownMenuContext.Provider value={contextValue}>
      {children}
    </DropdownMenuContext.Provider>
  );
}

export interface DropdownMenuTriggerProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  children: React.ReactNode;
  asChild?: boolean;
}

export const DropdownMenuTrigger = React.forwardRef<
  HTMLSpanElement,
  DropdownMenuTriggerProps
>(({ className, children, ...props }, ref) => {
  const { open, onOpenChange, triggerRef } = useDropdownMenuContext();

  const handleClick = () => {
    onOpenChange(!open);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      onOpenChange(!open);
    }
  };

  return (
    <span
      ref={(el) => {
        triggerRef.current = el;
        if (ref) {
          if (typeof ref === 'function') ref(el);
          else ref.current = el;
        }
      }}
      role="button"
      tabIndex={0}
      aria-haspopup="menu"
      aria-expanded={open}
      className={cn(
        'inline-flex items-center gap-2',
        className,
      )}
      onClick={handleClick}
      onKeyDown={handleKeyDown}
      {...props}
    >
      {children}
    </span>
  );
});

DropdownMenuTrigger.displayName = 'DropdownMenuTrigger';

export interface DropdownMenuContentProps
  extends React.HTMLAttributes<HTMLDivElement> {
  align?: 'start' | 'center' | 'end';
  sideOffset?: number;
}

export const DropdownMenuContent = React.forwardRef<
  HTMLDivElement,
  DropdownMenuContentProps
>(({ className, children, align = 'start', sideOffset = 4, style, ...props }, ref) => {
  const { open, contentRef, triggerRef } = useDropdownMenuContext();

  const updatePosition = React.useCallback(() => {
    if (!contentRef.current || !triggerRef.current) return;

    const triggerRect = triggerRef.current.getBoundingClientRect();
    const contentRect = contentRef.current.getBoundingClientRect();
    const viewportWidth = window.innerWidth;
    const viewportHeight = window.innerHeight;

    let top = triggerRect.bottom + sideOffset;
    let left = triggerRect.left;

    if (align === 'end') {
      left = triggerRect.right - contentRect.width;
    } else if (align === 'center') {
      left = triggerRect.left + (triggerRect.width - contentRect.width) / 2;
    }

    // Clamp to viewport
    const margin = 8;
    left = Math.max(margin, Math.min(left, viewportWidth - contentRect.width - margin));
    if (top + contentRect.height > viewportHeight - margin && triggerRect.top - contentRect.height - sideOffset >= margin) {
      top = triggerRect.top - contentRect.height - sideOffset;
    }

    contentRef.current.style.top = `${top}px`;
    contentRef.current.style.left = `${left}px`;
  }, [contentRef, triggerRef, align, sideOffset]);

  React.useLayoutEffect(() => {
    if (open) {
      updatePosition();
      const frame = requestAnimationFrame(updatePosition);
      window.addEventListener('scroll', updatePosition, true);
      window.addEventListener('resize', updatePosition);
      return () => {
        cancelAnimationFrame(frame);
        window.removeEventListener('scroll', updatePosition, true);
        window.removeEventListener('resize', updatePosition);
      };
    }
  }, [open, updatePosition]);

  if (!open) return null;

  const portalContent = (
    <div
      ref={(el) => {
        contentRef.current = el;
        if (ref) {
          if (typeof ref === 'function') ref(el);
          else ref.current = el;
        }
      }}
      role="menu"
      className={cn(
        'fixed z-[var(--z-popover)] min-w-[8rem] origin-top-right rounded-md bg-background border border-border shadow-4 p-1 animate-scale-in',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2',
        className,
      )}
      style={{ top: 0, left: 0, ...style }}
      tabIndex={-1}
      {...props}
    >
      <div className="flex flex-col gap-1">
        {children}
      </div>
    </div>
  );

  return ReactDOM.createPortal(portalContent, document.body);
});

DropdownMenuContent.displayName = 'DropdownMenuContent';

export interface DropdownMenuItemProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  inset?: boolean;
  shortcut?: string;
}

export const DropdownMenuItem = React.forwardRef<
  HTMLButtonElement,
  DropdownMenuItemProps
>(({ className, inset, shortcut, children, onClick, disabled, ...props }, ref) => {
  const { onOpenChange } = useDropdownMenuContext();

  const handleClick = (e: React.MouseEvent<HTMLButtonElement>) => {
    if (!disabled) {
      onClick?.(e);
      onOpenChange(false);
    }
  };

  return (
    <button
      ref={ref}
      role="menuitem"
      tabIndex={-1}
      disabled={disabled}
      className={cn(
        'relative flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-sm text-foreground outline-none transition-colors',
        'focus:bg-accent focus:text-on-accent',
        'data-[disabled]:pointer-events-none data-[disabled]:opacity-50',
        inset && 'pl-8',
        className,
      )}
      onClick={handleClick}
      data-disabled={disabled}
      {...props}
    >
      {children}
      {shortcut && (
        <span className="ml-auto text-xs text-muted-foreground">{shortcut}</span>
      )}
    </button>
  );
});

DropdownMenuItem.displayName = 'DropdownMenuItem';

export interface DropdownMenuCheckboxItemProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  checked?: boolean;
  inset?: boolean;
}

export const DropdownMenuCheckboxItem = React.forwardRef<
  HTMLButtonElement,
  DropdownMenuCheckboxItemProps
>(({ className, checked, inset, children, onClick, disabled, ...props }, ref) => {
  const { onOpenChange } = useDropdownMenuContext();

  const handleClick = (e: React.MouseEvent<HTMLButtonElement>) => {
    if (!disabled) {
      onClick?.(e);
      onOpenChange(false);
    }
  };

  return (
    <button
      ref={ref}
      role="menuitemcheckbox"
      aria-checked={checked}
      tabIndex={-1}
      disabled={disabled}
      className={cn(
        'relative flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-sm text-foreground outline-none transition-colors',
        'focus:bg-accent focus:text-on-accent',
        'data-[disabled]:pointer-events-none data-[disabled]:opacity-50',
        inset && 'pl-8',
        className,
      )}
      onClick={handleClick}
      {...props}
    >
      <span className="flex h-4 w-4 items-center justify-center">
        {checked && <Check className="h-3 w-3" />}
      </span>
      {children}
    </button>
  );
});

DropdownMenuCheckboxItem.displayName = 'DropdownMenuCheckboxItem';

export interface DropdownMenuRadioItemProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  checked?: boolean;
  inset?: boolean;
}

export const DropdownMenuRadioItem = React.forwardRef<
  HTMLButtonElement,
  DropdownMenuRadioItemProps
>(({ className, checked, inset, children, onClick, disabled, ...props }, ref) => {
  const { onOpenChange } = useDropdownMenuContext();

  const handleClick = (e: React.MouseEvent<HTMLButtonElement>) => {
    if (!disabled) {
      onClick?.(e);
      onOpenChange(false);
    }
  };

  return (
    <button
      ref={ref}
      role="menuitemradio"
      aria-checked={checked}
      tabIndex={-1}
      disabled={disabled}
      className={cn(
        'relative flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-sm text-foreground outline-none transition-colors',
        'focus:bg-accent focus:text-on-accent',
        'data-[disabled]:pointer-events-none data-[disabled]:opacity-50',
        inset && 'pl-8',
        className,
      )}
      onClick={handleClick}
      {...props}
    >
      <span className="flex h-4 w-4 items-center justify-center">
        {checked && <span className="h-2 w-2 rounded-full bg-current" />}
      </span>
      {children}
    </button>
  );
});

DropdownMenuRadioItem.displayName = 'DropdownMenuRadioItem';

export interface DropdownMenuSeparatorProps
  extends React.HTMLAttributes<HTMLDivElement> {}

export const DropdownMenuSeparator = React.forwardRef<
  HTMLDivElement,
  DropdownMenuSeparatorProps
>(({ className, ...props }, ref) => (
  <div
    ref={ref}
    role="separator"
    className={cn('-mx-1 my-1 h-px bg-border', className)}
    {...props}
  />
));

DropdownMenuSeparator.displayName = 'DropdownMenuSeparator';

export interface DropdownMenuLabelProps
  extends React.HTMLAttributes<HTMLDivElement> {
  inset?: boolean;
}

export const DropdownMenuLabel = React.forwardRef<
  HTMLDivElement,
  DropdownMenuLabelProps
>(({ className, inset, children, ...props }, ref) => (
  <div
    ref={ref}
    className={cn(
      'px-2 py-1.5 text-xs font-semibold text-muted-foreground',
      inset && 'pl-8',
      className,
    )}
    {...props}
  >
    {children}
  </div>
));

DropdownMenuLabel.displayName = 'DropdownMenuLabel';

export interface DropdownMenuShortcutProps
  extends React.HTMLAttributes<HTMLSpanElement> {}

export const DropdownMenuShortcut = React.forwardRef<
  HTMLSpanElement,
  DropdownMenuShortcutProps
>(({ className, ...props }, ref) => (
  <span
    ref={ref}
    className={cn('ml-auto text-xs tracking-widest text-muted-foreground', className)}
    {...props}
  />
));

DropdownMenuShortcut.displayName = 'DropdownMenuShortcut';