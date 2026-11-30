import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

// Default locale - can be overridden by user preferences
export const DEFAULT_LOCALE = 'en-IN';
export const DEFAULT_CURRENCY = 'INR';

export interface FormatOptions {
  locale?: string;
  currency?: string;
}

export function formatCurrency(value: number, options: FormatOptions = {}): string {
  const { locale = DEFAULT_LOCALE, currency = DEFAULT_CURRENCY } = options;
  return new Intl.NumberFormat(locale, {
    style: 'currency',
    currency,
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  }).format(value);
}

export function formatNumber(value: number, options: FormatOptions = {}): string {
  const { locale = DEFAULT_LOCALE } = options;
  return new Intl.NumberFormat(locale, {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  }).format(value);
}

export function formatPercent(value: number): string {
  return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
}

export function formatDate(timestamp: number, options: FormatOptions = {}): string {
  const { locale = DEFAULT_LOCALE } = options;
  return new Date(timestamp).toLocaleDateString(locale, {
    day: '2-digit',
    month: 'short',
    year: '2-digit',
  });
}

export function formatTime(timestamp: number, options: FormatOptions = {}): string {
  const { locale = DEFAULT_LOCALE } = options;
  return new Date(timestamp).toLocaleTimeString(locale, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function formatDateTime(timestamp: number, options: FormatOptions = {}): string {
  const { locale = DEFAULT_LOCALE } = options;
  return new Date(timestamp).toLocaleString(locale, {
    day: '2-digit',
    month: 'short',
    year: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

// Compact number formatting (e.g., 1.2K, 1.5M, 2.3B)
export function formatCompactNumber(value: number, options: FormatOptions = {}): string {
  const { locale = DEFAULT_LOCALE } = options;
  return new Intl.NumberFormat(locale, {
    notation: 'compact',
    compactDisplay: 'short',
    minimumFractionDigits: 0,
    maximumFractionDigits: 1,
  }).format(value);
}

// Format for display in tables (right-aligned mono)
export function formatTableNumber(value: number, options: FormatOptions = {}): string {
  return formatNumber(value, options);
}

export function formatTableCurrency(value: number, options: FormatOptions = {}): string {
  return formatCurrency(value, options);
}

export function formatTablePercent(value: number): string {
  return formatPercent(value);
}