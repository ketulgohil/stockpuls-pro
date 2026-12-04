import { formatStockSymbol } from '@/lib/stockSymbol';
import { Link, useSearchParams } from 'react-router-dom';
import { FeedEntry, FeedStatus, FeedTime, formatFeedTime } from '@/features/feeds/FeedEntry';
import '@/features/feeds/feeds.css';
import { Tabs, TabList, TabTrigger } from '@/components/ui/tabs';

import { useState, useMemo } from 'react';
import { ShieldAlert, AlertTriangle, Zap, Search, X, Eye, Clock, Activity, Trash2, ChevronDown, ChevronUp, Check } from 'lucide-react';
import type { BadgeProps } from '@/components/ui/badge';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { cn } from '@/components/ui/cn';

type InvestigationStatus = 'active' | 'monitoring' | 'resolved' | 'escalated';
type AlertSeverity = 'critical' | 'high' | 'medium' | 'low' | 'info';
type TriggerStatus = 'armed' | 'fired' | 'cooldown' | 'disabled';

interface Investigation {
  id: string;
  title: string;
  description: string;
  status: InvestigationStatus;
  severity: AlertSeverity;
  symbol: string;
  triggeredAt: string;
  updatedAt: string;
  metrics: {
    confidence: number;
    anomalyScore: number;
    volumeSpike: number;
    priceImpact: number;
  };
  tags: string[];
}

interface RoutineTrigger {
  id: string;
  name: string;
  description: string;
  schedule: string;
  status: TriggerStatus;
  lastFired: string | null;
  nextRun: string;
  firedCount: number;
  condition: string;
}

interface Alert {
  id: string;
  title: string;
  message: string;
  severity: AlertSeverity;
  symbol: string | null;
  investigationId: string | null;
  triggeredAt: string;
  acknowledged: boolean;
  dismissed: boolean;
}

const SEVERITY_STYLES: Record<AlertSeverity, { badge: BadgeProps['variant']; color: string; icon: typeof AlertTriangle }> = {
  critical: { badge: 'destructive', color: 'text-destructive', icon: AlertTriangle },
  high: { badge: 'destructive', color: 'text-destructive', icon: AlertTriangle },
  medium: { badge: 'warning', color: 'text-warning', icon: AlertTriangle },
  low: { badge: 'info', color: 'text-info', icon: Activity },
  info: { badge: 'info', color: 'text-info', icon: Activity },
};

const STATUS_STYLES: Record<InvestigationStatus, { badge: BadgeProps['variant']; label: string }> = {
  active: { badge: 'destructive', label: 'Active' },
  monitoring: { badge: 'warning', label: 'Monitoring' },
  resolved: { badge: 'success', label: 'Resolved' },
  escalated: { badge: 'destructive', label: 'Escalated' },
};

const TRIGGER_STATUS_STYLES: Record<TriggerStatus, { badge: BadgeProps['variant']; label: string; icon: typeof Zap }> = {
  armed: { badge: 'success', label: 'Armed', icon: Zap },
  fired: { badge: 'destructive', label: 'Fired', icon: AlertTriangle },
  cooldown: { badge: 'warning', label: 'Cooldown', icon: Clock },
  disabled: { badge: 'default', label: 'Disabled', icon: X },
};

