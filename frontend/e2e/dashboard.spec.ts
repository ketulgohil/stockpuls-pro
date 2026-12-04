import { test, expect } from '@playwright/test';

test.describe('Dashboard', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
    // Wait for the app to load
    await page.waitForLoadState('networkidle');
  });

  test('should load dashboard without errors', async ({ page }) => {
    // Check for console errors
    const errors: string[] = [];
    page.on('console', (msg) => {
      if (msg.type() === 'error') {
        errors.push(msg.text());
      }
    });

    await page.waitForLoadState('networkidle');

    // Filter out known harmless errors
    const criticalErrors = errors.filter(
      (e) => !e.includes('favicon') && !e.includes('devtools')
    );

    expect(criticalErrors).toHaveLength(0);
  });

  test('should display KPI cards', async ({ page }) => {
    // Check for KPI grid
    const kpiGrid = page.locator('.kpi-grid');
    await expect(kpiGrid).toBeVisible();

    // Check for at least 4 KPI cards
    const cards = kpiGrid.locator('.card-dashboard');
    await expect(cards).toHaveCount(4);
  });

  test('should display market movers table', async ({ page }) => {
    // Check for market movers card
    const moversCard = page.locator('text=Top Market Movers').first();
    await expect(moversCard).toBeVisible();

    // Check for table
    const table = page.locator('table.table-base');
    await expect(table).toBeVisible();

    // Check for table headers
    await expect(page.locator('th:has-text("Symbol")')).toBeVisible();
    await expect(page.locator('th:has-text("LTP")')).toBeVisible();
    await expect(page.locator('th:has-text("Change")')).toBeVisible();
    await expect(page.locator('th:has-text("Volume")')).toBeVisible();
    await expect(page.locator('th:has-text("Signal")')).toBeVisible();
  });

  test('should display sentinel live feed', async ({ page }) => {
    // Check for sentinel feed card
    const sentinelCard = page.locator('text=Sentinel Live Feed').first();
    await expect(sentinelCard).toBeVisible();

    // Check for alert items
    const alerts = page.locator('.p-md.rounded-lg.bg-muted\\/40');
    await expect(alerts.first()).toBeVisible();
  });

  test('should have working navigation sidebar', async ({ page }) => {
    // Check for sidebar
    const sidebar = page.locator('aside[role="navigation"]');
    await expect(sidebar).toBeVisible();

    // Check for main nav items
    await expect(page.locator('text=Dashboard')).toBeVisible();
    await expect(page.locator('text=Portfolio')).toBeVisible();
    await expect(page.locator('text=Market Pulse')).toBeVisible();
    await expect(page.locator('text=Live Chart')).toBeVisible();
  });

  test('should navigate to chart page', async ({ page }) => {
    // Click on chart nav item
    await page.click('a[href="/chart"]');

    // Wait for navigation
    await page.waitForURL('/chart');
    await page.waitForLoadState('networkidle');

    // Check for chart page elements
    await expect(page.locator('text=RELIANCE')).toBeVisible();
  });

  test('should navigate to portfolio page', async ({ page }) => {
    await page.click('a[href="/portfolio"]');
    await page.waitForURL('/portfolio');
    await page.waitForLoadState('networkidle');

    await expect(page.locator('text=Portfolio')).toBeVisible();
  });

  test('should have keyboard shortcuts accessible', async ({ page }) => {
    // Press ? to open help dialog
    await page.keyboard.press('?');

    // Check for help dialog
    const helpDialog = page.locator('text=Keyboard Shortcuts');
    await expect(helpDialog).toBeVisible();

    // Check for shortcuts
    await expect(page.locator('text=Toggle Sidebar')).toBeVisible();
    await expect(page.locator('text=Quick Search')).toBeVisible();

    // Close with Escape
    await page.keyboard.press('Escape');
    await expect(helpDialog).not.toBeVisible();
  });

  test('should open quick search with Cmd+K', async ({ page }) => {
    // Press Cmd+K (Meta+K on Mac, Control+K on others)
    await page.keyboard.press('Meta+K');

    // Check for search modal
    const searchModal = page.locator('input[placeholder*="Search symbols"]');
    await expect(searchModal).toBeVisible();

    // Close with Escape
    await page.keyboard.press('Escape');
    await expect(searchModal).not.toBeVisible();
  });
});

