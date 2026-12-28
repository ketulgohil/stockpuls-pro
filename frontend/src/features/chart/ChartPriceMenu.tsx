import { chartThemeStyle, type ChartTheme } from '@/styles/terminalTheme';
import { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { formatQuotePrice } from '@/api/liveQuotes';

export interface ChartPriceMenuPosition {
  x: number;
  y: number;
  price: number;
}

interface Props {
  position: ChartPriceMenuPosition;
  theme: ChartTheme;
  onCreateAlert: (price: number) => void;
  onResetChart: () => void;
  onDismiss: () => void;
  onTab: (backward: boolean) => void;
}

export function ChartPriceMenu({ position, theme, onCreateAlert, onResetChart, onDismiss, onTab }: Props) {
  const menu = useRef<HTMLDivElement>(null);
  const firstItem = useRef<HTMLButtonElement>(null);
  const secondItem = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    firstItem.current?.focus({ preventScroll: true });
  }, [position]);

  useEffect(() => {
    const closeOutside = (event: PointerEvent) => {
      if (event.target instanceof Node && !menu.current?.contains(event.target)) onDismiss();
    };
    document.addEventListener('pointerdown', closeOutside);
    window.addEventListener('resize', onDismiss);
    window.addEventListener('scroll', onDismiss, true);
    return () => {
      document.removeEventListener('pointerdown', closeOutside);
      window.removeEventListener('resize', onDismiss);
      window.removeEventListener('scroll', onDismiss, true);
    };
  }, [onDismiss]);

  const handleKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>, index: 0 | 1) => {
    if (event.key === 'Escape' || event.key === 'Tab') {
      event.preventDefault();
      event.stopPropagation();
      if (event.key === 'Tab') onTab(event.shiftKey);
      else onDismiss();
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      (index === 0 ? secondItem : firstItem).current?.focus({ preventScroll: true });
    }
  };

  return createPortal(
    <div ref={menu} role="menu" aria-label="Chart context menu"
      className="fixed z-[100] w-60 rounded-md border border-border bg-card p-1 text-sm shadow-lg"
      style={{
        ...chartThemeStyle(theme),
        left: Math.max(8, Math.min(position.x, window.innerWidth - 248)),
        top: Math.max(8, Math.min(position.y, window.innerHeight - 96)),
      }}>
      <button ref={firstItem} type="button" role="menuitem"
        className="w-full rounded px-2 py-2 text-left text-foreground hover:bg-muted focus-visible:outline focus-visible:outline-primary"
        onClick={() => onCreateAlert(position.price)}
        onKeyDown={event => handleKeyDown(event, 0)}>
        Create price alert at {formatQuotePrice(position.price)}
      </button>
      <div role="separator" className="my-1 h-px bg-border" />
      <button ref={secondItem} type="button" role="menuitem"
        className="w-full rounded px-2 py-2 text-left text-foreground hover:bg-muted focus-visible:outline focus-visible:outline-primary"
        onClick={onResetChart}
        onKeyDown={event => handleKeyDown(event, 1)}>
        Reset chart view
      </button>
    </div>, document.fullscreenElement ?? document.body,
  );
}
