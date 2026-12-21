import { Button } from "../actions/Button";
import { Icon } from "../icons/Icon";
import { Alert } from "./Alert";

export interface ErrorBannerProps {
  title?: string;
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
  onDismiss?: () => void;
  className?: string;
}

export function ErrorBanner({
  title = "Unable to complete request",
  message,
  onRetry,
  retryLabel = "Try again",
  onDismiss,
  className,
}: ErrorBannerProps) {
  return (
    <Alert
      tone="error"
      title={title}
      onDismiss={onDismiss}
      className={className}
      actions={
        onRetry ? (
          <Button
            variant="secondary"
            size="sm"
            onClick={onRetry}
            leftIcon={<Icon name="refresh" size={16} />}
          >
            {retryLabel}
          </Button>
        ) : undefined
      }
    >
      {message}
    </Alert>
  );
}
