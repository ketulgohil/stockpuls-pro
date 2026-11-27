import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { Skeleton, SkeletonText, SkeletonCard } from './skeleton';

describe('Skeleton', () => {
  it('renders rectangular by default', () => {
    render(<Skeleton />);
    expect(screen.getByTestId('skeleton')).toHaveClass('animate-shimmer');
    expect(screen.getByTestId('skeleton')).toHaveClass('rounded-md');
  });

  it('applies variant classes', () => {
    const { rerender } = render(<Skeleton variant="text" />);
    expect(screen.getByTestId('skeleton')).toHaveClass('h-4');

    rerender(<Skeleton variant="circular" />);
    expect(screen.getByTestId('skeleton')).toHaveClass('rounded-full');

    rerender(<Skeleton variant="rectangular" />);
    expect(screen.getByTestId('skeleton')).toHaveClass('rounded-md');
  });

  it('applies width and height', () => {
    render(<Skeleton width={100} height={50} />);
    expect(screen.getByTestId('skeleton')).toHaveStyle({ width: '100px', height: '50px' });
  });

  it('renders SkeletonText with multiple lines', () => {
    render(<SkeletonText lines={3} />);
    const lines = screen.getAllByTestId('skeleton');
    expect(lines.length).toBe(3);
  });

  it('renders SkeletonCard default', () => {
    render(<SkeletonCard />);
    const skeletons = screen.getAllByTestId('skeleton');
    expect(skeletons.length).toBeGreaterThan(0);
  });

  it('renders SkeletonCard compact', () => {
    render(<SkeletonCard variant="compact" />);
    const skeletons = screen.getAllByTestId('skeleton');
    expect(skeletons.length).toBeGreaterThan(0);
  });
});