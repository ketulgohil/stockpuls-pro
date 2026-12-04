import type { CSSProperties } from 'react';

const palettes = {
  dark: {
    background: '#141411', surface: '#1B1A17', raised: '#24231F',
    text: '#F4F2ED', secondary: '#B2AFA8', divider: '#393730', outline: '#77746A',
    primary: '#BAADF4', onPrimary: '#161323', rising: '#69C5AC', falling: '#F49A94',
    warning: '#F1C477', info: '#A9BDE7', grid: '#302E29',
  },
  light: {
    background: '#F7F5EF', surface: '#FFFDFA', raised: '#F2EFE8',
    text: '#211E1B', secondary: '#5B574F', divider: '#DCD7CB', outline: '#837C70',
    primary: '#58429B', onPrimary: '#FFFFFF', rising: '#16735D', falling: '#A53939',
    warning: '#805200', info: '#345B96', grid: '#E9E5DA',
  },
} as const;

export type TerminalTheme = keyof typeof palettes;
export type ChartTheme = TerminalTheme;

export function chartPalette(theme: ChartTheme) {
  return palettes[theme];
}

export function chartThemeStyle(theme: ChartTheme): CSSProperties {
  const colors = chartPalette(theme);
  return {
    colorScheme: theme,
    '--color-background': colors.background,
    '--color-card': colors.surface,
    '--color-secondary': colors.raised,
    '--color-on-secondary': colors.text,
    '--color-ring': colors.primary,
    '--color-control-outline': colors.outline,
    '--color-chart-grid': colors.grid,
    '--color-chart-text': colors.text,
    '--color-chart-text-muted': colors.secondary,
    '--color-chart-bullish': colors.rising,
    '--color-chart-bearish': colors.falling,
    '--color-chart-warning': colors.warning,
    '--color-chart-info': colors.info,
    '--color-volume': `${colors.info}66`,
    '--color-muted': colors.raised,
    '--color-foreground': colors.text,
    '--color-card-foreground': colors.text,
    '--color-muted-foreground': colors.secondary,
    '--color-border': colors.divider,
    '--color-primary': colors.primary,
    '--color-on-primary': colors.onPrimary,
    '--color-accent': colors.primary,
    '--color-on-accent': colors.onPrimary,
    '--color-focus-ring': colors.primary,
    '--color-bullish': colors.rising,
    '--color-bearish': colors.falling,
    '--color-destructive': colors.falling,
    '--color-on-destructive': colors.surface,
    '--color-warning': colors.warning,
    '--color-info': colors.info,
    '--chart-control-outline': colors.outline,
  } as CSSProperties;
}