const MOCK_INVESTIGATIONS: Investigation[] = [
  {
    id: 'inv-001',
    title: 'Unusual Volume Spike - RELIANCE',
    description: 'Volume surged 340% above 20-day average with price breaking above key resistance at ₹2,950. Potential institutional accumulation detected.',
    status: 'active',
    severity: 'high',
    symbol: 'RELIANCE',
    triggeredAt: '2024-01-15T09:15:00Z',
    updatedAt: '2024-01-15T09:42:00Z',
    metrics: { confidence: 87, anomalyScore: 92, volumeSpike: 340, priceImpact: 2.15 },
    tags: ['volume', 'breakout', 'institutional'],
  },
  {
    id: 'inv-002',
    title: 'Order Book Imbalance - HDFCBANK',
    description: 'Bid-ask spread widened abnormally with 4:1 buy-side pressure. Large hidden orders detected on Level 2.',
    status: 'monitoring',
    severity: 'medium',
    symbol: 'HDFCBANK',
    triggeredAt: '2024-01-15T09:08:00Z',
    updatedAt: '2024-01-15T09:35:00Z',
    metrics: { confidence: 72, anomalyScore: 68, volumeSpike: 180, priceImpact: 0.95 },
    tags: ['orderbook', 'imbalance', 'hidden-orders'],
  },
  {
    id: 'inv-003',
    title: 'Dark Pool Activity - TCS',
    description: 'Significant block trades executed in dark pools at premium to VWAP. Possible informed trading ahead of earnings.',
    status: 'active',
    severity: 'critical',
    symbol: 'TCS',
    triggeredAt: '2024-01-15T08:55:00Z',
    updatedAt: '2024-01-15T09:40:00Z',
    metrics: { confidence: 91, anomalyScore: 95, volumeSpike: 220, priceImpact: 1.85 },
    tags: ['darkpool', 'block-trades', 'earnings'],
  },
  {
    id: 'inv-004',
    title: 'Correlation Breakdown - NIFTY Bank Components',
    description: 'Sector correlation dropped from 0.82 to 0.34. Individual stocks moving independently - potential rotation signal.',
    status: 'monitoring',
    severity: 'medium',
    symbol: 'BANKNIFTY',
    triggeredAt: '2024-01-15T08:30:00Z',
    updatedAt: '2024-01-15T09:20:00Z',
    metrics: { confidence: 65, anomalyScore: 71, volumeSpike: 95, priceImpact: 0.45 },
    tags: ['correlation', 'sector-rotation', 'divergence'],
  },
  {
    id: 'inv-005',
    title: 'Resolved: False Breakout - INFY',
    description: 'Initial breakout above ₹1,850 failed with volume drying up. Price reclaimed below resistance. Investigation closed.',
    status: 'resolved',
    severity: 'low',
    symbol: 'INFY',
    triggeredAt: '2024-01-15T08:10:00Z',
    updatedAt: '2024-01-15T09:00:00Z',
    metrics: { confidence: 45, anomalyScore: 38, volumeSpike: 120, priceImpact: -0.75 },
    tags: ['false-breakout', 'volume-dryup', 'resolved'],
  },
];

const MOCK_TRIGGERS: RoutineTrigger[] = [
  {
    id: 'trg-001',
    name: 'ORB Breakout Scanner',
    description: 'Scans NIFTY 500 for Opening Range Breakouts within first 30 minutes',
    schedule: 'Every trading day 09:15-09:45 IST',
    status: 'armed',
    lastFired: '2024-01-15T09:22:00Z',
    nextRun: '2024-01-16T09:15:00Z',
    firedCount: 247,
    condition: 'Price > ORB High + Volume > 1.5x Avg',
  },
  {
    id: 'trg-002',
    name: 'Volume Anomaly Detector',
    description: 'Real-time volume spike detection across all F&O stocks',
    schedule: 'Continuous (1-min intervals)',
    status: 'armed',
    lastFired: '2024-01-15T09:41:00Z',
    nextRun: '2024-01-15T09:42:00Z',
    firedCount: 1834,
    condition: 'Volume > 3x 20-min rolling avg + Price change > 1%',
  },
  {
    id: 'trg-003',
    name: 'Order Flow Imbalance Monitor',
    description: 'Tracks aggressive buy/sell pressure via market order flow',
    schedule: 'Continuous (5-sec intervals)',
    status: 'fired',
    lastFired: '2024-01-15T09:41:30Z',
    nextRun: '2024-01-15T09:41:35Z',
    firedCount: 45210,
    condition: 'Aggressive Buy/Sell Ratio > 3:1 or < 1:3',
  },
  {
    id: 'trg-004',
    name: 'Correlation Breakdown Alert',
    description: 'Monitors rolling 20-day correlation matrix for sector ETFs',
    schedule: 'Every 15 minutes during market hours',
    status: 'cooldown',
    lastFired: '2024-01-15T09:30:00Z',
    nextRun: '2024-01-15T09:45:00Z',
    firedCount: 89,
    condition: 'Avg sector correlation < 0.4 (threshold: 0.6)',
  },
  {
    id: 'trg-005',
    name: 'Dark Pool Block Trade Detector',
    description: 'Identifies large block trades in alternative trading systems',
    schedule: 'End of day reconciliation + real-time tape',
    status: 'armed',
    lastFired: '2024-01-15T09:05:00Z',
    nextRun: '2024-01-15T15:30:00Z',
    firedCount: 56,
    condition: 'Block size > ₹50Cr + Price > VWAP + 0.5%',
  },
  {
    id: 'trg-006',
    name: 'Gamma Exposure Flip Scanner',
    description: 'Detects dealer gamma flips from negative to positive (or vice versa)',
    schedule: 'Every hour during market hours',
    status: 'disabled',
    lastFired: null,
    nextRun: '2024-01-15T10:00:00Z',
    firedCount: 0,
    condition: 'Net Gamma crosses zero with OI change > 20%',
  },
];

