import * as React from 'react';
import { cn } from './cn';

export interface SwitchProps {
  label?: string;
  checked?: boolean;
  onCheckedChange?: (checked: boolean) => void;
  onChange?: (checked: boolean) => void; // For react-hook-form compatibility
  disabled?: boolean;
  id?: string;
  className?: string;
}

const switchVariants = {
  base: 'relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border-2 border-border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:cursor-not-allowed disabled:opacity-50',
  thumb: 'pointer-events-none block h-5 w-5 rounded-full bg-foreground shadow-2 transition-transform duration-fast ease-spring',
  checked: 'bg-primary border-primary',
  unchecked: 'bg-background',
};

export const Switch = React.forwardRef<HTMLButtonElement, SwitchProps>(
  (
    {
      className,
      label,
      checked,
      onCheckedChange,
      onChange,
      disabled,
      id,
    },
    ref,
  ) => {
    const generatedId = React.useId();
    const switchId = id || generatedId;

    const handleChange = () => {
      const newValue = !checked;
      onCheckedChange?.(newValue);
      onChange?.(newValue);
    };

    return (
      <label
        className={cn(
          'inline-flex items-center gap-3 cursor-pointer',
          disabled && 'opacity-50 cursor-not-allowed',
        )}
      >
        <button
          role="switch"
          type="button"
          ref={ref}
          id={switchId}
          className={cn(
            switchVariants.base,
            checked ? switchVariants.checked : switchVariants.unchecked,
            className,
          )}
          aria-checked={checked}
          aria-disabled={disabled}
          onClick={handleChange}
          onKeyDown={(e) => {
            if (e.key === ' ' || e.key === 'Enter') {
              e.preventDefault();
              handleChange();
            }
          }}
        >
          <span
            className={cn(
              switchVariants.thumb,
              checked && 'translate-x-full',
            )}
            aria-hidden="true"
          />
        </button>
        {label && (
          <span className="text-sm text-foreground">{label}</span>
        )}
      </label>
    );
  },
);

Switch.displayName = 'Switch';