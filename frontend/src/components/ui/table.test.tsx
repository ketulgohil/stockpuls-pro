import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import {
  Table,
  TableHeader,
  TableRow,
  TableCell,
  TableHeaderCell,
  TableSkeleton,
} from './table';

describe('Table', () => {
  it('renders table structure', () => {
    render(
      <Table>
        <TableHeader>
          <TableRow>
            <TableHeaderCell>Header 1</TableHeaderCell>
            <TableHeaderCell>Header 2</TableHeaderCell>
          </TableRow>
        </TableHeader>
        <tbody>
          <TableRow>
            <TableCell>Cell 1</TableCell>
            <TableCell>Cell 2</TableCell>
          </TableRow>
        </tbody>
      </Table>
    );
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByText(/header 1/i)).toBeInTheDocument();
    expect(screen.getByText(/cell 1/i)).toBeInTheDocument();
  });

  it('renders sortable headers', () => {
    const handleSort = vi.fn();
    render(
      <Table>
        <TableHeader>
          <TableRow>
            <TableHeaderCell sortable onSort={handleSort}>
              Sortable
            </TableHeaderCell>
          </TableRow>
        </TableHeader>
      </Table>
    );
    const header = screen.getByRole('columnheader', { name: /sortable/i });
    expect(header).toHaveAttribute('aria-sort', 'none');
    fireEvent.click(header);
    expect(handleSort).toHaveBeenCalled();
  });

  it('shows sort direction', () => {
    render(
      <Table>
        <TableHeader>
          <TableRow>
            <TableHeaderCell sortable sortDirection="asc">
              Ascending
            </TableHeaderCell>
            <TableHeaderCell sortable sortDirection="desc">
              Descending
            </TableHeaderCell>
          </TableRow>
        </TableHeader>
      </Table>
    );
    expect(screen.getByRole('columnheader', { name: /ascending/i })).toHaveAttribute('aria-sort', 'ascending');
    expect(screen.getByRole('columnheader', { name: /descending/i })).toHaveAttribute('aria-sort', 'descending');
  });

  it('renders row hover state', () => {
    render(
      <Table>
        <tbody>
          <TableRow hover>
            <TableCell>Hover me</TableCell>
          </TableRow>
        </tbody>
      </Table>
    );
    expect(screen.getByText(/hover me/i).parentElement).toHaveClass('hover:bg-muted/50');
  });

  it('renders selected row', () => {
    render(
      <Table>
        <tbody>
          <TableRow selected>
            <TableCell>Selected</TableCell>
          </TableRow>
        </tbody>
      </Table>
    );
    expect(screen.getByText(/selected/i).parentElement).toHaveClass('bg-muted');
  });

  it('renders skeleton rows', () => {
    render(<TableSkeleton columns={3} rows={2} />);
    const skeletons = screen.getAllByTestId('skeleton');
    expect(skeletons.length).toBe(6); // 3 columns * 2 rows
  });
});