const MOCK_ALERTS: Alert[] = [
  {
    id: 'alt-001',
    title: 'CRITICAL: Dark Pool Block Detected - TCS',
    message: '₹127Cr block trade executed at ₹4,135 (VWAP +1.2%). Possible pre-earnings positioning by institutional holder.',
    severity: 'critical',
    symbol: 'TCS',
    investigationId: 'inv-003',
    triggeredAt: '2024-01-15T09:40:12Z',
    acknowledged: false,
    dismissed: false,
  },
  {
    id: 'alt-002',
    title: 'HIGH: Volume Surge - RELIANCE',
    message: '340% volume spike on 5-min candle. Price broke ₹2,950 resistance with 2.15% gain. ORB breakout confirmed.',
    severity: 'high',
    symbol: 'RELIANCE',
    investigationId: 'inv-001',
    triggeredAt: '2024-01-15T09:22:45Z',
    acknowledged: true,
    dismissed: false,
  },
  {
    id: 'alt-003',
    title: 'MEDIUM: Order Book Imbalance - HDFCBANK',
    message: '4:1 buy-side pressure detected. Hidden bid orders of ~2.5L shares at ₹1,740-1,742 range.',
    severity: 'medium',
    symbol: 'HDFCBANK',
    investigationId: 'inv-002',
    triggeredAt: '2024-01-15T09:18:30Z',
    acknowledged: false,
    dismissed: false,
  },
  {
    id: 'alt-004',
    title: 'MEDIUM: Correlation Breakdown - BANKNIFTY',
    message: 'Sector correlation collapsed to 0.34. ICICIBANK +3.2%, SBIN +2.8%, KOTAKBANK -0.3%. Divergence confirmed.',
    severity: 'medium',
    symbol: 'BANKNIFTY',
    investigationId: 'inv-004',
    triggeredAt: '2024-01-15T09:15:00Z',
    acknowledged: false,
    dismissed: false,
  },
  {
    id: 'alt-005',
    title: 'INFO: Gamma Flip - NIFTY',
    message: 'Dealer gamma flipped from -₹2,400Cr to +₹1,800Cr at 18,400 strike. Potential squeeze setup developing.',
    severity: 'info',
    symbol: 'NIFTY',
    investigationId: null,
    triggeredAt: '2024-01-15T09:10:00Z',
    acknowledged: true,
    dismissed: false,
  },
  {
    id: 'alt-006',
    title: 'LOW: Resolved - False Breakout INFY',
    message: 'Breakout above ₹1,850 failed. Volume dried up 65%. Price reclaimed below resistance. Auto-resolved.',
    severity: 'low',
    symbol: 'INFY',
    investigationId: 'inv-005',
    triggeredAt: '2024-01-15T09:00:00Z',
    acknowledged: true,
    dismissed: true,
  },
  {
    id: 'alt-007',
    title: 'HIGH: Sweep Detection - ICICIBANK',
    message: 'Liquidity sweep at ₹1,240 low taken out stops. Immediate reversal +2.8%. Classic stop hunt pattern.',
    severity: 'high',
    symbol: 'ICICIBANK',
    investigationId: null,
    triggeredAt: '2024-01-15T08:58:00Z',
    acknowledged: false,
    dismissed: false,
  },
  {
    id: 'alt-008',
    title: 'MEDIUM: VWAP Reclaim - BHARTIARTL',
    message: 'Price reclaimed VWAP at ₹1,175 after 45-min deviation. Volume confirming. Mean reversion play.',
    severity: 'medium',
    symbol: 'BHARTIARTL',
    investigationId: null,
    triggeredAt: '2024-01-15T08:52:00Z',
    acknowledged: false,
    dismissed: false,
  },
];

const investigations = [...MOCK_INVESTIGATIONS].sort((a, b) => b.triggeredAt.localeCompare(a.triggeredAt) || a.id.localeCompare(b.id));
const triggers = MOCK_TRIGGERS;
const alerts = [...MOCK_ALERTS].sort((a, b) => b.triggeredAt.localeCompare(a.triggeredAt) || a.id.localeCompare(b.id));

