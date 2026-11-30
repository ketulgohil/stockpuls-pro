
import * as React from 'react';
import { useVirtualizer } from '@tanstack/react-virtual';
import { cn } from './cn';

export interface Column<T> {
  key: string;
  header: string;
  width: number | ((item: T) => number);
  render: (item: T, index: number) => React.ReactNode;
  sticky?: boolean;
  align?: 'left' | 'center' | 'right';
  sortable?: boolean;
  sortDirection?: 'ascending' | 'descending' | 'none';
  onSort?: () => void;
}

export interface VirtualizedTableProps<T> {
  items: T[];
  columns: Column<T>[];
  rowHeight: number | ((index: number) => number);
  overscan?: number;
  height: string | number;
  width?: string | number;
  className?: string;
  loading?: boolean;
  loadingSkeletonCount?: number;
  emptyMessage?: string;
  stickyHeader?: boolean;
  onRowClick?: (item: T, index: number) => void;
  selectedKeys?: Set<string>;
  getRowKey?: (item: T) => string;
  style?: React.CSSProperties;
}

// Memoized cell renderer to avoid inline styles recreation
interface CellProps<T> {
  column: Column<T>;
  item: T;
  index: number;
  isLoading: boolean;
}

function Cell<T>({ column, item, index, isLoading }: CellProps<T>) {
  const width = React.useMemo(
    () => (typeof column.width === 'function' ? column.width(item) : column.width),
    [column, item]
  );

  const className = cn(
    'px-4 py-3 border-r border-border',
    column.align === 'center' && 'text-center',
    column.align === 'right' && 'text-right',
    isLoading && 'animate-shimmer'
  );

  if (isLoading) {
    return (
      <div
        key={column.key}
        className={className}
        style={{ width, minWidth: width }}
        role="gridcell"
      >
        <div data-testid="skeleton" className="h-4 bg-muted rounded w-3/4" />
      </div>
    );
  }

  return (
    <div
      key={column.key}
      className={className}
      style={{ width, minWidth: width }}
      role="gridcell"
    >
      {column.render(item, index)}
    </div>
  );
}

Cell.displayName = 'Cell';

// Memoized header cell
interface HeaderCellProps<T> {
  column: Column<T>;
  firstItem: T | undefined;
}

function HeaderCell<T>({ column, firstItem }: HeaderCellProps<T>) {
  const width = React.useMemo(
    () => (typeof column.width === 'function' ? column.width(firstItem as T) : column.width),
    [column, firstItem]
  );

  const className = cn(
    'px-4 py-3 font-medium text-muted-foreground border-r border-border',
    column.align === 'center' && 'text-center',
    column.align === 'right' && 'text-right'
  );

  return (
    <div
      key={column.key}
      className={className}
      style={{ width, minWidth: width }}
      role="columnheader"
      aria-sort={column.sortable ? column.sortDirection || 'none' : 'none'}
    >
      {column.sortable ? (
        <button
          onClick={column.onSort}
          className="flex items-center gap-1 hover:text-foreground transition-colors"
        >
          {column.header}
          {column.sortDirection === 'ascending' && '▲'}
          {column.sortDirection === 'descending' && '▼'}
          {column.sortDirection === 'none' && '↕'}
        </button>
      ) : (
        column.header
      )}
    </div>
  );
}

HeaderCell.displayName = 'HeaderCell';

