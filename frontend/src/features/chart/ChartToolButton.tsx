import type { ReactNode } from 'react';
import { Button, type ButtonProps } from '@/components/ui/button';
import { cn } from '@/components/ui/cn';
import { Tooltip } from '@/components/ui/tooltip';

interface ChartToolButtonProps extends Omit<ButtonProps, 'children' | 'size' | 'type' | 'variant'> {
  label: string;
  icon: ReactNode;
  side?: 'bottom' | 'right';
  shortcut?: string;
}

export function ChartToolButton({ label, icon, side = 'bottom', shortcut, className, ...props }: ChartToolButtonProps) {
  const active = props['aria-pressed'] === true || props['aria-expanded'] === true;

  return (
    <Tooltip content={shortcut ? `${label} (${shortcut})` : label} side={side}>
      <Button
        {...props}
        type="button"
        variant="ghost"
        size="icon"
        aria-label={label}
        aria-keyshortcuts={shortcut}
        className={cn('shrink-0', active ? 'bg-primary/10 text-primary' : 'text-muted-foreground', className)}
      >
        <span aria-hidden="true" className="[&>svg]:size-4">{icon}</span>
      </Button>
    </Tooltip>
  );
}
