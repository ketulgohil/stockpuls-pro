import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { Radio, RadioGroup } from './radio';

describe('Radio', () => {
  it('renders with label', () => {
    render(<Radio label="Option 1" />);
    expect(screen.getByRole('radio', { name: /option 1/i })).toBeInTheDocument();
  });

  it('handles checked state', () => {
    render(<Radio defaultChecked />);
    expect(screen.getByRole('radio')).toBeChecked();
  });

  it('handles disabled state', () => {
    render(<Radio disabled />);
    expect(screen.getByRole('radio')).toBeDisabled();
  });

  it('clicks label toggles radio', () => {
    render(<Radio label="Test" />);
    fireEvent.click(screen.getByText(/test/i));
    expect(screen.getByRole('radio')).toBeChecked();
  });
});

describe('RadioGroup', () => {
  it('renders multiple radios', () => {
    render(
      <RadioGroup
        name="options"
        options={[
          { value: '1', label: 'Option 1' },
          { value: '2', label: 'Option 2' },
        ]}
      />
    );
    expect(screen.getByRole('radio', { name: /option 1/i })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: /option 2/i })).toBeInTheDocument();
  });

  it('manages single value', () => {
    render(
      <RadioGroup
        name="options"
        value="1"
        options={[
          { value: '1', label: 'Option 1' },
          { value: '2', label: 'Option 2' },
        ]}
      />
    );
    expect(screen.getByRole('radio', { name: /option 1/i })).toBeChecked();
    expect(screen.getByRole('radio', { name: /option 2/i })).not.toBeChecked();
  });

  it('calls onChange when selected', () => {
    const handleChange = vi.fn();
    render(
      <RadioGroup
        name="options"
        value=""
        onChange={handleChange}
        options={[
          { value: '1', label: 'Option 1' },
          { value: '2', label: 'Option 2' },
        ]}
      />
    );
    fireEvent.click(screen.getByRole('radio', { name: /option 2/i }));
    expect(handleChange).toHaveBeenCalledWith('2');
  });

  it('supports keyboard navigation', () => {
    render(
      <RadioGroup
        name="options"
        options={[
          { value: '1', label: 'Option 1' },
          { value: '2', label: 'Option 2' },
        ]}
      />
    );
    const radios = screen.getAllByRole('radio');
    radios[0].focus();
    expect(radios[0]).toHaveFocus();

    fireEvent.keyDown(radios[0], { key: 'ArrowRight' });
    expect(radios[1]).toHaveFocus();
  });

  it('supports horizontal orientation', () => {
    render(
      <RadioGroup
        name="options"
        options={[{ value: '1', label: 'Option 1' }]}
        orientation="horizontal"
      />
    );
    expect(screen.getByRole('radiogroup')).toHaveClass('flex');
  });

  it('disables all when disabled', () => {
    render(
      <RadioGroup
        name="options"
        disabled
        options={[{ value: '1', label: 'Option 1' }]}
      />
    );
    expect(screen.getByRole('radio')).toBeDisabled();
  });
});