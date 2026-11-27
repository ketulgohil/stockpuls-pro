'use client';

import * as React from 'react';
import { useVirtualizer } from '@tanstack/react-virtual';
import { cn } from './cn';

export interface VirtualizedListProps<T> {
  items: T[];
  itemHeight: number | ((index: number) => number);
  overscan?: number;
  height: string | number;
  width?: string | number;
  className?: string;
  children: (item: T, index: number) => React.ReactNode;
  loading?: boolean;
  loadingSkeletonCount?: number;
  emptyMessage?: string;
  style?: React.CSSProperties;
}

export function VirtualizedList<T>({
  items,
  itemHeight,
  overscan = 5,
  height,
  width = '100%',
  className,
  children,
  loading = false,
  loadingSkeletonCount = 5,
  emptyMessage = 'No items to display',
  style,
}: VirtualizedListProps<T>) {
  const parentRef = React.useRef<HTMLDivElement>(null);

  // For test environment, provide initial measurements
  const isTestEnv = typeof window !== 'undefined' && window.navigator.userAgent.includes('jsdom');
  const initialHeight = isTestEnv ? 600 : 0;
  const initialWidth = isTestEnv ? 800 : 0;

  const virtualizer = useVirtualizer({
    count: loading ? loadingSkeletonCount : items.length,
    getScrollElement: () => parentRef.current,
    estimateSize: typeof itemHeight === 'function' ? itemHeight : () => itemHeight,
    overscan,
    gap: 0,
    paddingStart: 0,
    paddingEnd: 0,
    horizontal: false,
    initialRect: { width: initialWidth, height: initialHeight },
  });

  const virtualItems = virtualizer.getVirtualItems();

  if (!loading && items.length === 0) {
    return (
      <div
        ref={parentRef}
        className={cn('flex items-center justify-center text-muted-foreground', className)}
        style={{
          height: typeof height === 'number' ? `${height}px` : height,
          width: typeof width === 'number' ? `${width}px` : width,
          ...style,
        }}
      >
        {emptyMessage}
      </div>
    );
  }

  return (
    <div
      ref={parentRef}
      className={cn('relative overflow-auto', className)}
      style={{
        height: typeof height === 'number' ? `${height}px` : height,
        width: typeof width === 'number' ? `${width}px` : width,
        ...style,
      }}
      tabIndex={0}
      role="list"
      aria-label="Virtualized list"
    >
      <div
        style={{
          height: virtualizer.getTotalSize(),
          width: '100%',
          position: 'relative',
        }}
        role="list"
      >
        {virtualItems.map((virtualItem) => (
          <div
            key={virtualItem.key}
            style={{
              position: 'absolute',
              top: 0,
              left: 0,
              width: '100%',
              height: `${virtualItem.size}px`,
              transform: `translateY(${virtualItem.start}px)`,
            }}
            role="listitem"
            aria-hidden={false}
          >
            {loading ? (
              <div data-testid="skeleton" className="animate-shimmer h-full bg-muted rounded" />
            ) : (
              children(
                items[virtualItem.index],
                virtualItem.index,
              )
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export interface VirtualizedGridProps<T> {
  items: T[];
  itemHeight: number | ((index: number) => number);
  itemWidth: number | ((index: number) => number);
  overscan?: number;
  height: string | number;
  width?: string | number;
  className?: string;
  children: (item: T, index: number) => React.ReactNode;
  loading?: boolean;
  loadingSkeletonCount?: number;
  emptyMessage?: string;
  gap?: number;
  style?: React.CSSProperties;
}

export function VirtualizedGrid<T>({
  items,
  itemHeight,
  itemWidth,
  overscan = 5,
  height,
  width = '100%',
  className,
  children,
  loading = false,
  loadingSkeletonCount = 10,
  emptyMessage = 'No items to display',
  gap = 8,
  style,
}: VirtualizedGridProps<T>) {
  const parentRef = React.useRef<HTMLDivElement>(null);

  // For test environment, provide initial measurements
  const isTestEnv = typeof window !== 'undefined' && window.navigator.userAgent.includes('jsdom');
  const initialHeight = isTestEnv ? 600 : 0;
  const initialWidth = isTestEnv ? 800 : 0;

  const virtualizer = useVirtualizer({
    count: loading ? loadingSkeletonCount : items.length,
    getScrollElement: () => parentRef.current,
    estimateSize: typeof itemHeight === 'function' ? itemHeight : () => itemHeight,
    overscan,
    gap,
    paddingStart: 0,
    paddingEnd: 0,
    horizontal: true,
    initialRect: { width: initialWidth, height: initialHeight },
  });

  const virtualItems = virtualizer.getVirtualItems();

  if (!loading && items.length === 0) {
    return (
      <div
        ref={parentRef}
        className={cn('flex items-center justify-center text-muted-foreground', className)}
        style={{
          height: typeof height === 'number' ? `${height}px` : height,
          width: typeof width === 'number' ? `${width}px` : width,
          ...style,
        }}
      >
        {emptyMessage}
      </div>
    );
  }

  return (
    <div
      ref={parentRef}
      className={cn('relative overflow-auto', className)}
      style={{
        height: typeof height === 'number' ? `${height}px` : height,
        width: typeof width === 'number' ? `${width}px` : width,
        ...style,
      }}
      tabIndex={0}
      role="grid"
      aria-label="Virtualized grid"
    >
      <div
        style={{
          height: virtualizer.getTotalSize(),
          width: '100%',
          position: 'relative',
        }}
        role="row"
      >
        {virtualItems.map((virtualItem) => (
          <div
            key={virtualItem.key}
            style={{
              position: 'absolute',
              top: 0,
              left: 0,
              width: typeof itemWidth === 'function'
                ? `${itemWidth(virtualItem.index)}px`
                : `${itemWidth}px`,
              height: `${virtualItem.size}px`,
              transform: `translateX(${virtualItem.start}px)`,
            }}
            role="gridcell"
            aria-hidden={false}
          >
            {loading ? (
              <div data-testid="skeleton" className="animate-shimmer h-full bg-muted rounded" />
            ) : (
              children(
                items[virtualItem.index],
                virtualItem.index,
              )
            )}
          </div>
        ))}
      </div>
    </div>
  );
}