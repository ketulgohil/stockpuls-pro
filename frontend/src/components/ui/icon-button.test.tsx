import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { IconButton } from './icon-button';

describe('IconButton', () => {
  it('renders with required aria-label', () => {
    render(<IconButton aria-label="Close"><span>X</span></IconButton>);
    const button = screen.getByRole('button', { name: /close/i });
    expect(button).toBeInTheDocument();
  });

  it('applies variant classes', () => {
    const { rerender } = render(
      <IconButton aria-label="Test" variant="primary">
        <span>X</span>
      </IconButton>
    );
    expect(screen.getByRole('button')).toHaveClass('bg-primary');

    rerender(
      <IconButton aria-label="Test" variant="ghost">
        <span>X</span>
      </IconButton>
    );
    expect(screen.getByRole('button')).toHaveClass('hover:bg-accent');
  });

  it('applies size classes', () => {
    const { rerender } = render(
      <IconButton aria-label="Test" size="sm">
        <span>X</span>
      </IconButton>
    );
    expect(screen.getByRole('button')).toHaveClass('h-8 w-8');

    rerender(
      <IconButton aria-label="Test" size="lg">
        <span>X</span>
      </IconButton>
    );
    expect(screen.getByRole('button')).toHaveClass('h-12 w-12');
  });

  it('shows loading state', () => {
    render(
      <IconButton aria-label="Test" loading>
        <span>X</span>
      </IconButton>
    );
    const button = screen.getByRole('button', { name: /test/i });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute('aria-busy', 'true');
  });

  it('meets minimum touch target', () => {
    render(<IconButton aria-label="Test"><span>X</span></IconButton>);
    const button = screen.getByRole('button');
    expect(button).toHaveClass('min-h-[44px]');
    expect(button).toHaveClass('min-w-[44px]');
  });

  it('calls onClick handler', () => {
    const handleClick = vi.fn();
    render(
      <IconButton aria-label="Test" onClick={handleClick}>
        <span>X</span>
      </IconButton>
    );
    fireEvent.click(screen.getByRole('button'));
    expect(handleClick).toHaveBeenCalledTimes(1);
  });

  it('forwards ref', () => {
    const ref = vi.fn();
    render(
      <IconButton aria-label="Test" ref={ref}>
        <span>X</span>
      </IconButton>
    );
    expect(ref).toHaveBeenCalledWith(expect.any(HTMLButtonElement));
  });
});