export function VirtualizedTable<T>({
  items,
  columns,
  rowHeight,
  overscan = 5,
  height,
  width = '100%',
  className,
  loading = false,
  loadingSkeletonCount = 10,
  emptyMessage = 'No data to display',
  stickyHeader = true,
  onRowClick,
  selectedKeys = new Set(),
  getRowKey = (item: T) => JSON.stringify(item),
  style,
}: VirtualizedTableProps<T>) {
  const parentRef = React.useRef<HTMLDivElement>(null);
  const headerRef = React.useRef<HTMLDivElement>(null);
  const bodyRef = React.useRef<HTMLDivElement>(null);

  const isEmpty = !loading && items.length === 0;

  // Scroll element ref for virtualizer
  const scrollElement = React.useRef<HTMLDivElement>(null);

  const handleScroll = React.useCallback(() => {
    if (!isEmpty && headerRef.current && bodyRef.current) {
      headerRef.current.scrollLeft = bodyRef.current.scrollLeft;
    }
  }, [isEmpty]);

  const virtualizer = useVirtualizer({
    count: loading ? loadingSkeletonCount : items.length,
    getScrollElement: () => bodyRef.current,
    estimateSize: typeof rowHeight === 'function' ? rowHeight : () => rowHeight,
    overscan,
    gap: 0,
    paddingStart: 0,
    paddingEnd: 0,
    horizontal: false,
  });

  const virtualItems = virtualizer.getVirtualItems();

  // Memoize totalWidth calculation to avoid recalculation on every render
  const totalWidth = React.useMemo(
    () => columns.reduce((sum, col) => {
      const w = typeof col.width === 'function' ? col.width(items[0] as T) : col.width;
      return sum + w;
    }, 0),
    [columns, items]
  );

  // Memoize first item for header width calculation
  const firstItem = items[0];

  if (isEmpty) {
    return (
      <div
        ref={parentRef}
        className={cn('flex flex-col', className)}
        style={{
          height: typeof height === 'number' ? `${height}px` : height,
          width: typeof width === 'number' ? `${width}px` : width,
          ...style,
        }}
        role="table"
      >
        {stickyHeader && (
          <div
            ref={headerRef}
            className="sticky top-0 z-10 bg-background border-b border-border"
            style={{ width: totalWidth }}
          >
            <div className="flex" role="row">
              {columns.map((column) => (
                <HeaderCell key={column.key} column={column} firstItem={firstItem} />
              ))}
            </div>
          </div>
        )}
        <div
          className="flex items-center justify-center text-muted-foreground flex-1"
          style={{
            height: typeof height === 'number' ? `${height}px` : height,
          }}
        >
          {emptyMessage}
        </div>
      </div>
    );
  }

  return (
    <div
      ref={parentRef}
      className={cn('flex flex-col overflow-hidden', className)}
      style={{
        height: typeof height === 'number' ? `${height}px` : height,
        width: typeof width === 'number' ? `${width}px` : width,
        ...style,
      }}
      role="table"
    >
      {stickyHeader && (
        <div
          ref={headerRef}
          className="sticky top-0 z-10 bg-background border-b border-border flex-shrink-0"
          style={{ width: totalWidth, minWidth: totalWidth }}
        >
          <div className="flex" role="row">
            {columns.map((column) => (
              <HeaderCell key={column.key} column={column} firstItem={firstItem} />
            ))}
          </div>
        </div>
      )}
      <div
        ref={(el) => {
          bodyRef.current = el;
          scrollElement.current = el;
        }}
        className="flex-1 overflow-auto"
        onScroll={handleScroll}
        role="rowgroup"
        style={{ width: totalWidth, minWidth: totalWidth }}
      >
        <div
          style={{
            height: virtualizer.getTotalSize(),
            width: totalWidth,
            position: 'relative',
          }}
          role="rowgroup"
        >
          {virtualItems.map((virtualItem) => {
            const item = items[virtualItem.index];
            const rowKey = getRowKey(item);
            const isSelected = selectedKeys.has(rowKey);

            return (
              <div
                key={virtualItem.key}
                style={{
                  position: 'absolute',
                  top: 0,
                  left: 0,
                  width: totalWidth,
                  height: `${virtualItem.size}px`,
                  transform: `translateY(${virtualItem.start}px)`,
                }}
                role="row"
                aria-selected={isSelected}
                aria-hidden={false}
                className={cn(
                  'flex transition-colors',
                  isSelected && 'bg-muted/50',
                  onRowClick && 'cursor-pointer hover:bg-muted',
                )}
                onClick={() => onRowClick?.(item, virtualItem.index)}
              >
                {columns.map((column) => (
                  <Cell
                    key={column.key}
                    column={column}
                    item={item}
                    index={virtualItem.index}
                    isLoading={loading}
                  />
                ))}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}