export function Sentinel() {
  const [params, setParams] = useSearchParams();
  const requestedId = params.get('investigation');
  const [activeTab, setActiveTab] = useState<'investigations' | 'triggers' | 'alerts'>('investigations');
  const [dismissedAlertIds, setDismissedAlertIds] = useState(() => new Set(alerts.filter(alert => alert.dismissed).map(alert => alert.id)));
  const [acknowledgedAlertIds, setAcknowledgedAlertIds] = useState(() => new Set(alerts.filter(alert => alert.acknowledged).map(alert => alert.id)));
  const [expandedInvestigation, setExpandedInvestigation] = useState<string | null>(null);
  const currentTab = requestedId ? 'investigations' : activeTab;
  const currentInvestigation = requestedId ?? expandedInvestigation;

  function resetSamples() {
    setDismissedAlertIds(new Set(alerts.filter(alert => alert.dismissed).map(alert => alert.id)));
    setAcknowledgedAlertIds(new Set(alerts.filter(alert => alert.acknowledged).map(alert => alert.id)));
  }

  function handleAcknowledgeAlert(alertId: string) {
    setAcknowledgedAlertIds(previous => new Set([...previous, alertId]));
  }

  function handleDismissAlert(alertId: string) {
    const index = visibleAlerts.findIndex(alert => alert.id === alertId);
    const neighbor = visibleAlerts[index + 1] ?? visibleAlerts[index - 1];
    const focusTarget = neighbor ? document.getElementById(`dismiss-${neighbor.id}`) : document.getElementById('tab-alerts');
    focusTarget?.focus({ preventScroll: true });
    setDismissedAlertIds(previous => new Set([...previous, alertId]));
  }

  function selectTab(tab: string) {
    setActiveTab(tab as typeof activeTab);
    if (requestedId) setParams(previous => {
      const next = new URLSearchParams(previous);
      next.delete('investigation');
      return next;
    }, { replace: true });
  }

  function handleToggleInvestigation(id: string) {
    setExpandedInvestigation(currentInvestigation === id ? null : id);
    selectTab('investigations');
  }

  const visibleAlerts = useMemo(() =>
    alerts.filter(a => !dismissedAlertIds.has(a.id))
  , [dismissedAlertIds]);

  const unacknowledgedCount = visibleAlerts.filter(a => !acknowledgedAlertIds.has(a.id)).length;
  const activeInvestigations = investigations.filter(i => i.status === 'active' || i.status === 'monitoring').length;
  const armedTriggers = triggers.filter(t => t.status === 'armed').length;

  const tabs = [
    { id: 'investigations', label: 'Investigations', icon: Search, count: activeInvestigations },
    { id: 'triggers', label: 'Routine Triggers', icon: Zap, count: armedTriggers },
    { id: 'alerts', label: 'Alert Feed', icon: AlertTriangle, count: unacknowledgedCount },
  ] as const;

  return (
    <div className="feed-workspace space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <ShieldAlert className="h-6 w-6 text-info" aria-hidden="true" />
            Sentinel AI Desk
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Sample investigations, trigger schedules, and alerts. Acknowledgments and dismissals apply to this preview.
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <FeedStatus variant="info">Sample Sentinel feed</FeedStatus>
          <Button variant="outline" size="sm" onClick={resetSamples}>Reset sample alerts</Button>
        </div>
      </div>

      {/* Status Bar */}
      <Card className="card-dashboard">
        <CardBody className="p-4">
          <div className="flex flex-wrap items-center gap-lg md:gap-xl">
            <div className="flex items-center gap-sm">
              <span className="text-sm text-muted-foreground">Active Investigations</span>
              <Badge variant="destructive" dot className="text-sm font-mono">{activeInvestigations}</Badge>
            </div>
            <div className="flex items-center gap-sm">
              <span className="text-sm text-muted-foreground">Armed Triggers</span>
              <Badge variant="success" dot className="text-sm font-mono">{armedTriggers}</Badge>
            </div>
            <div className="flex items-center gap-sm">
              <span className="text-sm text-muted-foreground">Unacknowledged Alerts</span>
              <Badge variant={unacknowledgedCount > 0 ? 'warning' : 'success'} dot className="text-sm font-mono">{unacknowledgedCount}</Badge>
            </div>
          </div>
        </CardBody>
      </Card>

      <Tabs value={currentTab} onValueChange={selectTab} className="space-y-3">
        <TabList className="w-full" aria-label="Sentinel sections">
          {tabs.map(tab => <TabTrigger key={tab.id} value={tab.id} className="rounded-md">
            <tab.icon className="mr-1 h-4 w-4" aria-hidden="true" />
            {tab.label}{tab.count > 0 ? ` (${tab.count})` : ''}
          </TabTrigger>)}
        </TabList>
          {/* Investigations Panel */}
          {currentTab === 'investigations' && (
            <div id="panel-investigations" role="tabpanel" aria-labelledby="tab-investigations" className="space-y-md">
              {investigations.length === 0 ? (
                <Card className="card-dashboard">
                  <CardBody className="p-lg flex flex-col items-center justify-center py-12 text-center">
                    <Search className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
                    <p className="text-muted-foreground">No active investigations</p>
                    <p className="text-xs text-muted-foreground/70 mt-xs">No investigations in this sample</p>
                  </CardBody>
                </Card>
              ) : (
                investigations.map(inv => {
                  const statusStyle = STATUS_STYLES[inv.status];
                  const severityStyle = SEVERITY_STYLES[inv.severity];
                  const isExpanded = currentInvestigation === inv.id;
                  return <FeedEntry key={inv.id} instrument={inv.symbol} title={inv.title} reason={inv.description}
                    metadata={<><span>Sample triggered <FeedTime value={inv.triggeredAt} /></span>
                      <span>Sample updated <FeedTime value={inv.updatedAt} /></span></>}
                    status={<><FeedStatus variant={statusStyle.badge}>{statusStyle.label}</FeedStatus>
                      <FeedStatus variant={severityStyle.badge}>{inv.severity}</FeedStatus></>}
                    actions={<>
                      <Button variant="outline" size="sm" aria-expanded={isExpanded} aria-controls={`inv-details-${inv.id}`}
                        onClick={() => handleToggleInvestigation(inv.id)}>
                        {isExpanded ? <ChevronUp aria-hidden="true" /> : <ChevronDown aria-hidden="true" />}
                        {isExpanded ? 'Hide metrics' : 'Show metrics'}
                      </Button>
                      <Button variant="ghost" size="sm" asChild><Link to={`/chart?symbol=${inv.symbol}`}><Eye aria-hidden="true" /> View chart</Link></Button>
                    </>}>
                    <div id={`inv-details-${inv.id}`} hidden={!isExpanded} className="border-t border-border pt-2">
                      <dl className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
                        <div><dt className="text-muted-foreground">Sample confidence</dt><dd>{inv.metrics.confidence}%</dd></div>
                        <div><dt className="text-muted-foreground">Anomaly score</dt><dd>{inv.metrics.anomalyScore}</dd></div>
                        <div><dt className="text-muted-foreground">Volume spike</dt><dd>{inv.metrics.volumeSpike}%</dd></div>
                        <div><dt className="text-muted-foreground">Price impact</dt><dd>{inv.metrics.priceImpact.toFixed(2)}%</dd></div>
                      </dl>
                      <div className="mt-2 flex flex-wrap gap-1">{inv.tags.map(tag => <FeedStatus key={tag}>{tag}</FeedStatus>)}</div>
                    </div>
                  </FeedEntry>;
                })
              )}
            </div>
          )}

          {/* Routine Triggers Panel */}
          {currentTab === 'triggers' && (
            <div id="panel-triggers" role="tabpanel" aria-labelledby="tab-triggers" className="space-y-md">
              <Card className="card-dashboard">
                <CardHeader className="p-0 pb-lg px-lg">
                  <CardTitle className="text-base font-semibold flex items-center gap-sm">
                    <Zap className="h-4 w-4 text-warning" />
                    Routine Triggers ({triggers.filter(t => t.status === 'armed').length} armed)
                  </CardTitle>
                </CardHeader>
                <CardBody className="p-0">
                  <div className="divide-y divide-border/50">
                    {triggers.map((trigger) => {
                      const statusStyle = TRIGGER_STATUS_STYLES[trigger.status];

                      return (
                        <div
                          key={trigger.id}
                          className="p-lg hover:bg-muted/30 transition-colors"
                        >
                          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
                            <div className="flex items-center gap-md">
                              <div className={cn('w-10 h-10 rounded-lg flex items-center justify-center flex-shrink-0', `bg-${statusStyle.badge}/10`)}>
                                <statusStyle.icon className={cn('h-5 w-5', statusStyle.badge === 'success' ? 'text-bullish' : statusStyle.badge === 'destructive' ? 'text-destructive' : 'text-warning')} aria-hidden="true" />
                              </div>
                              <div>
                                <div className="flex items-center gap-sm flex-wrap">
                                  <span className="font-semibold text-foreground">{trigger.name}</span>
                                  <Badge variant={statusStyle.badge} size="sm" dot>{statusStyle.label}</Badge>
                                </div>
                                <p className="text-sm text-muted-foreground mt-xs">{trigger.description}</p>
                              </div>
                            </div>
                            <div className="flex flex-col items-end sm:items-end gap-xs text-right min-w-[200px]">
                              <div className="flex items-center gap-sm text-xs text-muted-foreground">
                                <Clock className="h-3 w-3" aria-hidden="true" />
                                <span>{trigger.schedule}</span>
                              </div>
                              <div className="flex items-center gap-sm text-xs">
                                <span className="text-muted-foreground">Last:</span>
                                <span className="font-mono text-foreground">{trigger.lastFired ? formatFeedTime(trigger.lastFired) : 'Never'}</span>
                              </div>
                              <div className="flex items-center gap-sm text-xs">
                                <span className="text-muted-foreground">Next:</span>
                                <span className="font-mono text-foreground">{formatFeedTime(trigger.nextRun)}</span>
                              </div>
                              <div className="flex items-center gap-sm text-xs">
                                <span className="text-muted-foreground">Fired:</span>
                                <Badge variant="default" size="sm" className="font-mono">{trigger.firedCount}</Badge>
                              </div>
                            </div>
                          </div>
                          <div className="mt-md pt-md border-t border-border/50">
                            <p className="text-xs text-muted-foreground font-mono bg-muted/50 px-2 py-1 rounded">{trigger.condition}</p>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </CardBody>
              </Card>
            </div>
          )}

          {/* Alert Feed Panel */}
          {currentTab === 'alerts' && (
            <div id="panel-alerts" role="tabpanel" aria-labelledby="tab-alerts" className="space-y-md">
              {visibleAlerts.length === 0 ? (
                <Card className="card-dashboard">
                  <CardBody className="p-lg flex flex-col items-center justify-center py-12 text-center">
                    <AlertTriangle className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
                    <p className="text-muted-foreground">No active alerts</p>
                    <p className="text-xs text-muted-foreground/70 mt-xs">Reset the sample to restore dismissed alerts.</p>
                  </CardBody>
                </Card>
              ) : (
                <Card className="card-dashboard">
                  <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
                    <CardTitle className="text-base font-semibold flex items-center gap-sm">
                      <AlertTriangle className="h-4 w-4 text-warning" />
                      Alert Feed ({visibleAlerts.length})
                    </CardTitle>
                    <Button variant="outline" size="sm" aria-disabled={unacknowledgedCount === 0} onClick={() => {
                      if (unacknowledgedCount) setAcknowledgedAlertIds(previous => new Set([...previous, ...visibleAlerts.map(alert => alert.id)]));
                    }}>Acknowledge all</Button>
                  </CardHeader>
                  <CardBody className="p-0 max-h-[600px] overflow-y-auto">
                    <div className="space-y-2">
                      {visibleAlerts.map(alert => {
                        const severityStyle = SEVERITY_STYLES[alert.severity];
                        const acknowledged = acknowledgedAlertIds.has(alert.id);
                        return <FeedEntry key={alert.id} instrument={alert.symbol ?? undefined} title={alert.title} reason={alert.message}
                          metadata={<><span>Sample triggered</span><FeedTime value={alert.triggeredAt} /></>}
                          status={<><FeedStatus variant={severityStyle.badge}>{alert.severity}</FeedStatus>
                            <FeedStatus variant={acknowledged ? 'default' : 'warning'}>{acknowledged ? 'Acknowledged' : 'Unacknowledged'}</FeedStatus></>}
                          actions={<>
                            <Button variant="outline" size="sm" aria-disabled={acknowledged} onClick={() => { if (!acknowledged) handleAcknowledgeAlert(alert.id); }}>
                              <Check aria-hidden="true" /> {acknowledged ? 'Acknowledged' : 'Acknowledge'}
                            </Button>
                            {alert.investigationId && <Button variant="ghost" size="sm" asChild>
                              <Link to={`/sentinel?investigation=${alert.investigationId}`}>Open investigation</Link>
                            </Button>}
                            <Button id={`dismiss-${alert.id}`} variant="ghost" size="sm" aria-label={`Dismiss ${formatStockSymbol(alert.symbol ?? 'sample')} alert`}
                              onClick={() => handleDismissAlert(alert.id)}><Trash2 aria-hidden="true" /> Dismiss</Button>
                          </>}
                        />;
                      })}
                    </div>
                  </CardBody>
                </Card>
              )}
            </div>
          )}
      </Tabs>
    </div>
  );
}

export default Sentinel;