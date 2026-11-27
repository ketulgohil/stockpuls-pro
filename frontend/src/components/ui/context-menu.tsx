'use client';

import * as React from 'react';
import * as ReactDOM from 'react-dom';
import { cn } from './cn';
import { Check } from 'lucide-react';

interface ContextMenuContextValue {
  open: boolean;
  onOpenChange: (open: boolean, position?: { x: number; y: number }) => void;
  triggerRef: React.RefObject<HTMLElement | null>;
  contentRef: React.RefObject<HTMLDivElement | null>;
  itemsRef: React.RefObject<HTMLDivElement | null>;
  mousePosition: { x: number; y: number } | null;
}

const ContextMenuContext = React.createContext<ContextMenuContextValue | null>(null);

function useContextMenuContext() {
  const context = React.useContext(ContextMenuContext);
  if (!context) {
    throw new Error('ContextMenu components must be used within ContextMenu');
  }
  return context;
}

export interface ContextMenuProps {
  children: React.ReactNode;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  defaultOpen?: boolean;
  modal?: boolean;
}

export function ContextMenu({
  children,
  open: controlledOpen,
  onOpenChange,
  defaultOpen = false,
  modal = true,
}: ContextMenuProps) {
  const [uncontrolledOpen, setUncontrolledOpen] = React.useState(defaultOpen);
  const isControlled = controlledOpen !== undefined;
  const open = isControlled ? controlledOpen : uncontrolledOpen;

  const triggerRef = React.useRef<HTMLElement>(null);
  const contentRef = React.useRef<HTMLDivElement>(null);
  const itemsRef = React.useRef<HTMLDivElement>(null);
  const focusableItemsRef = React.useRef<HTMLButtonElement[]>([]);
  const activeIndexRef = React.useRef(-1);
  const [mousePosition, setMousePosition] = React.useState<{ x: number; y: number } | null>(null);

  const setOpen = React.useCallback(
    (value: boolean, position?: { x: number; y: number }) => {
      if (!isControlled) {
        setUncontrolledOpen(value);
      }
      if (position) {
        setMousePosition(position);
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
        !contentRef.current.contains(e.target as Node)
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
      mousePosition,
    }),
    [open, setOpen, mousePosition],
  );

  return (
    <ContextMenuContext.Provider value={contextValue}>
      {children}
    </ContextMenuContext.Provider>
  );
}

export interface ContextMenuTriggerProps
  extends React.HTMLAttributes<HTMLDivElement> {
  children: React.ReactElement;
}

export const ContextMenuTrigger = React.forwardRef<
  HTMLDivElement,
  ContextMenuTriggerProps
>(({ className, children, ...props }, ref) => {
  const { onOpenChange, triggerRef } = useContextMenuContext();

  const handleContextMenu = (e: React.MouseEvent) => {
    e.preventDefault();
    onOpenChange(true, { x: e.clientX, y: e.clientY } as { x: number; y: number });
  };

  const handleClick = () => {
    onOpenChange(false);
  };

  if (!React.isValidElement(children)) {
    return null;
  }

  const childProps = children.props as Record<string, unknown>;
  const clonedChild = React.cloneElement(children as React.ReactElement<Record<string, unknown>>, {
    ref: triggerRef,
    onContextMenu: handleContextMenu,
    onClick: handleClick,
    ...childProps,
  });

  return <div ref={ref} className={className} {...props}>{clonedChild}</div>;
});

ContextMenuTrigger.displayName = 'ContextMenuTrigger';

export interface ContextMenuContentProps
  extends React.HTMLAttributes<HTMLDivElement> {}

export const ContextMenuContent = React.forwardRef<
  HTMLDivElement,
  ContextMenuContentProps
>(({ className, children, ...props }, ref) => {
  const { open, contentRef, mousePosition } = useContextMenuContext();

  React.useEffect(() => {
    if (open && contentRef.current) {
      contentRef.current.focus();
    }
  }, [open, contentRef]);

  if (!open || !mousePosition) return null;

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
      style={{
        position: 'fixed',
        top: mousePosition.y,
        left: mousePosition.x,
        transform: 'translate(0, 0)',
      }}
      className={cn(
        'z-[var(--z-dropdown)] min-w-[12rem] origin-top-left rounded-md bg-background border border-border shadow-4 p-1 animate-scale-in',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2',
        className,
      )}
      tabIndex={-1}
      {...props}
    >
      <div ref={contentRef} className="flex flex-col gap-1">
        {children}
      </div>
    </div>
  );

  return ReactDOM.createPortal(portalContent, document.body);
});

ContextMenuContent.displayName = 'ContextMenuContent';

export interface ContextMenuItemProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  inset?: boolean;
  shortcut?: string;
}

export const ContextMenuItem = React.forwardRef<
  HTMLButtonElement,
  ContextMenuItemProps
>(({ className, inset, shortcut, children, onClick, disabled, ...props }, ref) => {
  const { onOpenChange } = useContextMenuContext();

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

ContextMenuItem.displayName = 'ContextMenuItem';

export interface ContextMenuCheckboxItemProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  checked?: boolean;
  inset?: boolean;
}

export const ContextMenuCheckboxItem = React.forwardRef<
  HTMLButtonElement,
  ContextMenuCheckboxItemProps
>(({ className, checked, inset, children, onClick, disabled, ...props }, ref) => {
  const { onOpenChange } = useContextMenuContext();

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

ContextMenuCheckboxItem.displayName = 'ContextMenuCheckboxItem';

export interface ContextMenuRadioItemProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  checked?: boolean;
  inset?: boolean;
}

export const ContextMenuRadioItem = React.forwardRef<
  HTMLButtonElement,
  ContextMenuRadioItemProps
>(({ className, checked, inset, children, onClick, disabled, ...props }, ref) => {
  const { onOpenChange } = useContextMenuContext();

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

ContextMenuRadioItem.displayName = 'ContextMenuRadioItem';

export interface ContextMenuSeparatorProps
  extends React.HTMLAttributes<HTMLDivElement> {}

export const ContextMenuSeparator = React.forwardRef<
  HTMLDivElement,
  ContextMenuSeparatorProps
>(({ className, ...props }, ref) => (
  <div
    ref={ref}
    role="separator"
    className={cn('-mx-1 my-1 h-px bg-border', className)}
    {...props}
  />
));

ContextMenuSeparator.displayName = 'ContextMenuSeparator';

export interface ContextMenuLabelProps
  extends React.HTMLAttributes<HTMLDivElement> {
  inset?: boolean;
}

export const ContextMenuLabel = React.forwardRef<
  HTMLDivElement,
  ContextMenuLabelProps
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

ContextMenuLabel.displayName = 'ContextMenuLabel';

export interface ContextMenuShortcutProps
  extends React.HTMLAttributes<HTMLSpanElement> {}

export const ContextMenuShortcut = React.forwardRef<
  HTMLSpanElement,
  ContextMenuShortcutProps
>(({ className, ...props }, ref) => (
  <span
    ref={ref}
    className={cn('ml-auto text-xs tracking-widest text-muted-foreground', className)}
    {...props}
  />
));

ContextMenuShortcut.displayName = 'ContextMenuShortcut';