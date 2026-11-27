import * as React from 'react';
import { cn } from './cn';

export interface IconButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'destructive' | 'ghost' | 'outline';
  size?: 'sm' | 'md' | 'lg' | 'icon';
  'aria-label': string;
  loading?: boolean;
}

const iconButtonVariants = {
  base: 'inline-flex items-center justify-center font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:pointer-events-none disabled:opacity-50',
  variants: {
    primary: 'bg-primary text-on-primary hover:bg-primary/90 shadow-1',
    secondary: 'bg-secondary text-on-secondary hover:bg-secondary/80 shadow-1',
    destructive: 'bg-destructive text-on-destructive hover:bg-destructive/90 shadow-1',
    ghost: 'hover:bg-accent hover:text-on-accent',
    outline: 'border border-border bg-transparent hover:bg-accent hover:text-on-accent',
  },
  sizes: {
    sm: 'h-8 w-8 min-h-[44px] min-w-[44px] rounded-md',
    md: 'h-10 w-10 min-h-[44px] min-w-[44px] rounded-md',
    lg: 'h-12 w-12 min-h-[44px] min-w-[44px] rounded-lg',
    icon: 'h-10 w-10 min-h-[44px] min-w-[44px] rounded-md',
  },
};

export const IconButton = React.forwardRef<HTMLButtonElement, IconButtonProps>(
  (
    {
      className,
      variant = 'ghost',
      size = 'icon',
      'aria-label': ariaLabel,
      loading = false,
      disabled,
      children,
      ...props
    },
    ref,
  ) => {
    const isDisabled = disabled || loading;

    if (!ariaLabel) {
      console.warn('IconButton requires an aria-label prop for accessibility');
    }

    return (
      <button
        ref={ref}
        className={cn(
          iconButtonVariants.base,
          iconButtonVariants.variants[variant],
          iconButtonVariants.sizes[size],
          className,
        )}
        disabled={isDisabled}
        aria-busy={loading}
        aria-label={ariaLabel}
        {...props}
      >
        {loading ? (
          <svg
            className="animate-spin h-4 w-4"
            xmlns="http://www.w3.org/2000/svg"
            fill="none"
            viewBox="0 0 24 24"
            aria-hidden="true"
          >
            <circle
              className="opacity-25"
              cx="12"
              cy="12"
              r="10"
              stroke="currentColor"
              strokeWidth="4"
            />
            <path
              className="opacity-75"
              fill="currentColor"
              d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
            />
          </svg>
        ) : (
          children
        )}
      </button>
    );
  },
);

IconButton.displayName = 'IconButton';