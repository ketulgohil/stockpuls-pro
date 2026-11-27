'use client';

import * as React from 'react';
import { useAppStore } from '@/stores/useAppStore';
import { Tabs, TabList, TabTrigger, TabContent } from '@/components/ui/tabs';
import { OrderTerminal } from '@/components/paper-trading/OrderTerminal';
import { PositionsTable } from '@/components/paper-trading/PositionsTable';
import { AnalyticsDashboard } from '@/components/paper-trading/AnalyticsDashboard';
import { TradeJournal } from '@/components/paper-trading/TradeJournal';
import { EquityCurve } from '@/components/paper-trading/EquityCurve';
import { CapitalManagement } from '@/components/paper-trading/CapitalManagement';
import { AutoTradeConfig } from '@/components/paper-trading/AutoTradeConfig';
import { Badge } from '@/components/ui/badge';
import { BookOpen, TrendingUp, Activity, PieChart, Settings, Zap } from 'lucide-react';

const PAPER_TRADING_TABS = [
  { id: 'orders', label: 'Orders', icon: Activity },
  { id: 'positions', label: 'Positions', icon: TrendingUp },
  { id: 'analytics', label: 'Analytics', icon: PieChart },
  { id: 'journal', label: 'Journal', icon: BookOpen },
  { id: 'equity', label: 'Equity Curve', icon: TrendingUp },
  { id: 'capital', label: 'Capital Mgmt', icon: Settings },
  { id: 'auto-trade', label: 'Auto Trade', icon: Zap },
] as const;

export function PaperTrading() {
  const { activeSubTab, setActiveSubTab } = useAppStore();
  const [activeTab, setActiveTab] = React.useState(activeSubTab['paper-trading'] || 'positions');

  React.useEffect(() => {
    setActiveTab(activeSubTab['paper-trading'] || 'positions');
  }, [activeSubTab]);

  const handleTabChange = (tab: string) => {
    setActiveTab(tab);
    setActiveSubTab('paper-trading', tab);
  };

  return (
    <div className="flex flex-col h-full min-h-0 gap-4 p-4 stagger-children">
      {/* Header */}
      <div className="card-base p-4 shrink-0 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="h-10 w-10 rounded-lg bg-primary/10 text-primary flex items-center justify-center">
            <Activity className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-foreground">Paper Trading Simulator</h1>
            <p className="text-xs text-muted-foreground">Risk-free trading with real-time market data</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="info" size="sm" className="flex items-center gap-1">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-info opacity-75" />
              <span className="relative inline-flex rounded-full h-2 w-2 bg-info" />
            </span>
            SIMULATION MODE
          </Badge>
        </div>
      </div>

      {/* Tabs */}
      <Tabs value={activeTab} onValueChange={handleTabChange} className="flex-1 min-h-0 flex flex-col">
        <TabList
          className="tabs-list shrink-0 w-full sm:w-fit mx-auto sm:mx-0 mb-4"
          role="tablist"
        >
          {PAPER_TRADING_TABS.map((tab) => (
            <TabTrigger
              key={tab.id}
              value={tab.id}
              className="tabs-trigger px-3 py-1.5 text-xs font-medium gap-1.5"
              role="tab"
            >
              <tab.icon className="h-3.5 w-3.5" aria-hidden="true" />
              {tab.label}
            </TabTrigger>
          ))}
        </TabList>

        <div className="flex-1 min-h-0 overflow-hidden">
          <TabContent value="orders" className="h-full" role="tabpanel">
            <OrderTerminal />
          </TabContent>
          <TabContent value="positions" className="h-full" role="tabpanel">
            <PositionsTable />
          </TabContent>
          <TabContent value="analytics" className="h-full" role="tabpanel">
            <AnalyticsDashboard />
          </TabContent>
          <TabContent value="journal" className="h-full" role="tabpanel">
            <TradeJournal />
          </TabContent>
          <TabContent value="equity" className="h-full" role="tabpanel">
            <EquityCurve />
          </TabContent>
          <TabContent value="capital" className="h-full" role="tabpanel">
            <CapitalManagement />
          </TabContent>
          <TabContent value="auto-trade" className="h-full" role="tabpanel">
            <AutoTradeConfig />
          </TabContent>
        </div>
      </Tabs>
    </div>
  );
}

export default PaperTrading;