import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { Switch } from './switch';

describe('Switch', () => {
  it('renders with label', () => {
    render(<Switch label="Enable feature" />);
    expect(screen.getByRole('switch', { name: /enable feature/i })).toBeInTheDocument();
  });

  it('handles checked state', () => {
    render(<Switch checked={true} />);
    expect(screen.getByRole('switch')).toHaveAttribute('aria-checked', 'true');
  });

  it('handles unchecked state', () => {
    render(<Switch checked={false} />);
    expect(screen.getByRole('switch')).toHaveAttribute('aria-checked', 'false');
  });

  it('calls onChange when toggled', () => {
    const handleChange = vi.fn();
    render(<Switch checked={false} onChange={handleChange} />);
    fireEvent.click(screen.getByRole('switch'));
    expect(handleChange).toHaveBeenCalledWith(true);
  });

  it('handles disabled state', () => {
    render(<Switch disabled />);
    expect(screen.getByRole('switch')).toHaveAttribute('aria-disabled', 'true');
  });

  it('supports keyboard activation', () => {
    const handleChange = vi.fn();
    render(<Switch checked={false} onChange={handleChange} />);
    const switchEl = screen.getByRole('switch');
    switchEl.focus();
    fireEvent.keyDown(switchEl, { key: ' ' });
    expect(handleChange).toHaveBeenCalledWith(true);
  });
});