import { useCallback, useEffect, useRef, useState } from "react";
import { fetchProtectedAttachmentBlob } from "../../api/claimsApi";
import { OwnerApiError } from "../../api/ownerReportsApi";
import { Alert, Button, Dialog, Icon, LoadingSpinner } from "../../components";
import styles from "./claims.module.css";

export interface EvidenceAttachmentViewerProps {
  attachmentUrl: string;
  evidenceRef: string;
  autoLoad?: boolean;
  caption?: string;
}

function revokeUrl(url: string | null) {
  if (url) {
    URL.revokeObjectURL(url);
  }
}

export function EvidenceAttachmentViewer({
  attachmentUrl,
  evidenceRef,
  autoLoad = true,
  caption,
}: EvidenceAttachmentViewerProps) {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [mimeType, setMimeType] = useState<"image/jpeg" | "image/png" | null>(null);
  const [byteLength, setByteLength] = useState<number>(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [enlargeOpen, setEnlargeOpen] = useState(false);

  const activeUrlRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const clearObjectUrl = useCallback(() => {
    if (activeUrlRef.current) {
      revokeUrl(activeUrlRef.current);
      activeUrlRef.current = null;
    }
    setObjectUrl(null);
    setMimeType(null);
    setByteLength(0);
  }, []);

  const loadAttachment = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);
    clearObjectUrl();

    try {
      const result = await fetchProtectedAttachmentBlob(attachmentUrl, controller.signal);
      if (controller.signal.aborted) return;
      const nextUrl = URL.createObjectURL(result.blob);
      activeUrlRef.current = nextUrl;
      setObjectUrl(nextUrl);
      setMimeType(result.mimeType);
      setByteLength(result.byteLength);
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof OwnerApiError) {
        setError(err.message);
      } else {
        setError("Unable to load the private attachment securely.");
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [attachmentUrl, clearObjectUrl]);

  useEffect(() => {
    if (autoLoad) {
      void loadAttachment();
    } else {
      clearObjectUrl();
      setError(null);
    }

    return () => {
      abortRef.current?.abort();
      clearObjectUrl();
    };
  }, [attachmentUrl, autoLoad, clearObjectUrl, loadAttachment]);

  const extension = mimeType === "image/png" ? "png" : "jpg";
  const downloadFilename = `${evidenceRef.toLowerCase()}-evidence.${extension}`;

  return (
    <div className={styles.attachmentBox}>
      <div className={styles.evidenceHeader}>
        <span className="type-label-sm">
          <Icon name="lock" size={14} style={{ verticalAlign: "text-bottom", marginRight: 4 }} />
          Private evidence attachment
        </span>
        {mimeType && (
          <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
            {mimeType === "image/png" ? "PNG" : "JPEG"} · {Math.max(1, Math.round(byteLength / 1024))} KB
          </span>
        )}
      </div>

      {loading && (
        <div style={{ padding: "var(--space-sm) 0" }}>
          <LoadingSpinner label="Loading protected attachment..." />
        </div>
      )}

      {error && (
        <Alert tone="warning" title="Attachment could not be loaded">
          <span>{error}</span>
          <div style={{ marginTop: "var(--space-xs)" }}>
            <Button variant="secondary" size="sm" onClick={() => void loadAttachment()}>
              Retry loading photo
            </Button>
          </div>
        </Alert>
      )}

      {!loading && !error && !objectUrl && (
        <div className={styles.actionGroup}>
          <Button
            variant="secondary"
            size="sm"
            leftIcon={<Icon name="photo" size={16} />}
            onClick={() => void loadAttachment()}
          >
            Preview private photo
          </Button>
        </div>
      )}

      {objectUrl && (
        <>
          <div className={styles.attachmentImgFrame}>
            <img
              src={objectUrl}
              alt={`Private ownership evidence attachment ${evidenceRef}`}
              className={styles.attachmentImg}
            />
          </div>
          {caption && (
            <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {caption}
            </span>
          )}
          <div className={styles.actionGroup}>
            <Button
              variant="secondary"
              size="sm"
              leftIcon={<Icon name="photo" size={16} />}
              onClick={() => setEnlargeOpen(true)}
            >
              Inspect larger preview
            </Button>
            <a
              href={objectUrl}
              download={downloadFilename}
              className={styles.inlineLink}
              style={{ fontSize: "0.875rem", padding: "6px 4px" }}
            >
              Download temporary copy
            </a>
          </div>

          <Dialog
            open={enlargeOpen}
            onClose={() => setEnlargeOpen(false)}
            size="lg"
            title={`Evidence attachment (${evidenceRef})`}
            description="Loaded inside an authenticated session and cleared automatically when you close this page."
            footer={
              <Button variant="secondary" onClick={() => setEnlargeOpen(false)}>
                Close preview
              </Button>
            }
          >
            <img
              src={objectUrl}
              alt={`Enlarged private ownership evidence attachment ${evidenceRef}`}
              className={styles.attachmentLargeImg}
            />
          </Dialog>
        </>
      )}
    </div>
  );
}
