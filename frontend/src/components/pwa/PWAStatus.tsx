import { useState } from 'react';
import { RefreshCw, WifiOff, X } from 'lucide-react';

export interface PWAStatusToastProps {
  isOnline: boolean;
  updateAvailable: boolean;
  onApplyUpdate: () => void;
}

export function PWAStatusToast({
  isOnline,
  updateAvailable,
  onApplyUpdate,
}: PWAStatusToastProps) {
  const [updateDismissed, setUpdateDismissed] = useState(false);

  if (isOnline && !(updateAvailable && !updateDismissed)) {
    return null;
  }

  return (
    <div
      className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 max-w-xs"
      role="status"
      aria-live="polite"
    >
      {!isOnline && (
        <div className="flex items-center gap-2.5 rounded-lg border border-warning/40 bg-card/95 px-3.5 py-2.5 text-xs text-foreground shadow-lg backdrop-blur">
          <WifiOff className="h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
          <span>You&apos;re offline. Showing cached app shell.</span>
        </div>
      )}

      {updateAvailable && !updateDismissed && (
        <div className="flex items-center gap-2.5 rounded-lg border border-primary/40 bg-card/95 px-3.5 py-2.5 text-xs text-foreground shadow-lg backdrop-blur">
          <RefreshCw className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          <span className="flex-1">New version ready</span>
          <button
            type="button"
            onClick={onApplyUpdate}
            className="rounded bg-primary px-2.5 py-1 font-medium text-on-primary hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
          >
            Update
          </button>
          <button
            type="button"
            onClick={() => setUpdateDismissed(true)}
            aria-label="Dismiss update notification"
            className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      )}
    </div>
  );
}
