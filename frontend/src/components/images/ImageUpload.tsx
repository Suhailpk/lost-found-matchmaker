import { useId, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { IMAGE_QUERY_CONSTRAINTS } from "../../tokens/designTokens";
import { Button } from "../actions/Button";
import { FieldError } from "../forms/FieldError";
import { Icon } from "../icons/Icon";
import { ImagePreview } from "./ImagePreview";
import styles from "./Images.module.css";

export interface ImageUploadValidationError {
  code: "empty_file" | "unsupported_type" | "file_too_large";
  message: string;
}

export interface ImageUploadProps {
  label: string;
  value: File | null;
  onChange: (file: File | null) => void;
  onValidationError?: (err: ImageUploadValidationError | null) => void;
  acceptedMimeTypes?: readonly string[];
  maxBytes?: number;
  hint?: string;
  error?: string;
  privacyNotice?: string;
  disabled?: boolean;
  className?: string;
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function validateImageFile(
  file: File,
  acceptedMimeTypes: readonly string[],
  maxBytes: number,
): ImageUploadValidationError | null {
  if (file.size === 0) {
    return {
      code: "empty_file",
      message: "The selected image file is empty (0 bytes). Choose a valid JPEG or PNG file.",
    };
  }
  if (!acceptedMimeTypes.includes(file.type)) {
    return {
      code: "unsupported_type",
      message: "Unsupported file type. Select a JPEG or PNG photograph.",
    };
  }
  if (file.size > maxBytes) {
    const limitMb = Math.round(maxBytes / (1024 * 1024));
    return {
      code: "file_too_large",
      message: `Image exceeds the ${limitMb} MiB upload limit (${formatFileSize(file.size)}).`,
    };
  }
  return null;
}

export function ImageUpload({
  label,
  value,
  onChange,
  onValidationError,
  acceptedMimeTypes = IMAGE_QUERY_CONSTRAINTS.acceptedMimeTypes,
  maxBytes = IMAGE_QUERY_CONSTRAINTS.maxBytes,
  hint = "Upload one clear JPEG or PNG photograph up to 8 MiB.",
  error: externalError,
  privacyNotice = "Transient query photo — never stored in browser storage.",
  disabled = false,
  className,
}: ImageUploadProps) {
  const inputId = useId();
  const hintId = `${inputId}-hint`;
  const errorId = `${inputId}-error`;
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragActive, setDragActive] = useState(false);
  const [localError, setLocalError] = useState<string | undefined>(undefined);

  const displayedError = externalError ?? localError;

  function processFile(candidate: File | undefined) {
    if (!candidate) return;
    const validation = validateImageFile(candidate, acceptedMimeTypes, maxBytes);
    if (validation) {
      setLocalError(validation.message);
      onValidationError?.(validation);
      if (inputRef.current) inputRef.current.value = "";
      return;
    }
    setLocalError(undefined);
    onValidationError?.(null);
    onChange(candidate);
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    processFile(event.target.files?.[0]);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(false);
    if (disabled) return;
    processFile(event.dataTransfer.files?.[0]);
  }

  function handleClear() {
    setLocalError(undefined);
    onValidationError?.(null);
    onChange(null);
    if (inputRef.current) inputRef.current.value = "";
  }

  function openPicker() {
    if (!disabled) inputRef.current?.click();
  }

  return (
    <div className={[styles.uploadSection, className ?? ""].filter(Boolean).join(" ")}>
      <label htmlFor={inputId} className="type-label-lg" style={{ color: "var(--color-on-surface)" }}>
        {label}
      </label>

      <input
        ref={inputRef}
        id={inputId}
        type="file"
        accept={acceptedMimeTypes.join(",")}
        multiple={false}
        disabled={disabled}
        aria-describedby={[hintId, displayedError ? errorId : ""].filter(Boolean).join(" ")}
        onChange={handleFileChange}
        className="sr-only"
      />

      {!value ? (
        <div
          role="button"
          tabIndex={disabled ? -1 : 0}
          aria-disabled={disabled || undefined}
          aria-describedby={[hintId, displayedError ? errorId : ""].filter(Boolean).join(" ")}
          onClick={openPicker}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              openPicker();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            if (!disabled) setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
          className={[
            styles.dropzone,
            dragActive ? styles.dropzoneActive : "",
            displayedError ? styles.dropzoneInvalid : "",
            disabled ? styles.dropzoneDisabled : "",
          ]
            .filter(Boolean)
            .join(" ")}
        >
          <span className={styles.dropzoneIcon} aria-hidden="true">
            <Icon name="upload" size={20} />
          </span>
          <span className="type-title-md">Select or drop a reference photograph</span>
          <span id={hintId} className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
            {hint}
          </span>
          <span className={styles.privacyNote}>
            <Icon name="lock" size={14} />
            <span>{privacyNotice}</span>
          </span>
        </div>
      ) : (
        <div className={styles.previewCard}>
          <div className={styles.previewMedia}>
            <ImagePreview
              file={value}
              alt={`Transient preview of ${value.name}`}
              aspectRatio="4/3"
              recognitionFrame
            />
          </div>
          <div className={styles.previewDetails}>
            <span className="type-title-md">Reference image ready</span>
            <span className={styles.previewMeta}>
              {value.name} ({formatFileSize(value.size)})
            </span>
            <span className={styles.privacyNote}>
              <Icon name="lock" size={14} />
              <span>{privacyNotice}</span>
            </span>
            <div className={styles.previewActions}>
              <Button
                variant="secondary"
                size="sm"
                onClick={openPicker}
                disabled={disabled}
                leftIcon={<Icon name="refresh" size={16} />}
              >
                Replace photo
              </Button>
              <Button
                variant="quiet"
                size="sm"
                onClick={handleClear}
                disabled={disabled}
                leftIcon={<Icon name="trash" size={16} />}
              >
                Remove
              </Button>
            </div>
          </div>
        </div>
      )}

      <FieldError id={errorId} message={displayedError} />
    </div>
  );
}
