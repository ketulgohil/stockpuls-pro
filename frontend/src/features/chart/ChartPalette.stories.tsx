import { useState } from 'react';
import type { Meta, StoryObj } from '@storybook/react-vite';
import { Button } from '@/components/ui/button';
import { Select } from '@/components/ui/select';
import { Tooltip } from '@/components/ui/tooltip';
import { Tabs, TabList, TabTrigger, TabContent } from '@/components/ui/tabs';
import { Input } from '@/components/ui/input';
import { chartThemeStyle } from '@/styles/terminalTheme';
import './workspace.css';
import '@/styles/globals.css';

const states = [
  ['Loading', 'Loading candles…', 'secondary'],
  ['Partial', 'Some quotes unavailable', 'warning'],
  ['Empty', 'No candles for this interval', 'secondary'],
  ['Stale', 'Stale quote', 'warning'],
  ['Closed', 'Market closed', 'secondary'],
  ['Offline', 'Connection lost', 'warning'],
  ['Permission error', 'Sign in to load My Watchlist', 'warning'],
  ['Rejected', 'Price alert rejected', 'warning'],
  ['Replay', 'Historical replay', 'info'],
] as const;

function FixtureTabs() {
  const [tab, setTab] = useState('quotes');
  return <Tabs value={tab} onValueChange={setTab}>
    <TabList aria-label="Fixture navigation"><TabTrigger value="quotes">Quotes</TabTrigger><TabTrigger value="alerts">Alerts</TabTrigger></TabList>
    <TabContent value="quotes"><p className="p-2 text-xs"><span className="text-bullish">+0.52%</span> <span className="text-bearish">−0.24%</span></p></TabContent>
    <TabContent value="alerts"><p className="p-2 text-xs">No alerts saved</p></TabContent>
  </Tabs>;
}

const meta = {
  title: 'StockPulse Pro/Chart palette',
  render: () => (
    <div className="grid gap-4 md:grid-cols-2">
      {(['dark', 'light'] as const).map(theme => (
        <section key={theme} style={chartThemeStyle(theme)} className="chart-workspace rounded-lg border border-border bg-background p-4">
          <h2 className="mb-4 text-lg font-semibold capitalize">{theme}</h2>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="primary">Create alert</Button>
            <Tooltip content="Reset the visible range"><Button variant="outline">Fit chart</Button></Tooltip>
            <Button disabled>Saving…</Button>
            <Input aria-label={`Instrument search in ${theme}`} placeholder="Find a symbol" />
            <Select aria-label={`Interval in ${theme}`} options={[{ label: '15 minutes', value: '15m' }]} defaultValue="15m" />
          </div>
          <FixtureTabs />
          <table className="mt-4 w-full divide-y divide-border text-sm">
            <thead><tr><th scope="col" className="text-left">State</th><th scope="col" className="text-left">Label</th></tr></thead>
            <tbody className="divide-y divide-border">
              {states.map(([state, label, tone]) => (
                <tr key={state}>
                  <th scope="row" className="py-2 text-left font-normal">{state}</th>
                  <td className={tone === 'warning' ? 'text-warning' : tone === 'info' ? 'text-info' : 'text-muted-foreground'}>{label}</td>
                </tr>
              ))}
              <tr><th scope="row" className="py-2 text-left font-normal">Retry</th><td><Button variant="outline">Retry history</Button></td></tr>
            </tbody>
          </table>
        </section>
      ))}
    </div>
  ),
} satisfies Meta;

export default meta;
export const ControlsAndDataStates: StoryObj<typeof meta> = {};
