import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  label: string;
  children: ReactNode;
}

/** A broken panel shows a line saying so; the rest of the bridge screen keeps running. */
export class ErrorBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`[${this.props.label}]`, error, info.componentStack);
  }

  render() {
    if (this.state.failed) {
      return (
        <div role="alert" className="flex flex-col gap-3 p-4 text-sm text-alarm">
          <p>{this.props.label} could not be displayed. The rest of the screen is unaffected.</p>
          <button
            type="button"
            onClick={() => this.setState({ failed: false })}
            className="min-h-touch self-start border border-line bg-raised px-5 text-ink"
          >
            Retry
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
