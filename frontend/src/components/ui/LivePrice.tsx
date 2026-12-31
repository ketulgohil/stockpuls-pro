import { useEffect, useRef, useState } from 'react';
import { formatQuotePrice } from '@/api/liveQuotes';
import { cn } from './cn';

type FlashDirection = 'up' | 'down' | null;

export function usePriceFlash(value: number | null | undefined): {
  direction: FlashDirection;
  tick: number;
} {
  const prevRef = useRef<number | null>(null);
  const [flash, setFlash] = useState<{ direction: FlashDirection; tick: number }>({
    direction: null,
    tick: 0,
  });

  useEffect(() => {
    if (value == null || !Number.isFinite(value)) return;
    const prev = prevRef.current;
    prevRef.current = value;
    if (prev === null || value === prev) return;
    const direction: FlashDirection = value > prev ? 'up' : 'down';
    setFlash(current => ({ direction, tick: current.tick + 1 }));
    const timer = window.setTimeout(() => {
      setFlash(current => (current.direction === direction ? { ...current, direction: null } : current));
    }, 1200);
    return () => window.clearTimeout(timer);
  }, [value]);

  return flash;
}

interface LivePriceProps {
  value: number | null | undefined;
  format?: (val: number | null | undefined) => string;
  className?: string;
}

/**
 * Renders a live numeric price/P&L value with a brief bullish (green) or
 * bearish (red) background flash whenever the value ticks up or down.
 */
export function LivePrice({
  value,
  format = formatQuotePrice,
  className,
}: LivePriceProps) {
  const { direction, tick } = usePriceFlash(value);
  return (
    <span
      key={tick}
      className={cn(
        'tabular-nums',
        direction === 'up' && 'price-flash-up',
        direction === 'down' && 'price-flash-down',
        className
      )}
    >
      {format(value)}
    </span>
  );
}
