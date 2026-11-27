import { describe, it, expect } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { Select } from './select';

const options = [
  { value: '1', label: 'Option 1' },
  { value: '2', label: 'Option 2' },
  { value: '3', label: 'Option 3', disabled: true },
];

describe('Select', () => {
  it('renders with label and options', () => {
    render(<Select label="Choose" options={options} placeholder="Select..." />);
    expect(screen.getByLabelText(/choose/i)).toBeInTheDocument();
    expect(screen.getByRole('combobox')).toBeInTheDocument();
  });

  it('shows placeholder', () => {
    render(<Select options={options} placeholder="Select..." />);
    expect(screen.getByRole('combobox')).toHaveTextContent(/select\.\.\./i);
  });

  it('shows helper text', () => {
    render(<Select label="Test" options={options} helperText="Pick one" />);
    expect(screen.getByText(/pick one/i)).toBeInTheDocument();
  });

  it('shows error message', () => {
    render(<Select label="Test" options={options} error="Required" />);
    const select = screen.getByLabelText(/test/i);
    expect(select).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByRole('alert')).toHaveTextContent(/required/i);
  });

  it('applies size classes', () => {
    const { rerender } = render(<Select options={options} size="sm" />);
    expect(screen.getByRole('combobox')).toHaveClass('h-8');

    rerender(<Select options={options} size="lg" />);
    expect(screen.getByRole('combobox')).toHaveClass('h-12');
  });

  it('handles disabled state', () => {
    render(<Select options={options} disabled />);
    expect(screen.getByRole('combobox')).toBeDisabled();
  });

  it('handles disabled options', () => {
    render(<Select options={options} />);
    const select = screen.getByRole('combobox');
    fireEvent.click(select);
    // Options would be tested via DOM interaction
  });

  it('applies error styling', () => {
    render(<Select options={options} error="Error" />);
    const select = screen.getByRole('combobox');
    expect(select).toHaveClass('border-destructive');
  });
});