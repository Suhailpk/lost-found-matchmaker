import type { ReactNode } from "react";
import { useI18n } from "../../i18n";
import { Button } from "../actions/Button";
import { Dialog } from "./Dialog";

export interface ConfirmationDialogProps {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "default" | "destructive";
  busy?: boolean;
  children?: ReactNode;
}

export function ConfirmationDialog({
  open,
  onClose,
  onConfirm,
  title,
  description,
  confirmLabel,
  cancelLabel,
  tone = "default",
  busy = false,
  children,
}: ConfirmationDialogProps) {
  const { t } = useI18n();

  return (
    <Dialog
      open={open}
      onClose={busy ? () => {} : onClose}
      closeOnBackdropClick={!busy}
      title={title}
      description={description}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            {cancelLabel ?? t("action.cancel")}
          </Button>
          <Button
            variant={tone === "destructive" ? "destructive" : "primary"}
            onClick={onConfirm}
            busy={busy}
            loadingText={t("action.processing")}
          >
            {confirmLabel ?? t("action.confirm")}
          </Button>
        </>
      }
    >
      {children}
    </Dialog>
  );
}
