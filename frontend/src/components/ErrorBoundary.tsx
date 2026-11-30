
import { Component, type ErrorInfo, type ReactNode } from 'react';
import { AlertTriangle, RefreshCw, AlertCircle, Bug } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { getEnv } from '@/api/client';

interface Props {
  children: ReactNode;
  fallback?: ReactNode;
  onError?: (error: Error, errorInfo: ErrorInfo) => void;
  name?: string;
  level?: 'page' | 'component' | 'widget';
}

interface State {
  hasError: boolean;
  error: Error | null;
  errorInfo: ErrorInfo | null;
  errorId: string;
}

function generateErrorId(): string {
  return `err_${Date.now()}_${Math.random().toString(36).slice(2, 9)}`;
}

function reportError(error: Error, errorInfo: ErrorInfo | null, context: { name?: string; level?: string; errorId: string }) {
  const env = getEnv();

  // Prepare error payload
  const payload = {
    errorId: context.errorId,
    message: error.message,
    stack: error.stack,
    name: error.name,
    componentStack: errorInfo?.componentStack,
    context: {
      name: context.name,
      level: context.level,
      url: typeof window !== 'undefined' ? window.location.href : '',
      userAgent: typeof navigator !== 'undefined' ? navigator.userAgent : '',
      timestamp: new Date().toISOString(),
      env: env.VITE_APP_ENV,
    },
  };

  // Console logging (always)
  console.error(`[ErrorBoundary${context.name ? ` ${context.name}` : ''}]`, {
    errorId: context.errorId,
    error,
    errorInfo,
  });

  // Send to error tracking service (Sentry, LogRocket, etc.)
  if (env.VITE_APP_ENV !== 'development' && env.VITE_SENTRY_DSN) {
    // Sentry integration example:
    // Sentry.captureException(error, {
    //   extra: payload,
    //   tags: { component: context.name, level: context.level },
    // });

    // Generic endpoint fallback
    fetch('/api/errors', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      keepalive: true,
    }).catch(() => {
      // Silently fail - error reporting should never block UI
    });
  }

  // Development: show in UI toast if available
  if (env.VITE_APP_ENV === 'development' && typeof window !== 'undefined') {
    // Could dispatch custom event for toast system
    window.dispatchEvent(new CustomEvent('app:error', { detail: payload }));
  }
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, error: null, errorInfo: null, errorId: '' };

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { hasError: true, error, errorId: generateErrorId() };
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    const errorId = generateErrorId();
    this.setState({ error, errorInfo, errorId });
    this.props.onError?.(error, errorInfo);
    reportError(error, errorInfo, {
      name: this.props.name,
      level: this.props.level,
      errorId,
    });
  }

  handleRetry = () => {
    this.setState({ hasError: false, error: null, errorInfo: null, errorId: '' });
  };

  handleReport = () => {
    if (this.state.error && this.state.errorInfo) {
      // Re-report with current context
      reportError(this.state.error, this.state.errorInfo, {
        name: this.props.name,
        level: this.props.level,
        errorId: this.state.errorId,
      });

      // Copy error ID to clipboard
      navigator.clipboard?.writeText(this.state.errorId).then(() => {
        // Could show toast "Error ID copied to clipboard"
      });
    }
  };

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) {
        return this.props.fallback;
      }

      const isPageLevel = this.props.level === 'page';

      return (
        <Card className="card-dashboard border-destructive/30 p-lg" role="alert">
          <CardHeader>
            <CardTitle className="flex items-center gap-sm text-destructive">
              <AlertTriangle className="h-5 w-5" />
              {isPageLevel ? 'Page Error' : 'Component Error'}
            </CardTitle>
          </CardHeader>
          <CardBody className="space-y-md">
            <div className="flex items-center gap-md p-md bg-destructive/10 rounded-lg border border-destructive/20">
              <AlertCircle className="h-6 w-6 text-destructive flex-shrink-0" />
              <div className="flex-1 min-w-0">
                <p className="font-medium text-foreground truncate">
                  Error in <strong>{this.props.name || 'component'}</strong>
                </p>
                <p className="text-sm text-muted-foreground mt-xs font-mono truncate">
                  {this.state.error?.message || 'Unknown error'}
                </p>
              </div>
            </div>

            {/* Error ID for support */}
            <div className="flex items-center gap-sm p-sm bg-muted/50 rounded border border-border/50">
              <Bug className="h-4 w-4 text-muted-foreground" />
              <span className="text-xs font-mono text-muted-foreground flex-1 truncate">
                Error ID: {this.state.errorId}
              </span>
              <Button variant="ghost" size="icon" onClick={this.handleReport} className="h-7 w-7" aria-label="Copy error ID">
                <span className="text-[10px]">📋</span>
              </Button>
            </div>

            {import.meta.env.DEV && this.state.errorInfo && (
              <details className="p-md bg-muted rounded-lg border border-border/50">
                <summary className="text-sm font-medium text-muted-foreground cursor-pointer">
                  Stack trace (development)
                </summary>
                <pre className="mt-sm text-xs text-muted-foreground overflow-auto max-h-64 font-mono whitespace-pre-wrap">
                  {this.state.errorInfo.componentStack}
                </pre>
              </details>
            )}

            <div className="flex flex-wrap items-center gap-sm pt-sm">
              <Button variant="primary" onClick={this.handleRetry}>
                <RefreshCw className="h-4 w-4 mr-1" />
                Try Again
              </Button>
              <Button variant="ghost" onClick={() => window.location.reload()}>
                Reload Page
              </Button>
              {isPageLevel && (
                <Button variant="outline" onClick={() => window.location.href = '/'}>
                  Go to Dashboard
                </Button>
              )}
            </div>
          </CardBody>
        </Card>
      );
    }

    return this.props.children;
  }
}

export function withErrorBoundary<P extends object>(
  Component: React.ComponentType<P>,
  name: string,
  fallback?: React.ReactNode,
  level: Props['level'] = 'component'
) {
  return function WithErrorBoundary(props: P) {
    return (
      <ErrorBoundary name={name} fallback={fallback} level={level}>
        <Component {...props} />
      </ErrorBoundary>
    );
  };
}

// Hook for manual error reporting
export function useErrorReporter() {
  const report = (error: Error, _context?: Record<string, unknown>) => {
    const errorId = generateErrorId();
    const errorInfo = {
      componentStack: new Error().stack || '',
    } as ErrorInfo;

    const enhancedError = new Error(error.message, { cause: error });
    enhancedError.name = error.name;
    enhancedError.stack = error.stack;

    reportError(enhancedError, errorInfo, {
      name: 'manual',
      level: 'widget',
      errorId,
    });

    return errorId;
  };

  return { report };
}