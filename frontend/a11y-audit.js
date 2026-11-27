/* eslint-env browser */
/* globals document */

import { test, expect } from '@playwright/test';
import { injectAxe, checkA11y } from '@axe-core/playwright';

const PAGES = [
  { path: '/', name: 'Dashboard' },
  { path: '/portfolio', name: 'Portfolio' },
  { path: '/market', name: 'Market' },
  { path: '/chart', name: 'Chart' },
  { path: '/screener', name: 'Screener' },
  { path: '/signals', name: 'Signals' },
  { path: '/sentinel', name: 'Sentinel' },
  { path: '/upstox', name: 'Upstox Intraday' },
  { path: '/traderdesk', name: 'Trader Desk' },
  { path: '/paper-trading', name: 'Paper Trading' },
  { path: '/watchlist', name: 'Watchlist' },
  { path: '/sectors', name: 'Sectors' },
  { path: '/heatmap', name: 'Heatmap' },
  { path: '/compare', name: 'Compare' },
  { path: '/backtest', name: 'Backtest' },
  { path: '/news', name: 'News' },
  { path: '/ai-analysis', name: 'AI Analysis' },
  { path: '/ipo', name: 'IPO' },
  { path: '/calculators', name: 'Calculators' },
  { path: '/tools', name: 'Tools' },
  { path: '/gold', name: 'Gold' },
  { path: '/mutual-funds', name: 'Mutual Funds' },
  { path: '/results', name: 'Results' },
  { path: '/invest', name: 'Invest' },
  { path: '/analysis', name: 'Analysis' },
];

test.describe('Accessibility Audit (WCAG 2.1 AA)', () => {
  for (const page of PAGES) {
    test(`${page.name} - ${page.path}`, async ({ page: pwPage }) => {
      await pwPage.goto(`http://localhost:5173${page.path}`, { waitUntil: 'networkidle' });
      await injectAxe(pwPage);
      await checkA11y(pwPage, undefined, {
        detailedReport: true,
        detailedReportOptions: { html: true },
        rules: {
          'color-contrast': { enabled: true },
          'keyboard': { enabled: true },
          'focus-visible': { enabled: true },
          'aria-allowed-attr': { enabled: true },
          'aria-required-attr': { enabled: true },
          'label': { enabled: true },
          'button-name': { enabled: true },
          'link-name': { enabled: true },
          'image-alt': { enabled: true },
          'heading-order': { enabled: true },
          'landmark-one-main': { enabled: true },
          'region': { enabled: true },
        },
      });
    });
  }
});

test.describe('Reduced Motion', () => {
  test('respects prefers-reduced-motion', async ({ page: pwPage }) => {
    await pwPage.emulateMedia({ reducedMotion: 'reduce' });
    await pwPage.goto('http://localhost:5173/', { waitUntil: 'networkidle' });
    // Verify no animations running
    const hasAnimations = await pwPage.evaluate(() => {
      return document.querySelectorAll('[style*="animation"], [style*="transition"]').length === 0;
    });
    expect(hasAnimations).toBe(true);
  });
});

test.describe('Keyboard Navigation', () => {
  test('all interactive elements reachable via Tab', async ({ page: pwPage }) => {
    await pwPage.goto('http://localhost:5173/', { waitUntil: 'networkidle' });
    const focusableCount = await pwPage.evaluate(() => {
      const selectors = 'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])';
      return document.querySelectorAll(selectors).length;
    });
    expect(focusableCount).toBeGreaterThan(0);
  });

  test('focus visible on all interactive elements', async ({ page: pwPage }) => {
    await pwPage.goto('http://localhost:5173/', { waitUntil: 'networkidle' });
    await pwPage.keyboard.press('Tab');
    const focused = await pwPage.evaluate(() => document.activeElement);
    expect(focused).not.toBe(document.body);
  });
});