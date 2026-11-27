import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { Tooltip } from './tooltip';

describe('Tooltip', () => {
  it('shows tooltip on hover', async () => {
    render(
      <Tooltip content="Tooltip content">
        <button>Hover me</button>
      </Tooltip>
    );
    const button = screen.getByRole('button', { name: /hover me/i });
    fireEvent.mouseEnter(button);
    await waitFor(() => {
      expect(screen.getByRole('tooltip')).toHaveTextContent(/tooltip content/i);
    });
  });

  it('hides tooltip on mouse leave', async () => {
    render(
      <Tooltip content="Tooltip content">
        <button>Hover me</button>
      </Tooltip>
    );
    const button = screen.getByRole('button', { name: /hover me/i });
    fireEvent.mouseEnter(button);
    await waitFor(() => {
      expect(screen.getByRole('tooltip')).toBeInTheDocument();
    });
    fireEvent.mouseLeave(button);
    await waitFor(() => {
      expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    });
  });

  it('shows tooltip on focus', async () => {
    render(
      <Tooltip content="Tooltip content">
        <button>Focus me</button>
      </Tooltip>
    );
    const button = screen.getByRole('button', { name: /focus me/i });
    fireEvent.focus(button);
    await waitFor(() => {
      expect(screen.getByRole('tooltip')).toHaveTextContent(/tooltip content/i);
    });
  });

  it('hides tooltip on blur', async () => {
    render(
      <Tooltip content="Tooltip content">
        <button>Focus me</button>
      </Tooltip>
    );
    const button = screen.getByRole('button', { name: /focus me/i });
    fireEvent.focus(button);
    await waitFor(() => {
      expect(screen.getByRole('tooltip')).toBeInTheDocument();
    });
    fireEvent.blur(button);
    await waitFor(() => {
      expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    });
  });

  it('respects delay duration', async () => {
    vi.useFakeTimers();
    try {
      render(
        <Tooltip content="Tooltip content" delayDuration={500}>
          <button>Hover me</button>
        </Tooltip>
      );
      const button = screen.getByRole('button', { name: /hover me/i });
      fireEvent.mouseEnter(button);
      expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
      act(() => {
        vi.advanceTimersByTime(500);
      });
      expect(screen.getByRole('tooltip')).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('dismisses on Escape key', async () => {
    render(
      <Tooltip content="Tooltip content" skipDelayDuration={0}>
        <button>Hover me</button>
      </Tooltip>
    );
    const button = screen.getByRole('button', { name: /hover me/i });
    fireEvent.mouseEnter(button);
    await waitFor(() => {
      expect(screen.getByRole('tooltip')).toBeInTheDocument();
    });
    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => {
      expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    });
  });

  it('renders portal to document.body', async () => {
    render(
      <Tooltip content="Tooltip content">
        <button>Hover me</button>
      </Tooltip>
    );
    const button = screen.getByRole('button', { name: /hover me/i });
    fireEvent.mouseEnter(button);
    await waitFor(() => {
      const tooltip = screen.getByRole('tooltip');
      expect(document.body.contains(tooltip)).toBe(true);
    });
  });
});