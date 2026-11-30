import * as React from 'react';
import { cn } from './cn';

export interface TableProps extends React.TableHTMLAttributes<HTMLTableElement> {
  stickyHeader?: boolean;
}

export const Table = React.forwardRef<HTMLTableElement, TableProps>(
  ({ className, stickyHeader: _stickyHeader, children, ...props }, ref) => (
    <div className="relative w-full overflow-auto">
      <table
        ref={ref}
        className={cn('w-full caption-bottom text-sm', className)}
        {...props}
      >
        {children}
      </table>
    </div>
  ),
);

Table.displayName = 'Table';

export interface TableHeaderProps
  extends React.HTMLAttributes<HTMLTableSectionElement> {}

export const TableHeader = React.forwardRef<
  HTMLTableSectionElement,
  TableHeaderProps
>(({ className, ...props }, ref) => (
  <thead
    ref={ref}
    className={cn('[&_tr]:border-b border-border', className)}
    {...props}
  />
));

TableHeader.displayName = 'TableHeader';

export interface TableRowProps
  extends React.HTMLAttributes<HTMLTableRowElement> {
  hover?: boolean;
  selected?: boolean;
}

export const TableRow = React.forwardRef<HTMLTableRowElement, TableRowProps>(
  ({ className, hover = true, selected, ...props }, ref) => (
    <tr
      ref={ref}
      className={cn(
        'border-b border-border transition-colors',
        hover && 'hover:bg-muted/50',
        selected && 'bg-muted',
        className,
      )}
      {...props}
    />
  ),
);

TableRow.displayName = 'TableRow';

export interface TableCellProps
  extends React.ThHTMLAttributes<HTMLTableCellElement> {
  variant?: 'header' | 'body';
}

export const TableCell = React.forwardRef<
  HTMLTableCellElement,
  TableCellProps
>(({ className, variant = 'body', ...props }, ref) => (
  <td
    ref={ref}
    className={cn(
      'p-4 align-middle',
      variant === 'header' &&
        'font-medium text-muted-foreground [&:has([role=checkbox])]:pr-0',
      className,
    )}
    {...props}
  />
));

TableCell.displayName = 'TableCell';

export interface TableHeaderCellProps
  extends React.ThHTMLAttributes<HTMLTableCellElement> {
  sortable?: boolean;
  sortDirection?: 'asc' | 'desc' | 'none';
  onSort?: () => void;
}

export const TableHeaderCell = React.forwardRef<
  HTMLTableCellElement,
  TableHeaderCellProps
>(({ className, sortable, sortDirection = 'none', onSort, children, ...props }, ref) => {
  const handleClick = () => {
    if (sortable && onSort) {
      onSort();
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if ((e.key === 'Enter' || e.key === ' ') && sortable && onSort) {
      e.preventDefault();
      onSort();
    }
  };

  if (!sortable) {
    return (
      <th
        ref={ref}
        className={cn(
          'p-4 font-medium text-muted-foreground align-middle [&:has([role=checkbox])]:pr-0',
          className,
        )}
        {...props}
      >
        {children}
      </th>
    );
  }

  return (
    <th
      ref={ref}
      className={cn(
        'p-4 font-medium text-muted-foreground align-middle text-left [&:has([role=checkbox])]:pr-0',
        className,
      )}
      onClick={handleClick}
      onKeyDown={handleKeyDown}
      tabIndex={0}
      role="columnheader"
      aria-sort={sortDirection === 'asc' ? 'ascending' : sortDirection === 'desc' ? 'descending' : 'none'}
      {...props}
    >
      <div className="flex items-center gap-2">
        {children}
        {sortDirection !== 'none' && (
          <span aria-hidden="true">
            {sortDirection === 'asc' ? '▲' : '▼'}
          </span>
        )}
        {sortDirection === 'none' && (
          <span aria-hidden="true" className="opacity-0 group-hover:opacity-100 transition-opacity">
            ↕
          </span>
        )}
      </div>
    </th>
  );
});

TableHeaderCell.displayName = 'TableHeaderCell';

export interface TableBodyProps
  extends React.HTMLAttributes<HTMLTableSectionElement> {}

export const TableBody = React.forwardRef<
  HTMLTableSectionElement,
  TableBodyProps
>(({ className, ...props }, ref) => (
  <tbody ref={ref} className={cn('[&_tr:last-child]:border-0', className)} {...props} />
));

TableBody.displayName = 'TableBody';

export interface TableSkeletonProps {
  columns?: number;
  rows?: number;
}

export function TableSkeleton({ columns = 4, rows = 5 }: TableSkeletonProps) {
  return (
    <tbody>
      {Array.from({ length: rows }).map((_, rowIndex) => (
        <tr key={rowIndex} className="border-b border-border">
          {Array.from({ length: columns }).map((_, colIndex) => (
            <td key={colIndex} className="p-4">
              <div data-testid="skeleton" className="animate-shimmer h-4 bg-muted rounded w-3/4" />
            </td>
          ))}
        </tr>
      ))}
    </tbody>
  );
}