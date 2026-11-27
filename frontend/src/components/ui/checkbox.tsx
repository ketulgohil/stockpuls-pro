import * as React from 'react';
import { cn } from './cn';

export interface CheckboxProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'type'> {
  label?: string;
  indeterminate?: boolean;
}

const checkboxVariants = {
  base: 'relative h-4 w-4 shrink-0 appearance-none rounded-md border border-border bg-background checked:bg-primary checked:border-primary checked:text-on-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:cursor-not-allowed disabled:opacity-50 transition-colors',
};

export const Checkbox = React.forwardRef<HTMLInputElement, CheckboxProps>(
  (
    {
      className,
      label,
      indeterminate = false,
      disabled,
      id,
      ...props
    },
    ref,
  ) => {
    const generatedId = React.useId();
    const checkboxId = id || generatedId;
    const checkboxRef = React.useRef<HTMLInputElement>(null);

    React.useImperativeHandle(ref, () => checkboxRef.current!, []);

    React.useEffect(() => {
      if (checkboxRef.current) {
        checkboxRef.current.indeterminate = indeterminate;
      }
    }, [indeterminate]);

    return (
      <label
        className={cn(
          'inline-flex items-start gap-3 cursor-pointer',
          disabled && 'opacity-50 cursor-not-allowed',
        )}
      >
        <input
          ref={checkboxRef}
          type="checkbox"
          id={checkboxId}
          className={cn(checkboxVariants.base, className)}
          disabled={disabled}
          aria-checked={indeterminate ? 'mixed' : props.checked}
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

Checkbox.displayName = 'Checkbox';

export interface CheckboxGroupProps {
  name: string;
  options: Array<{ value: string; label: string; disabled?: boolean }>;
  value?: string[];
  onChange?: (value: string[]) => void;
  label?: string;
  orientation?: 'horizontal' | 'vertical';
  disabled?: boolean;
}

export function CheckboxGroup({
  name,
  options,
  value = [],
  onChange,
  label,
  orientation = 'vertical',
  disabled,
}: CheckboxGroupProps) {
  const handleChange = (optionValue: string, checked: boolean) => {
    const newValue = checked
      ? [...value, optionValue]
      : value.filter((v) => v !== optionValue);
    onChange?.(newValue);
  };

  const handleChangeRef = React.useCallback(handleChange, [value, onChange]);

  return (
    <fieldset
      className={cn(
        'space-y-2',
        orientation === 'horizontal' && 'flex flex-wrap gap-4',
      )}
      role="group"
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
        {options.map((option) => (
          <Checkbox
            key={option.value}
            name={name}
            value={option.value}
            checked={value.includes(option.value)}
            onChange={(e) => handleChangeRef(option.value, e.target.checked)}
            disabled={disabled || option.disabled}
            label={option.label}
          />
        ))}
      </div>
    </fieldset>
  );
}