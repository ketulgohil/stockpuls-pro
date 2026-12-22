import { useState, type ReactNode } from 'react';
import { TableHeaderCell } from '@/components/ui/table';
import { cn } from '@/components/ui/cn';

// eslint-disable-next-line react-refresh/only-export-components
export function useResearchSort<Key extends string>(key: Key, direction: 'asc' | 'desc' = 'asc') {
  const [sort, setSort] = useState({ key, direction });

  function select(column: Key, initial: 'asc' | 'desc' = 'asc') {
    setSort(previous => ({
      key: column,
      direction: previous.key === column ? previous.direction === 'asc' ? 'desc' : 'asc' : initial,
    }));
  }

  function order<Row>(rows: readonly Row[], read: (row: Row, column: Key) => string | number | undefined) {
    return [...rows].sort((left, right) => {
      const a = read(left, sort.key);
      const b = read(right, sort.key);
      const aMissing = a === undefined || (typeof a === 'number' && !Number.isFinite(a));
      const bMissing = b === undefined || (typeof b === 'number' && !Number.isFinite(b));
      if (aMissing || bMissing) return Number(aMissing) - Number(bMissing);
      const difference = typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b));
      return sort.direction === 'asc' ? difference : -difference;
    });
  }

  return { ...sort, select, order };
}

export function ResearchSortHeader({ children, direction, onSort, numeric }: {
  children: ReactNode;
  direction?: 'asc' | 'desc';
  onSort: () => void;
  numeric?: boolean;
}) {
  return (
    <TableHeaderCell scope="col" className={cn('whitespace-nowrap', numeric && 'text-right')}
      aria-sort={direction === 'asc' ? 'ascending' : direction === 'desc' ? 'descending' : undefined}>
      <button type="button" className="rounded-sm hover:text-foreground focus-visible:outline-2 focus-visible:outline-focus-ring" onClick={onSort}>
        {children} <span aria-hidden="true">{direction === 'asc' ? '↑' : direction === 'desc' ? '↓' : '↕'}</span>
      </button>
    </TableHeaderCell>
  );
}

export function ResearchTableRegion({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="research-table" role="region" aria-label={label} tabIndex={0}>
      {children}
    </div>
  );
}
