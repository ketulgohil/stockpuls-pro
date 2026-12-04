
import * as React from 'react';
import * as ReactDOM from 'react-dom';
import { cn } from './cn';

export interface TooltipProps {
  content: React.ReactNode;
  children: React.ReactElement;
  side?: 'top' | 'bottom' | 'left' | 'right';
  align?: 'start' | 'center' | 'end';
  delayDuration?: number;
  skipDelayDuration?: number;
}

interface TooltipState {
  isOpen: boolean;
  arrowX: number;
  arrowY: number;
}

const SIDE_OFFSET = 8;
const ALIGN_OFFSET = 4;

export function Tooltip({
  content,
  children,
  side = 'top',
  align = 'center',
  delayDuration = 200,
  skipDelayDuration = 100,
}: TooltipProps) {
  const [state, setState] = React.useState<TooltipState>({
    isOpen: false,
    arrowX: 0,
    arrowY: 0,
  });
  const triggerRef = React.useRef<HTMLElement | null>(null);
  const tooltipRef = React.useRef<HTMLDivElement | null>(null);
  const timeoutRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  const hideTimeoutRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  const updatePosition = React.useCallback(() => {
    if (!triggerRef.current || !tooltipRef.current) return;

    const triggerRect = triggerRef.current.getBoundingClientRect();
    const tooltipRect = tooltipRef.current.getBoundingClientRect();
    const viewportWidth = window.innerWidth;
    const viewportHeight = window.innerHeight;

    let top = 0;
    let left = 0;
    let arrowX = 0;
    let arrowY = 0;

    switch (side) {
      case 'top':
        top = triggerRect.top - tooltipRect.height - SIDE_OFFSET;
        left = triggerRect.left + (triggerRect.width - tooltipRect.width) / 2;
        arrowX = tooltipRect.width / 2;
        arrowY = tooltipRect.height;
        break;
      case 'bottom':
        top = triggerRect.bottom + SIDE_OFFSET;
        left = triggerRect.left + (triggerRect.width - tooltipRect.width) / 2;
        arrowX = tooltipRect.width / 2;
        arrowY = 0;
        break;
      case 'left':
        top = triggerRect.top + (triggerRect.height - tooltipRect.height) / 2;
        left = triggerRect.left - tooltipRect.width - SIDE_OFFSET;
        arrowX = tooltipRect.width;
        arrowY = tooltipRect.height / 2;
        break;
      case 'right':
        top = triggerRect.top + (triggerRect.height - tooltipRect.height) / 2;
        left = triggerRect.right + SIDE_OFFSET;
        arrowX = 0;
        arrowY = tooltipRect.height / 2;
        break;
    }

    // Apply align adjustments
    if (align === 'start') {
      if (side === 'top' || side === 'bottom') {
        left = triggerRect.left;
        arrowX = triggerRect.width / 2;
      } else {
        top = triggerRect.top;
        arrowY = triggerRect.height / 2;
      }
    } else if (align === 'end') {
      if (side === 'top' || side === 'bottom') {
        left = triggerRect.right - tooltipRect.width;
        arrowX = tooltipRect.width - triggerRect.width / 2;
      } else {
        top = triggerRect.bottom - tooltipRect.height;
        arrowY = tooltipRect.height - triggerRect.height / 2;
      }
    }

    // Keep in viewport
    left = Math.max(ALIGN_OFFSET, Math.min(left, viewportWidth - tooltipRect.width - ALIGN_OFFSET));
    top = Math.max(ALIGN_OFFSET, Math.min(top, viewportHeight - tooltipRect.height - ALIGN_OFFSET));

    setState((prev) => ({ ...prev, arrowX, arrowY }));

    tooltipRef.current.style.top = `${top}px`;
    tooltipRef.current.style.left = `${left}px`;
  }, [side, align]);

  const show = React.useCallback(() => {
    if (timeoutRef.current) clearTimeout(timeoutRef.current);
    if (hideTimeoutRef.current) clearTimeout(hideTimeoutRef.current);

    timeoutRef.current = setTimeout(() => {
      setState((prev) => ({ ...prev, isOpen: true }));
      requestAnimationFrame(updatePosition);
    }, delayDuration);
  }, [delayDuration, updatePosition]);

  const hide = React.useCallback(() => {
    if (timeoutRef.current) clearTimeout(timeoutRef.current);
    if (hideTimeoutRef.current) clearTimeout(hideTimeoutRef.current);

    hideTimeoutRef.current = setTimeout(() => {
      setState((prev) => ({ ...prev, isOpen: false }));
    }, skipDelayDuration);
  }, [skipDelayDuration]);

  const handleKeyDown = React.useCallback(
    (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        hide();
      }
    },
    [hide],
  );

  React.useEffect(() => {
    if (state.isOpen) {
      window.addEventListener('scroll', updatePosition);
      window.addEventListener('resize', updatePosition);
      document.addEventListener('keydown', handleKeyDown);
      return () => {
        window.removeEventListener('scroll', updatePosition);
        window.removeEventListener('resize', updatePosition);
        document.removeEventListener('keydown', handleKeyDown);
      };
    }
  }, [state.isOpen, updatePosition, handleKeyDown]);

  const triggerProps = React.useMemo(
    () => ({
      onMouseEnter: show,
      onMouseLeave: hide,
      onFocus: show,
      onBlur: hide,
      onTouchStart: show,
      onTouchEnd: hide,
    }),
    [show, hide],
  );

  const clonedChild = React.isValidElement(children)
    ? (() => {
        const childProps = (children.props ?? {}) as Record<string, unknown>;
        const composed: Record<string, unknown> = {};

        // Run both the caller's handler and the tooltip's own handler instead of
        // letting the child spread silently replace the tooltip behaviour.
        (Object.keys(triggerProps) as Array<keyof typeof triggerProps>).forEach((eventName) => {
          const childHandler = childProps[eventName] as
            | ((event: React.SyntheticEvent) => void)
            | undefined;
          const tooltipHandler = triggerProps[eventName] as (event: React.SyntheticEvent) => void;
          composed[eventName] = (event: React.SyntheticEvent) => {
            childHandler?.(event);
            tooltipHandler(event);
          };
        });

        // Merge refs so both the tooltip positioning and the caller's ref work.
        const childRef = (children.props as { ref?: React.Ref<HTMLElement> }).ref;
        const mergedRef = (node: HTMLElement | null) => {
          triggerRef.current = node;
          if (typeof childRef === 'function') {
            childRef(node);
          } else if (childRef && typeof childRef === 'object') {
            (childRef as React.MutableRefObject<HTMLElement | null>).current = node;
          }
        };

        return React.cloneElement(children as React.ReactElement<Record<string, unknown>>, {
          ...childProps,
          ...composed,
          ref: mergedRef,
        });
      })()
    : children;

  const tooltipContent = state.isOpen
    ? ReactDOM.createPortal(
        <div
          ref={tooltipRef}
          role="tooltip"
          className={cn(
            'absolute z-[var(--z-tooltip)] px-3 py-1.5 text-xs font-medium text-foreground bg-card border border-border rounded-md shadow-3',
            'animate-fade-in',
            'pointer-events-none',
          )}
          style={{ position: 'fixed' }}
        >
          {content}
          <div
            className="absolute w-0 h-0 border-4 border-transparent"
            style={{
              [side === 'top' ? 'bottom' : side === 'bottom' ? 'top' : side === 'left' ? 'right' : 'left']: '-8px',
              [side === 'top' || side === 'bottom' ? 'left' : 'top']: `${state.arrowX}px`,
              transform: 'translateX(-50%) translateY(-50%)',
              borderTopColor: side === 'bottom' ? 'var(--color-card)' : undefined,
              borderBottomColor: side === 'top' ? 'var(--color-card)' : undefined,
              borderLeftColor: side === 'right' ? 'var(--color-card)' : undefined,
              borderRightColor: side === 'left' ? 'var(--color-card)' : undefined,
            }}
            aria-hidden="true"
          />
        </div>,
        document.fullscreenElement ?? document.body,
      )
    : null;

  return (
    <>
      {clonedChild}
      {tooltipContent}
    </>
  );
}