'use client';

import { Component, type ErrorInfo, type ReactNode } from 'react';
import { AlertTriangle, RefreshCw, AlertCircle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';

interface Props {
  children: ReactNode;
  fallback?: ReactNode;
  onError?: (error: Error, errorInfo: ErrorInfo) => void;
  name?: string;
}

interface State {
  hasError: boolean;
  error: Error | null;
  errorInfo: ErrorInfo | null;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, error: null, errorInfo: null };

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    this.setState({ error, errorInfo });
    this.props.onError?.(error, errorInfo);
    console.error(`[ErrorBoundary${this.props.name ? ` ${this.props.name}` : ''}]`, error, errorInfo);
  }

  handleRetry = () => {
    this.setState({ hasError: false, error: null, errorInfo: null });
  };

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) {
        return this.props.fallback;
      }

      return (
        <Card className="card-dashboard border-destructive/30 p-lg">
          <CardHeader>
            <CardTitle className="flex items-center gap-sm text-destructive">
              <AlertTriangle className="h-5 w-5" />
              Something went wrong
            </CardTitle>
          </CardHeader>
          <CardBody className="space-y-md">
            <div className="flex items-center gap-md p-md bg-destructive/10 rounded-lg border border-destructive/20">
              <AlertCircle className="h-6 w-6 text-destructive flex-shrink-0" />
              <div>
                <p className="font-medium text-foreground">Error in {this.props.name || 'component'}</p>
                <p className="text-sm text-muted-foreground mt-xs font-mono">
                  {this.state.error?.message || 'Unknown error'}
                </p>
              </div>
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

            <div className="flex items-center gap-sm">
              <Button variant="primary" onClick={this.handleRetry}>
                <RefreshCw className="h-4 w-4 mr-1" />
                Try Again
              </Button>
              <Button variant="ghost" onClick={() => window.location.reload()}>
                Reload Page
              </Button>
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
  fallback?: React.ReactNode
) {
  return function WithErrorBoundary(props: P) {
    return (
      <ErrorBoundary name={name} fallback={fallback}>
        <Component {...props} />
      </ErrorBoundary>
    );
  };
}