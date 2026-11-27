import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { Badge } from './badge';

describe('Badge', () => {
  it('renders with default variant', () => {
    render(<Badge>Default</Badge>);
    expect(screen.getByText(/default/i)).toBeInTheDocument();
    expect(screen.getByText(/default/i)).toHaveClass('bg-muted');
  });

  it('applies variant classes', () => {
    const { rerender } = render(<Badge variant="success">Success</Badge>);
    expect(screen.getByText(/success/i)).toHaveClass('text-bullish');
    expect(screen.getByText(/success/i)).toHaveClass('border-bullish/20');

    rerender(<Badge variant="warning">Warning</Badge>);
    expect(screen.getByText(/warning/i)).toHaveClass('text-warning');

    rerender(<Badge variant="destructive">Destructive</Badge>);
    expect(screen.getByText(/destructive/i)).toHaveClass('text-destructive');

    rerender(<Badge variant="info">Info</Badge>);
    expect(screen.getByText(/info/i)).toHaveClass('text-info');
  });

  it('applies size classes', () => {
    const { rerender } = render(<Badge size="sm">Small</Badge>);
    expect(screen.getByText(/small/i)).toHaveClass('px-2 py-0.5 text-xs');

    rerender(<Badge size="md">Medium</Badge>);
    expect(screen.getByText(/medium/i)).toHaveClass('px-2.5 py-1 text-sm');
  });

  it('shows dot indicator', () => {
    render(<Badge dot>With dot</Badge>);
    const badge = screen.getByText(/with dot/i).closest('span')!;
    const dot = badge.querySelector('span:first-child');
    expect(dot).toBeInTheDocument();
    expect(dot).toHaveClass('h-1.5 w-1.5 rounded-full');
  });

  it('applies dot color based on variant', () => {
    const { rerender } = render(<Badge variant="success" dot>Success</Badge>);
    const badge = screen.getByText(/success/i).closest('span')!;
    const dot = badge.querySelector('span:first-child');
    expect(dot).toHaveClass('bg-bullish');

    rerender(<Badge variant="warning" dot>Warning</Badge>);
    const badge2 = screen.getByText(/warning/i).closest('span')!;
    const dot2 = badge2.querySelector('span:first-child');
    expect(dot2).toHaveClass('bg-warning');
  });
});