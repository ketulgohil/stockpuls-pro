import { FeedTime } from './FeedEntry';

export function SentinelTime({ value }: { value: string }) {
  if (!value) return <span>Time unavailable</span>;
  return /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)
    ? <FeedTime value={value} />
    : <span>{value} (timezone unrecorded)</span>;
}