test.describe('Responsive Design', () => {
  test('should work on mobile viewport', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 667 });
    await page.goto('/');
    await page.waitForLoadState('networkidle');

    // Check mobile hamburger menu
    const hamburger = page.locator('button[aria-label="Open mobile navigation menu"]');
    await expect(hamburger).toBeVisible();

    // Open mobile menu
    await hamburger.click();

    // Check for mobile drawer
    const drawer = page.locator('aside[role="navigation"]');
    await expect(drawer).toBeVisible();
  });

  test('should work on tablet viewport', async ({ page }) => {
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto('/');
    await page.waitForLoadState('networkidle');

    // Sidebar should be visible on tablet
    const sidebar = page.locator('aside[role="navigation"]');
    await expect(sidebar).toBeVisible();
  });
});

test.describe('Accessibility', () => {
  test('should have skip to main content link', async ({ page }) => {
    await page.goto('/');

    // Tab to first focusable element
    await page.keyboard.press('Tab');

    // Check for skip link
    const skipLink = page.locator('a[href="#main-content"]');
    await expect(skipLink).toBeVisible();
  });

  test('should have proper heading hierarchy', async ({ page }) => {
    await page.goto('/');
    await page.waitForLoadState('networkidle');

    // Check for h1
    const h1 = page.locator('h1');
    await expect(h1).toBeVisible();

    // Check for h2/h3
    const headings = page.locator('h2, h3');
    await expect(headings.first()).toBeVisible();
  });

  test('should have proper ARIA labels', async ({ page }) => {
    await page.goto('/');
    await page.waitForLoadState('networkidle');

    // Check navigation has aria-label
    const nav = page.locator('nav[aria-label="Main navigation"]');
    await expect(nav).toBeVisible();

    // Check buttons have aria-labels
    const buttons = page.locator('button[aria-label]');
    await expect(buttons.first()).toBeVisible();
  });
});
test.describe('Sub-tab routing & paper trading flows', () => {
  test('deep-links to a paper-trading sub-tab and keeps URL in sync', async ({ page }) => {
    await page.goto('/paper-trading/orders');
    await page.waitForLoadState('networkidle');

    await expect(page).toHaveURL(/\/paper-trading\/orders$/);
    await expect(page.getByText('Order Terminal').first()).toBeVisible();

    await page.getByRole('tab', { name: 'Positions' }).click();
    await expect(page).toHaveURL(/\/paper-trading\/positions$/);
    await expect(page.getByText('No open positions')).toBeVisible();
  });

  test('places a market order and shows the resulting position', async ({ page }) => {
    await page.goto('/paper-trading/orders');
    await page.waitForLoadState('networkidle');

    const terminal = page.getByText('Order Terminal').first();
    await expect(terminal).toBeVisible();

    // Default symbol is reloaded from the bundled symbol list; submit the form.
    const submit = page.locator('button[type="submit"]').last();
    await expect(submit).toBeEnabled();
    await submit.click();

    await page.getByRole('tab', { name: 'Positions' }).click();
    await expect(page).toHaveURL(/\/paper-trading\/positions$/);
    await expect(page.getByText('No open positions')).toHaveCount(0);
  });

  test('falls back to reference news content when the API is unavailable', async ({ page }) => {
    await page.route('**/api/news', (route) => route.abort());
    await page.goto('/news');
    await page.waitForLoadState('networkidle');

    await expect(page.getByText('Financial News & Sentiment')).toBeVisible();
    await expect(page.locator('[class*="card"]').first()).toBeVisible();
  });
});
