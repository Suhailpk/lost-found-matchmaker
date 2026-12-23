import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useParams } from "react-router-dom";
import { Alert, Button, EmptyState, Icon, LoadingSpinner, StatusBadge } from "../../components";
import { OwnerApiError } from "../../api/ownerReportsApi";
import type { StaffItem, StaffLocation } from "../../api/staffInventoryApi";
import { useI18n, type TranslationKey } from "../../i18n";
import styles from "./staff.module.css";

type StaffTranslator = (key: TranslationKey) => string;

export function useOrg() { return useParams<{ orgId: string }>().orgId!.toLowerCase(); }
export function message(error: unknown, t?: StaffTranslator) {
  if (error instanceof OwnerApiError) {
    if (error.status === 404) return t ? t("staffShared.err404") : "This archive resource is unavailable or no longer assigned to you.";
    if (error.status === 403) return t ? t("staffShared.err403") : "Permission or session could not be verified. Refresh your access before retrying.";
    if (error.status === 400) {
      if (error.code === "invalid_receipt") return error.message;
      const fields = Object.values(error.fields);
      return fields.length ? fields.join(" ") : (t ? t("staffShared.err400Fallback") : "The archive rejected these details or the current state changed. Review the fields and current record.");
    }
    return error.message;
  }
  return t ? t("staffShared.errGeneric") : "The archive request could not be completed. Check your connection and refresh current state.";
}
export function useLoad<T>(load: (signal: AbortSignal) => Promise<T>) {
  const { t } = useI18n();
  const tRef = useRef(t);
  tRef.current = t;
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const active = useRef<AbortController | null>(null);
  const dataRef = useRef<T | null>(null);
  const lastLoadRef = useRef(load);
  const reload = useCallback(async () => {
    active.current?.abort();
    const controller = new AbortController(); active.current = controller;
    const isSameLoader = lastLoadRef.current === load;
    lastLoadRef.current = load;
    const preserveMounted = isSameLoader && dataRef.current !== null;
    if (!preserveMounted) {
      setLoading(true);
      dataRef.current = null;
      setData(null);
    }
    setError("");
    try {
      const value = await load(controller.signal);
      if (!controller.signal.aborted) {
        dataRef.current = value;
        setData(value);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        dataRef.current = null;
        setData(null);
        setError(message(error, tRef.current));
      }
    } finally { if (!controller.signal.aborted) setLoading(false); }
  }, [load]);
  useEffect(() => { void reload(); return () => active.current?.abort(); }, [reload]);
  return { data, error, loading, reload };
}
export function useCommand() {
  const { t } = useI18n();
  const active = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => () => { active.current?.abort(); active.current = null; }, []);
  async function run(command: (signal: AbortSignal) => Promise<void>) {
    if (active.current) return;
    const controller = new AbortController(); active.current = controller;
    setBusy(true); setError(""); setNotice("");
    try { await command(controller.signal); }
    catch (error) { if (!controller.signal.aborted) setError(message(error, t)); }
    finally {
      if (active.current === controller) { active.current = null; setBusy(false); }
    }
  }
  return { busy, error, notice, setError, setNotice, run };
}
export function Feedback({ command }: { command: ReturnType<typeof useCommand> }) {
  return <>{command.error && <Alert tone="error">{command.error}</Alert>}{command.notice && <Alert tone="success">{command.notice}</Alert>}</>;
}
export function LoadState({ loading, error, reload, children }: { loading: boolean; error: string; reload: () => void; children: ReactNode }) {
  const { t } = useI18n();
  if (loading) return <div className={styles.panel}><LoadingSpinner label={t("staffShared.loading")} /></div>;
  if (error) return <Alert tone="error" title={t("staffShared.unavailableTitle")} actions={<Button size="sm" variant="secondary" onClick={reload}>{t("staffShared.retry")}</Button>}>{error}</Alert>;
  return <>{children}</>;
}
export function Empty({ title, description }: { title: string; description: string }) {
  return <EmptyState title={title} description={description} icon="inbox" />;
}
export function ItemStatusBadge({ status }: { status: StaffItem["status"] }) {
  const { translateDynamicKey } = useI18n();
  return <StatusBadge label={translateDynamicKey(`status.item.${status}`, status[0].toUpperCase() + status.slice(1))} tone={{ held: "neutral", listed: "success", reserved: "warning", returned: "sage" }[status] as "neutral" | "success" | "warning" | "sage"} />;
}
export function locationName(locations: StaffLocation[], id: string | null, t?: StaffTranslator) {
  return id ? locations.find(row => row.publicId === id)?.name ?? (t ? t("staffShared.locationOutside") : "Location outside current assignments") : (t ? t("common.unknown") : "Unknown");
}
export function ArchivePhoto({ src, alt }: { src?: string | null; alt: string }) {
  const { t } = useI18n();
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [src]);
  return !src || failed ? <div className={styles.photoEmpty}><Icon name="photo" size={28} /><span>{t("staffShared.noPhoto")}</span></div> :
    <img className={styles.photo} src={src} alt={alt} loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={() => setFailed(true)} />;
}
export function localReceiptTime() {
  const date = new Date(); date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 16);
}
export function receiptIso(value: string, t?: StaffTranslator) {
  const date = new Date(value);
  if (!value || !Number.isFinite(date.getTime()) || date.getTime() > Date.now()) throw new OwnerApiError(400, "invalid_receipt", t ? t("staffShared.invalidReceipt") : "Provide a valid receipt time no later than now.");
  return date.toISOString();
}
