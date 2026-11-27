'use client';

import { useState, useCallback, useMemo, useEffect } from 'react';
import { ShieldAlert, AlertTriangle, Zap, Search, X, Loader2, Eye, Clock, Activity, Trash2, ChevronDown, ChevronUp, Check } from 'lucide-react';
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

const formatTime = (timestamp: string): string => {
  const date = new Date(timestamp);
  return date.toLocaleTimeString('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
};

const formatDateTime = (timestamp: string): string => {
  const date = new Date(timestamp);
  return date.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
};

export function Sentinel() {
  const [activeTab, setActiveTab] = useState<'investigations' | 'triggers' | 'alerts'>('investigations');
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [investigations, setInvestigations] = useState<Investigation[]>([]);
  const [triggers, setTriggers] = useState<RoutineTrigger[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [dismissedAlertIds, setDismissedAlertIds] = useState<Set<string>>(new Set());
  const [acknowledgedAlertIds, setAcknowledgedAlertIds] = useState<Set<string>>(new Set());
  const [expandedInvestigation, setExpandedInvestigation] = useState<string | null>(null);

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      await new Promise((resolve) => setTimeout(resolve, 500));
      setInvestigations(MOCK_INVESTIGATIONS);
      setTriggers(MOCK_TRIGGERS);
      setAlerts(MOCK_ALERTS);
      setDismissedAlertIds(new Set(MOCK_ALERTS.filter(a => a.dismissed).map(a => a.id)));
      setAcknowledgedAlertIds(new Set(MOCK_ALERTS.filter(a => a.acknowledged).map(a => a.id)));
    } catch {
      setError('Failed to load Sentinel data. Please try again.');
      setInvestigations([]);
      setTriggers([]);
      setAlerts([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const handleDismissAlert = useCallback((alertId: string) => {
    setDismissedAlertIds(prev => new Set([...prev, alertId]));
  }, []);

  const handleAcknowledgeAlert = useCallback((alertId: string) => {
    setAcknowledgedAlertIds(prev => new Set([...prev, alertId]));
  }, []);

  const handleToggleInvestigation = useCallback((invId: string) => {
    setExpandedInvestigation(prev => prev === invId ? null : invId);
  }, []);

  const visibleAlerts = useMemo(() =>
    alerts.filter(a => !dismissedAlertIds.has(a.id))
  , [alerts, dismissedAlertIds]);

  const unacknowledgedCount = visibleAlerts.filter(a => !acknowledgedAlertIds.has(a.id)).length;
  const activeInvestigations = investigations.filter(i => i.status === 'active' || i.status === 'monitoring').length;
  const armedTriggers = triggers.filter(t => t.status === 'armed').length;

  const tabs = [
    { id: 'investigations', label: 'Investigations', icon: Search, count: activeInvestigations },
    { id: 'triggers', label: 'Routine Triggers', icon: Zap, count: armedTriggers },
    { id: 'alerts', label: 'Alert Feed', icon: AlertTriangle, count: unacknowledgedCount },
  ] as const;

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <ShieldAlert className="h-6 w-6 text-info" aria-hidden="true" />
            Sentinel AI Desk
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Autonomous market anomaly investigator, sweep detection, order-book imbalance tracker, and risk sentry
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Badge variant="info" className="text-xs">
            AI AUTONOMOUS
          </Badge>
          <Button variant="outline" size="sm" onClick={fetchData} disabled={isLoading}>
            <Loader2 className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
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
            <div className="flex items-center gap-sm ml-auto">
              <span className="text-xs text-muted-foreground font-mono">Last update: {formatTime(new Date().toISOString())}</span>
              <Activity className="h-3 w-3 text-bullish animate-pulse" aria-hidden="true" />
            </div>
          </div>
        </CardBody>
      </Card>

      {/* Tab Navigation */}
      <Card className="card-dashboard">
        <CardBody className="p-0">
          <div className="flex border-b border-border" role="tablist" aria-label="Sentinel sections">
            {tabs.map((tab) => (
              <Button
                key={tab.id}
                variant={activeTab === tab.id ? 'primary' : 'ghost'}
                size="sm"
                onClick={() => setActiveTab(tab.id)}
                className="rounded-none border-0 hover:bg-muted/50 transition-colors relative"
                role="tab"
                aria-selected={activeTab === tab.id}
                aria-controls={`panel-${tab.id}`}
              >
                <tab.icon className="h-4 w-4" aria-hidden="true" />
                <span className="hidden sm:inline">{tab.label}</span>
                {tab.count > 0 && (
                  <Badge
                    variant={activeTab === tab.id ? 'warning' : 'destructive'}
                    size="sm"
                    className="ml-1.5 -mt-0.5"
                  >
                    {tab.count}
                  </Badge>
                )}
              </Button>
            ))}
          </div>
        </CardBody>
      </Card>

      {/* Tab Panels */}
      {error ? (
        <Card className="card-dashboard">
          <CardBody className="p-lg flex flex-col items-center justify-center py-12 text-center">
            <div className="text-destructive mb-sm" role="alert">
              <svg className="h-10 w-10 mx-auto" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
              </svg>
            </div>
            <p className="text-foreground mb-md">{error}</p>
            <Button variant="outline" size="sm" onClick={fetchData}>Retry</Button>
          </CardBody>
        </Card>
      ) : isLoading ? (
        <Card className="card-dashboard">
          <CardBody className="p-lg">
            <div className="space-y-md" role="status" aria-label="Loading Sentinel data">
              {[...Array(3)].map((_, i) => (
                <div key={i} className="p-lg border border-border/50 rounded-lg animate-pulse space-y-sm">
                  <div className="flex items-center justify-between">
                    <div className="h-5 w-48 skeleton rounded" />
                    <div className="h-6 w-24 skeleton rounded-full" />
                  </div>
                  <div className="h-4 w-3/4 skeleton rounded" />
                  <div className="h-4 w-1/2 skeleton rounded" />
                </div>
              ))}
            </div>
          </CardBody>
        </Card>
      ) : (
        <>
          {/* Investigations Panel */}
          {activeTab === 'investigations' && (
            <div id="panel-investigations" role="tabpanel" aria-labelledby="investigations-tab" className="space-y-md">
              {investigations.length === 0 ? (
                <Card className="card-dashboard">
                  <CardBody className="p-lg flex flex-col items-center justify-center py-12 text-center">
                    <Search className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
                    <p className="text-muted-foreground">No active investigations</p>
                    <p className="text-xs text-muted-foreground/70 mt-xs">All clear — Sentinel is monitoring</p>
                  </CardBody>
                </Card>
              ) : (
                investigations.map((inv) => {
                  const statusStyle = STATUS_STYLES[inv.status];
                  const severityStyle = SEVERITY_STYLES[inv.severity];
                  const isExpanded = expandedInvestigation === inv.id;

                  return (
                    <Card
                      key={inv.id}
                      className={cn('card-dashboard transition-all duration-base', isExpanded && 'ring-1 ring-primary/30')}
                    >
                      <CardHeader className="p-0 pb-lg px-lg">
                        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-md">
                          <div className="flex items-center gap-md">
                            <div className={cn('w-10 h-10 rounded-lg flex items-center justify-center flex-shrink-0', `bg-${severityStyle.badge}/10`)}>
                              <severityStyle.icon className={cn('h-5 w-5', severityStyle.color)} aria-hidden="true" />
                            </div>
                            <div>
                              <div className="flex items-center gap-sm flex-wrap">
                                <span className="font-semibold text-foreground font-mono text-lg">{inv.symbol}</span>
                                <Badge variant={statusStyle.badge} size="sm" dot>{statusStyle.label}</Badge>
                                <Badge variant={severityStyle.badge} size="sm">{inv.severity.toUpperCase()}</Badge>
                                {inv.tags.map(tag => (
                                  <Badge key={tag} variant="default" size="sm" className="text-[10px]">{tag}</Badge>
                                ))}
                              </div>
                              <h3 className="text-base font-medium text-foreground mt-sm">{inv.title}</h3>
                            </div>
                          </div>
                          <div className="flex flex-col items-end sm:items-end gap-xs text-right">
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => handleToggleInvestigation(inv.id)}
                              aria-expanded={isExpanded}
                              aria-controls={`inv-details-${inv.id}`}
                            >
                              {isExpanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                            </Button>
                            <span className="text-[10px] text-muted-foreground font-mono">
                              Updated: {formatTime(inv.updatedAt)}
                            </span>
                          </div>
                        </div>
                      </CardHeader>

                      <div id={`inv-details-${inv.id}`} className={cn('overflow-hidden transition-all duration-base', isExpanded ? 'max-h-96 opacity-100' : 'max-h-0 opacity-0')}>
                        <CardBody className="p-0 px-lg pb-lg space-y-md border-t border-border/50">
                          <p className="text-sm text-muted-foreground leading-relaxed">{inv.description}</p>

                          <div className="grid grid-cols-2 md:grid-cols-4 gap-md pt-sm border-t border-border/50">
                            <div>
                              <p className="text-[11px] text-muted-foreground uppercase tracking-wide">Confidence</p>
                              <p className="font-mono font-semibold text-foreground">{inv.metrics.confidence}%</p>
                            </div>
                            <div>
                              <p className="text-[11px] text-muted-foreground uppercase tracking-wide">Anomaly Score</p>
                              <p className="font-mono font-semibold text-foreground">{inv.metrics.anomalyScore}</p>
                            </div>
                            <div>
                              <p className="text-[11px] text-muted-foreground uppercase tracking-wide">Volume Spike</p>
                              <p className="font-mono font-semibold text-bullish">{inv.metrics.volumeSpike}%</p>
                            </div>
                            <div>
                              <p className="text-[11px] text-muted-foreground uppercase tracking-wide">Price Impact</p>
                              <p className={cn('font-mono font-semibold', inv.metrics.priceImpact >= 0 ? 'text-bullish' : 'text-bearish')}>
                                {inv.metrics.priceImpact >= 0 ? '+' : ''}{inv.metrics.priceImpact.toFixed(2)}%
                              </p>
                            </div>
                          </div>

                          <div className="flex items-center gap-sm pt-sm">
                            <Button variant="outline" size="sm" asChild>
                              <a href={`/chart?symbol=${inv.symbol}`}>
                                <Eye className="h-3.5 w-3.5 mr-1" />
                                View Chart
                              </a>
                            </Button>
                            <Button variant="ghost" size="sm" asChild>
                              <a href={`/analysis?investigation=${inv.id}`}>
                                <Search className="h-3.5 w-3.5 mr-1" />
                                Deep Dive
                              </a>
                            </Button>
                                                      </div>
                        </CardBody>
                      </div>
                    </Card>
                  );
                })
              )}
            </div>
          )}

          {/* Routine Triggers Panel */}
          {activeTab === 'triggers' && (
            <div id="panel-triggers" role="tabpanel" aria-labelledby="triggers-tab" className="space-y-md">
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
                                <span className="font-mono text-foreground">{trigger.lastFired ? formatTime(trigger.lastFired) : 'Never'}</span>
                              </div>
                              <div className="flex items-center gap-sm text-xs">
                                <span className="text-muted-foreground">Next:</span>
                                <span className="font-mono text-foreground">{formatTime(trigger.nextRun)}</span>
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
          {activeTab === 'alerts' && (
            <div id="panel-alerts" role="tabpanel" aria-labelledby="alerts-tab" className="space-y-md">
              {visibleAlerts.length === 0 ? (
                <Card className="card-dashboard">
                  <CardBody className="p-lg flex flex-col items-center justify-center py-12 text-center">
                    <AlertTriangle className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
                    <p className="text-muted-foreground">No active alerts</p>
                    <p className="text-xs text-muted-foreground/70 mt-xs">All caught up — Sentinel is watching</p>
                  </CardBody>
                </Card>
              ) : (
                <Card className="card-dashboard">
                  <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
                    <CardTitle className="text-base font-semibold flex items-center gap-sm">
                      <AlertTriangle className="h-4 w-4 text-warning" />
                      Alert Feed ({visibleAlerts.length})
                    </CardTitle>
                    {unacknowledgedCount > 0 && (
                      <Button variant="outline" size="sm" onClick={() =>
                        visibleAlerts.forEach(a => handleAcknowledgeAlert(a.id))
                      }>
                        Acknowledge All
                      </Button>
                    )}
                  </CardHeader>
                  <CardBody className="p-0 max-h-[600px] overflow-y-auto">
                    <div className="divide-y divide-border/50">
                      {visibleAlerts.map((alert) => {
                        const severityStyle = SEVERITY_STYLES[alert.severity];
                        const isAcknowledged = acknowledgedAlertIds.has(alert.id);

                        return (
                          <div
                            key={alert.id}
                            className={cn('p-lg hover:bg-muted/30 transition-colors', isAcknowledged && 'opacity-60')}
                          >
                            <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-md">
                              <div className="flex items-start gap-md flex-1 min-w-0">
                                <div className={cn('w-10 h-10 rounded-lg flex items-center justify-center flex-shrink-0 mt-0.5', `bg-${severityStyle.badge}/10`)}>
                                  <severityStyle.icon className={cn('h-5 w-5', severityStyle.color)} aria-hidden="true" />
                                </div>
                                <div className="min-w-0">
                                  <div className="flex items-center gap-sm flex-wrap">
                                    <span className="font-semibold text-foreground truncate">{alert.title}</span>
                                    <Badge variant={severityStyle.badge} size="sm" dot>{alert.severity.toUpperCase()}</Badge>
                                    {alert.symbol && (
                                      <Badge variant="default" size="sm" className="font-mono">{alert.symbol}</Badge>
                                    )}
                                    {!isAcknowledged && (
                                      <Badge variant="warning" size="sm" className="text-[10px]">NEW</Badge>
                                    )}
                                  </div>
                                  <p className="text-sm text-muted-foreground mt-sm leading-relaxed">{alert.message}</p>
                                  <div className="flex items-center gap-md mt-sm text-xs text-muted-foreground">
                                    <span className="font-mono">{formatDateTime(alert.triggeredAt)}</span>
                                    {alert.investigationId && (
                                      <span className="flex items-center gap-1">
                                        <Search className="h-3 w-3" aria-hidden="true" />
                                        <Button variant="ghost" size="sm" className="p-0 h-auto text-xs text-info hover:text-info/80" asChild>
                                          <a href={`/sentinel?investigation=${alert.investigationId}`}>
                                            {alert.investigationId}
                                          </a>
                                        </Button>
                                      </span>
                                    )}
                                  </div>
                                </div>
                              </div>
                              <div className="flex items-center gap-sm sm:flex-row flex-wrap">
                                {!isAcknowledged && (
                                  <Button
                                    variant="outline"
                                    size="sm"
                                    onClick={() => handleAcknowledgeAlert(alert.id)}
                                    className="whitespace-nowrap"
                                  >
                                    <Check className="h-3.5 w-3.5 mr-1" />
                                    Acknowledge
                                  </Button>
                                )}
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  onClick={() => handleDismissAlert(alert.id)}
                                  aria-label="Dismiss alert"
                                  className="text-muted-foreground hover:text-destructive"
                                >
                                  <Trash2 className="h-4 w-4" />
                                </Button>
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </CardBody>
                </Card>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default Sentinel;