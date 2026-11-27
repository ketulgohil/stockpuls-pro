import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { Separator } from './separator';

describe('Separator', () => {
  it('renders horizontal by default', () => {
    render(<Separator />);
    expect(screen.getByRole('none')).toHaveClass('h-[1px] w-full');
  });

  it('renders vertical when orientation is vertical', () => {
    render(<Separator orientation="vertical" />);
    expect(screen.getByRole('none')).toHaveClass('w-[1px] h-full');
  });

  it('has semantic role when not decorative', () => {
    render(<Separator decorative={false} />);
    expect(screen.getByRole('separator')).toBeInTheDocument();
    expect(screen.getByRole('separator')).toHaveAttribute('aria-orientation', 'horizontal');
  });

  it('has vertical aria-orientation when vertical and not decorative', () => {
    render(<Separator orientation="vertical" decorative={false} />);
    expect(screen.getByRole('separator')).toHaveAttribute('aria-orientation', 'vertical');
  });
});