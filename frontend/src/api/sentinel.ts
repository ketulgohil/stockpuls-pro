import { queryOptions } from '@tanstack/react-query';
import { api } from './client';

export interface SentinelFinding {
  desk: string;
  symbol: string;
  headline: string;
  significance: string;
  evidence_id?: string | null;
  freshness?: string | null;
}

export interface SentinelAnalysis {
  source?: string;
  is_fallback?: boolean;
  score_calibrated?: boolean;
  levels_mode?: 'none' | 'model_supplied' | 'mathematical_scenario';
  freshness_summary?: string | null;
  unavailable_data?: string[];
  claim_citations?: Array<{ claim: string; evidence_ids: string[]; freshness?: string | null }>;
  confidence_score?: number;
}

export interface SentinelAlert {
  id: string;
  symbol: string;
  title: string;
  severity: string;
  created_at: string;
  market_data_session?: string | null;
  findings?: SentinelFinding[];
  analysis?: SentinelAnalysis;
}

export interface SentinelDigest {
  id: string;
  routine_type: string;
  title: string;
  summary: string;
  macro_cues: string[];
  timestamp: string;
  source: string;
  data_as_of: string;
}

export const sentinelQueries = {
  feed: () => queryOptions({
    queryKey: ['sentinel', 'feed'],
    queryFn: ({ signal }) => api.get<{ alerts: SentinelAlert[] }>('/sentinel/feed', { signal }),
    refetchInterval: 30_000,
    staleTime: 15_000,
    retry: false,
  }),
  config: () => queryOptions({
    queryKey: ['sentinel', 'config'],
    queryFn: ({ signal }) => api.get<{
      is_running: boolean; tracked_symbols: string[]; routine_schedule?: Record<string, string>;
    }>('/sentinel/config', { signal }),
    refetchInterval: 60_000,
    retry: false,
  }),
  digests: () => queryOptions({
    queryKey: ['sentinel', 'digests'],
    queryFn: ({ signal }) => api.get<{ digests: SentinelDigest[] }>('/sentinel/digests', { signal }),
    refetchInterval: 60_000,
    retry: false,
  }),
};
