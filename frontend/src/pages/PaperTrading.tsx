import '@/features/trading/trading.css';
import { TradeModeBadge } from '@/features/trading/tradeLabels';

import { useLayoutEffect, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useAppStore } from '@/stores/useAppStore';
import { Tabs, TabList, TabTrigger, TabContent } from '@/components/ui/tabs';
import { OrderTerminal } from '@/components/paper-trading/OrderTerminal';
import { PositionsTable } from '@/components/paper-trading/PositionsTable';
import { AnalyticsDashboard } from '@/components/paper-trading/AnalyticsDashboard';
import { TradeJournal } from '@/components/paper-trading/TradeJournal';
import { EquityCurve } from '@/components/paper-trading/EquityCurve';
import { CapitalManagement } from '@/components/paper-trading/CapitalManagement';
import { AutoTradeConfig } from '@/components/paper-trading/AutoTradeConfig';
import { Experiment } from '@/components/paper-trading/Experiment';
import { EligibleStocks } from '@/components/paper-trading/EligibleStocks';
import { PortfolioRiskPanel } from '@/features/trading/PortfolioRiskPanel';
import { JournalSummaryPanel } from '@/features/trading/JournalSummaryPanel';
import { BookOpen, TrendingUp, Activity, PieChart, Settings, Zap, Target } from 'lucide-react';

const PAPER_TRADING_TABS = [
  { id: 'orders', label: 'Orders', icon: Activity },
  { id: 'positions', label: 'Positions', icon: TrendingUp },
  { id: 'eligible', label: 'Eligible Stocks', icon: Target },
  { id: 'analytics', label: 'Analytics', icon: PieChart },
  { id: 'journal', label: 'Journal', icon: BookOpen },
  { id: 'equity', label: 'Equity Curve', icon: TrendingUp },
  { id: 'capital', label: 'Capital Mgmt', icon: Settings },
  { id: 'auto-trade', label: 'Auto Trade', icon: Zap },
  { id: 'experiment', label: 'Experiment', icon: Activity },
] as const;

export function PaperTrading() {
  const { subTab } = useParams<{ subTab?: string }>();
  const navigate = useNavigate();
  const { setActiveSubTab } = useAppStore();
  const activeTab = subTab || 'positions';
  const tabList = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const list = tabList.current;
    const tab = list?.querySelector('[aria-selected="true"]');
    if (!list || !tab) return;
    const viewport = list.getBoundingClientRect();
    const selected = tab.getBoundingClientRect();
    if (selected.left < viewport.left) list.scrollLeft += selected.left - viewport.left;
    else if (selected.right > viewport.right) list.scrollLeft += selected.right - viewport.right;
  }, [activeTab]);

  const handleTabChange = (tab: string) => {
    setActiveSubTab('paper-trading', tab);
    navigate(`/paper-trading/${tab}`);
  };

  return (
    <div className="trading-workspace flex flex-col h-full min-h-0 gap-4">
      {/* Header */}
      <div className="card-base p-4 shrink-0 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="h-10 w-10 rounded-lg bg-primary/10 text-primary flex items-center justify-center">
            <Activity className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-foreground">Paper Trading Simulator</h1>
            <p className="text-xs text-muted-foreground">Simulated orders and positions using market quotes.</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <TradeModeBadge mode="paper" />
        </div>
      </div>

      {/* Tabs */}
      <Tabs value={activeTab} onValueChange={handleTabChange} className="flex-1 min-h-0 flex flex-col">
        <TabList
          ref={tabList}
          className="tabs-list paper-trading-tabs mb-4 w-full min-w-0 max-w-full shrink-0 overflow-x-auto sm:w-fit"
          role="tablist"
          aria-label="Paper trading sections"
        >
          {PAPER_TRADING_TABS.map((tab) => (
            <TabTrigger
              key={tab.id}
              value={tab.id}
              className="tabs-trigger shrink-0 gap-1.5 whitespace-nowrap min-h-[44px] sm:min-h-0 px-3 py-2 sm:py-1.5 text-xs font-medium"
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
          <TabContent value="eligible" className="h-full overflow-y-auto" role="tabpanel">
            <EligibleStocks />
          </TabContent>
          <TabContent value="analytics" className="h-full overflow-y-auto pr-1 space-y-4" role="tabpanel">
            <PortfolioRiskPanel />
            <AnalyticsDashboard />
          </TabContent>
          <TabContent value="journal" className="h-full overflow-y-auto pr-1 space-y-4" role="tabpanel">
            <JournalSummaryPanel />
            <TradeJournal />
          </TabContent>
          <TabContent value="equity" className="h-full" role="tabpanel">
            <EquityCurve />
          </TabContent>
          <TabContent value="capital" className="h-full" role="tabpanel">
            <CapitalManagement />
          </TabContent>
          <TabContent value="auto-trade" className="h-full overflow-y-auto pr-1" role="tabpanel">
            <AutoTradeConfig />
          </TabContent>
          <TabContent value="experiment" className="h-full overflow-y-auto" role="tabpanel">
            {activeTab === 'experiment' && <Experiment />}
          </TabContent>
        </div>
      </Tabs>
    </div>
  );
}

export default PaperTrading;
