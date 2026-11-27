import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { Checkbox, CheckboxGroup } from './checkbox';

describe('Checkbox', () => {
  it('renders with label', () => {
    render(<Checkbox label="Accept terms" />);
    expect(screen.getByRole('checkbox', { name: /accept terms/i })).toBeInTheDocument();
  });

  it('handles checked state', () => {
    render(<Checkbox defaultChecked />);
    expect(screen.getByRole('checkbox')).toBeChecked();
  });

  it('handles indeterminate state', () => {
    render(<Checkbox indeterminate />);
    const checkbox = screen.getByRole('checkbox');
    expect(checkbox).toHaveAttribute('aria-checked', 'mixed');
  });

  it('handles disabled state', () => {
    render(<Checkbox disabled />);
    expect(screen.getByRole('checkbox')).toBeDisabled();
  });

  it('clicks label toggles checkbox', () => {
    render(<Checkbox label="Test" />);
    fireEvent.click(screen.getByText(/test/i));
    expect(screen.getByRole('checkbox')).toBeChecked();
  });

  it('forwards ref', () => {
    const ref = vi.fn();
    render(<Checkbox ref={ref} />);
    expect(ref).toHaveBeenCalledWith(expect.any(HTMLInputElement));
  });
});

describe('CheckboxGroup', () => {
  it('renders multiple checkboxes', () => {
    render(
      <CheckboxGroup
        name="options"
        options={[
          { value: '1', label: 'Option 1' },
          { value: '2', label: 'Option 2' },
        ]}
      />
    );
    expect(screen.getByRole('checkbox', { name: /option 1/i })).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: /option 2/i })).toBeInTheDocument();
  });

  it('manages value array', () => {
    const handleChange = vi.fn();
    render(
      <CheckboxGroup
        name="options"
        value={['1']}
        onChange={handleChange}
        options={[
          { value: '1', label: 'Option 1' },
          { value: '2', label: 'Option 2' },
        ]}
      />
    );
    expect(screen.getByRole('checkbox', { name: /option 1/i })).toBeChecked();
    expect(screen.getByRole('checkbox', { name: /option 2/i })).not.toBeChecked();
  });

  it('calls onChange when toggled', () => {
    const handleChange = vi.fn();
    render(
      <CheckboxGroup
        name="options"
        value={[]}
        onChange={handleChange}
        options={[{ value: '1', label: 'Option 1' }]}
      />
    );
    fireEvent.click(screen.getByRole('checkbox', { name: /option 1/i }));
    expect(handleChange).toHaveBeenCalledWith(['1']);
  });

  it('supports horizontal orientation', () => {
    render(
      <CheckboxGroup
        name="options"
        options={[{ value: '1', label: 'Option 1' }]}
        orientation="horizontal"
      />
    );
    expect(screen.getByRole('group')).toHaveClass('flex');
  });

  it('disables all when disabled', () => {
    render(
      <CheckboxGroup
        name="options"
        disabled
        options={[{ value: '1', label: 'Option 1' }]}
      />
    );
    expect(screen.getByRole('checkbox')).toBeDisabled();
  });
});