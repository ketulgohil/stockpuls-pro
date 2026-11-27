import * as React from 'react';
import { cn } from './cn';

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: 'default' | 'success' | 'warning' | 'destructive' | 'info';
  size?: 'sm' | 'md';
  dot?: boolean;
}

const badgeVariants = {
  base: 'inline-flex items-center gap-1.5 font-medium rounded-full border',
  variants: {
    default: 'bg-muted text-muted-foreground border-transparent',
    success: 'bg-bullish/10 text-bullish border-bullish/20',
    warning: 'bg-warning/10 text-warning border-warning/20',
    destructive: 'bg-destructive/10 text-destructive border-destructive/20',
    info: 'bg-info/10 text-info border-info/20',
  },
  sizes: {
    sm: 'px-2 py-0.5 text-xs',
    md: 'px-2.5 py-1 text-sm',
  },
};

export const Badge = React.forwardRef<HTMLSpanElement, BadgeProps>(
  (
    {
      className,
      variant = 'default',
      size = 'md',
      dot = false,
      children,
      ...props
    },
    ref,
  ) => {
    return (
      <span
        ref={ref}
        className={cn(
          badgeVariants.base,
          badgeVariants.variants[variant],
          badgeVariants.sizes[size],
          className,
        )}
        {...props}
      >
        {dot && (
          <span
            className={cn(
              'h-1.5 w-1.5 rounded-full flex-shrink-0',
              variant === 'default' && 'bg-muted-foreground',
              variant === 'success' && 'bg-bullish',
              variant === 'warning' && 'bg-warning',
              variant === 'destructive' && 'bg-destructive',
              variant === 'info' && 'bg-info',
            )}
            aria-hidden="true"
          />
        )}
        {children}
      </span>
    );
  },
);

Badge.displayName = 'Badge';