/**
 * Formatters Hook - Provides locale-aware formatting functions
 * Uses user preferences from app store
 */

import {
  formatCurrency,
  formatNumber,
  formatPercent,
  formatDate,
  formatTime,
  formatDateTime,
  formatCompactNumber,
  formatTableNumber,
  formatTableCurrency,
  formatTablePercent,
  type FormatOptions,
  DEFAULT_LOCALE,
  DEFAULT_CURRENCY,
} from '@/components/ui/cn';

export function useFormatters() {
  // In the future, this could come from user preferences in app store
  // For now, use default locale
  const locale = DEFAULT_LOCALE;
  const currency = DEFAULT_CURRENCY;

  const formatters = {
    currency: (value: number, options?: FormatOptions) =>
      formatCurrency(value, { locale, currency, ...options }),

    number: (value: number, options?: FormatOptions) =>
      formatNumber(value, { locale, ...options }),

    percent: formatPercent,

    date: (timestamp: number, options?: FormatOptions) =>
      formatDate(timestamp, { locale, ...options }),

    time: (timestamp: number, options?: FormatOptions) =>
      formatTime(timestamp, { locale, ...options }),

    dateTime: (timestamp: number, options?: FormatOptions) =>
      formatDateTime(timestamp, { locale, ...options }),

    compact: (value: number, options?: FormatOptions) =>
      formatCompactNumber(value, { locale, ...options }),

    table: {
      number: (value: number, options?: FormatOptions) =>
        formatTableNumber(value, { locale, ...options }),

      currency: (value: number, options?: FormatOptions) =>
        formatTableCurrency(value, { locale, currency, ...options }),

      percent: formatTablePercent,
    },
  };

  return formatters;
}

// Standalone functions for use outside React components
export const formatters = {
  currency: (value: number, options?: FormatOptions) =>
    formatCurrency(value, { locale: DEFAULT_LOCALE, currency: DEFAULT_CURRENCY, ...options }),

  number: (value: number, options?: FormatOptions) =>
    formatNumber(value, { locale: DEFAULT_LOCALE, ...options }),

  percent: formatPercent,

  date: (timestamp: number, options?: FormatOptions) =>
    formatDate(timestamp, { locale: DEFAULT_LOCALE, ...options }),

  time: (timestamp: number, options?: FormatOptions) =>
    formatTime(timestamp, { locale: DEFAULT_LOCALE, ...options }),

  dateTime: (timestamp: number, options?: FormatOptions) =>
    formatDateTime(timestamp, { locale: DEFAULT_LOCALE, ...options }),

  compact: (value: number, options?: FormatOptions) =>
    formatCompactNumber(value, { locale: DEFAULT_LOCALE, ...options }),

  table: {
    number: (value: number, options?: FormatOptions) =>
      formatTableNumber(value, { locale: DEFAULT_LOCALE, ...options }),

    currency: (value: number, options?: FormatOptions) =>
      formatTableCurrency(value, { locale: DEFAULT_LOCALE, currency: DEFAULT_CURRENCY, ...options }),

    percent: formatTablePercent,
  },
};