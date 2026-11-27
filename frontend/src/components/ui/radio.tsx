import * as React from 'react';
import { cn } from './cn';

export interface RadioProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'type'> {
  label?: string;
}

const radioVariants = {
  base: 'relative h-4 w-4 shrink-0 appearance-none rounded-full border border-border bg-background checked:bg-primary checked:border-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:cursor-not-allowed disabled:opacity-50 transition-colors after:absolute after:top-1/2 after:left-1/2 after:-translate-x-1/2 after:-translate-y-1/2 after:h-1.5 after:w-1.5 after:rounded-full after:bg-on-primary after:opacity-0 after:transition-opacity checked:after:opacity-100',
};

export const Radio = React.forwardRef<HTMLInputElement, RadioProps>(
  (
    {
      className,
      label,
      disabled,
      id,
      ...props
    },
    ref,
  ) => {
    const generatedId = React.useId();
    const radioId = id || generatedId;

    return (
      <label
        className={cn(
          'inline-flex items-start gap-3 cursor-pointer',
          disabled && 'opacity-50 cursor-not-allowed',
        )}
      >
        <input
          ref={ref}
          type="radio"
          id={radioId}
          className={cn(radioVariants.base, className)}
          disabled={disabled}
          {...props}
        />
        {label && (
          <span
            className="text-sm text-foreground leading-none"
            style={{ marginTop: '2px' }}
          >
            {label}
          </span>
        )}
      </label>
    );
  },
);

Radio.displayName = 'Radio';

export interface RadioGroupProps {
  name: string;
  value?: string;
  onChange?: (value: string) => void;
  options: Array<{ value: string; label: string; disabled?: boolean }>;
  label?: string;
  orientation?: 'horizontal' | 'vertical';
  disabled?: boolean;
}

export function RadioGroup({
  name,
  value,
  onChange,
  options,
  label,
  orientation = 'vertical',
  disabled,
}: RadioGroupProps) {
  const groupRef = React.useRef<HTMLFieldSetElement>(null);
  const radioRefs = React.useRef<(HTMLInputElement | null)[]>([]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    const enabledRadios = Array.from(
      groupRef.current?.querySelectorAll<HTMLInputElement>(
        'input[type="radio"]:not(:disabled)',
      ) || [],
    );
    const currentIndex = enabledRadios.findIndex(
      (radio) => radio.checked || radio === document.activeElement,
    );
    let nextIndex = currentIndex;

    switch (e.key) {
      case 'ArrowRight':
      case 'ArrowDown':
        e.preventDefault();
        nextIndex = (currentIndex + 1) % enabledRadios.length;
        break;
      case 'ArrowLeft':
      case 'ArrowUp':
        e.preventDefault();
        nextIndex = (currentIndex - 1 + enabledRadios.length) % enabledRadios.length;
        break;
      case 'Home':
        e.preventDefault();
        nextIndex = 0;
        break;
      case 'End':
        e.preventDefault();
        nextIndex = enabledRadios.length - 1;
        break;
      default:
        return;
    }

    enabledRadios[nextIndex]?.focus();
    enabledRadios[nextIndex]?.click();
  };

  return (
    <fieldset
      ref={groupRef}
      className={cn(
        'space-y-2',
        orientation === 'horizontal' && 'flex flex-wrap gap-4',
      )}
      onKeyDown={handleKeyDown}
      role="radiogroup"
      aria-labelledby={label ? undefined : undefined}
    >
      {label && (
        <legend className="text-sm font-medium text-foreground">
          {label}
        </legend>
      )}
      <div
        className={cn(
          'space-y-2',
          orientation === 'horizontal' && 'flex flex-wrap gap-4',
        )}
      >
        {options.map((option, index) => (
          <Radio
            key={option.value}
            ref={(el) => { radioRefs.current[index] = el; }}
            name={name}
            value={option.value}
            checked={value === option.value}
            onChange={(e) => onChange?.(e.target.value)}
            disabled={disabled || option.disabled}
            label={option.label}
          />
        ))}
      </div>
    </fieldset>
  );
}