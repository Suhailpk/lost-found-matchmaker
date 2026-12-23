import { useCallback, useState, type FormEvent } from "react";
import { Button, Checkbox, Dialog, Select, StatusBadge, Textarea, Alert } from "../../components";
import { getPublication, publicationCommand, type PublicationOperation, type PublicationReview, type StaffItem } from "../../api/staffInventoryApi";
import { useAuth } from "../../auth/AuthContext";
import { OwnerApiError } from "../../api/ownerReportsApi";
import { useI18n, type TranslationKey } from "../../i18n";
import { ArchivePhoto, Feedback, LoadState, useCommand, useLoad } from "./staffShared";
import styles from "./staff.module.css";

function opLabel(operation: PublicationOperation, t: (key: TranslationKey) => string): string {
  switch (operation) {
    case "publish": return t("staffPub.opPublish");
    case "approve": return t("staffPub.opApprove");
    case "photo-exception": return t("staffPub.opPhotoException");
    case "reject": return t("staffPub.opReject");
    case "unpublish": return t("staffPub.opUnpublish");
    default: return String(operation).replaceAll("-", " ");
  }
}

function exceptionReasonText(reason: string, t: (key: TranslationKey) => string): string {
  if (reason === "privacy") return t("staffPub.reasonPrivacy");
  if (reason === "incorrect_details") return t("staffPub.reasonIncorrect");
  if (reason === "custody_review") return t("staffPub.reasonCustody");
  if (reason === "unsafe_photo") return t("staffPub.reasonUnsafePhoto");
  return reason.replaceAll("_", " ");
}

export function ReviewDecision({ org, review, itemStatus, onChanged }: {
  org: string; review: PublicationReview; itemStatus?: StaffItem["status"]; onChanged: () => Promise<void>;
}) {
  const { t, translateDynamicKey } = useI18n();
  const { session } = useAuth();
  const admin = session.status === "authenticated" && session.capabilities.organizations.some(
    membership => membership.publicId === org && membership.role === "org_admin" && membership.canManageOrganization);
  const command = useCommand();
  const [reviewed, setReviewed] = useState(false);
  const [operation, setOperation] = useState<PublicationOperation | null>(null);
  const [reason, setReason] = useState("");
  const [stale, setStale] = useState(false);
  const pending = review.state === "pending" && (itemStatus === undefined || itemStatus === "held");
  const listed = itemStatus === "listed" && review.state === "published";
  const needsReason = operation === "reject" || operation === "unpublish" || operation === "photo-exception";

  const manualReasons = [
    { value: "privacy", label: t("staffPub.reasonPrivacy") },
    { value: "incorrect_details", label: t("staffPub.reasonIncorrect") },
    { value: "custody_review", label: t("staffPub.reasonCustody") },
  ];
  const photoReasons = [manualReasons[0], { value: "unsafe_photo", label: t("staffPub.reasonUnsafePhoto") }];

  function open(action: PublicationOperation) { setReason(""); setOperation(action); }
  function submit() {
    if (!operation) return;
    const selected = operation;
    void command.run(async signal => {
      try {
        await publicationCommand(org, review.item, selected, {
          revision: review.revision, ...(needsReason ? { reason } : { reviewed: true }),
        }, signal);
        if (!signal.aborted) { setOperation(null); setReviewed(false); await onChanged(); }
      } catch (error) {
        // A stale revision or uncertain mutation must be re-read before another action.
        if (!signal.aborted) {
          setOperation(null); setStale(true);
          try { await getPublication(org, review.item, signal); }
          catch { /* The current decision remains disabled until authorized reload. */ }
        }
        throw error;
      }
    });
  }
  return <section className={styles.section}>
    <div className={styles.actions}><StatusBadge label={translateDynamicKey(`status.pub.${review.state}`, review.state)} tone={review.state === "published" ? "success" : "neutral"} />
      {review.sensitive && <StatusBadge label={t("staffPub.independentBadge")} tone="warning" />}</div>
    <div className={styles.reviewPreview}>
      <h3 className="type-title-md">{t("staffPub.ownerVisibleHeading")}</h3>
      {review.descriptionEn && <p>{review.descriptionEn}</p>}
      {review.descriptionMl && <p lang="ml">{review.descriptionMl}</p>}
      <p className={styles.muted}>{review.locationLabel}</p>
      {review.previews.length ? <div className={styles.grid}>{review.previews.map((src, index) => <ArchivePhoto key={src} src={src} alt={t("staffPub.reviewPhotoAlt", { index: index + 1 })} />)}</div> :
        <p className={styles.muted}>{t("staffPub.noApprovedPreview")}</p>}
      <p className="type-mono-sm">{t("staffPub.revisionLabel", { revision: review.revision })}</p>
      {review.exceptionReason && <p>{t("staffPub.photoExceptionLabel", { reason: exceptionReasonText(review.exceptionReason, t) })}</p>}
    </div>
    <Feedback command={command} />
    {stale ? <Alert tone="warning" actions={<Button variant="secondary" onClick={() => void onChanged()}>{t("staffPub.reloadRevisionBtn")}</Button>}>{t("staffPub.staleAlert")}</Alert> : <>
      {pending && <Checkbox label={t("staffPub.inspectConfirmCheck")} checked={reviewed} onChange={e => setReviewed(e.target.checked)} />}
      <div className={styles.actions}>
        {pending && itemStatus === "held" && !review.sensitive && <Button disabled={!reviewed || command.busy || !review.approvedPreviewCount} onClick={() => open("publish")}>{t("staffPub.publishBtn")}</Button>}
        {pending && admin && review.sensitive && <Button disabled={!reviewed || command.busy || (!review.approvedPreviewCount && !review.exceptionReason)} onClick={() => open("approve")}>{t("staffPub.approveSensitiveBtn")}</Button>}
        {pending && admin && review.sensitive && !review.approvedPreviewCount && <Button variant="secondary" disabled={command.busy} onClick={() => open("photo-exception")}>{t("staffPub.approvePhotoExceptionBtn")}</Button>}
        {pending && admin && <Button variant="secondary" disabled={command.busy} onClick={() => open("reject")}>{t("staffPub.rejectBtn")}</Button>}
        {listed && <Button variant="secondary" disabled={command.busy} onClick={() => open("unpublish")}>{t("staffPub.unpublishBtn")}</Button>}
      </div>
      {pending && review.sensitive && <p className={styles.muted}>{t("staffPub.independentNote")}</p>}
    </>}
    <Dialog open={operation !== null} onClose={() => { if (!command.busy) setOperation(null); }}
      title={t("staffPub.decisionDialogTitle")} description={t("staffPub.decisionDialogDesc")}>
      <div className={styles.form}>
        <p>{operation ? opLabel(operation, t) : ""}</p>
        {needsReason && <Select label={t("staffPub.reasonLabel")} required placeholder={t("staffPub.reasonPlaceholder")} value={reason} onChange={e => setReason(e.target.value)} options={operation === "photo-exception" ? photoReasons : manualReasons} />}
        <div className={styles.actions}><Button variant="secondary" disabled={command.busy} onClick={() => setOperation(null)}>{t("action.cancel")}</Button>
          <Button busy={command.busy} disabled={needsReason && !reason} onClick={submit}>{t("staffPub.confirmDecisionBtn")}</Button></div>
      </div>
    </Dialog>
  </section>;
}

export function PublicationPanel({ org, item, onChanged }: { org: string; item: StaffItem; onChanged: () => Promise<void> }) {
  const { t } = useI18n();
  const load = useCallback(async (signal: AbortSignal) => {
    try { return await getPublication(org, item.publicId, signal); }
    catch (error) {
      if (error instanceof OwnerApiError && error.status === 404) return null;
      throw error;
    }
  }, [org, item.publicId]);
  const state = useLoad(load);
  const command = useCommand();
  const [english, setEnglish] = useState("");
  const [malayalam, setMalayalam] = useState("");
  const [sensitive, setSensitive] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [formOpen, setFormOpen] = useState(false);
  const [confirmRequest, setConfirmRequest] = useState(false);
  async function reload() { await Promise.all([state.reload(), onChanged()]); }
  function request(event: FormEvent) {
    event.preventDefault();
    if (!confirmed || (!english.trim() && !malayalam.trim())) return;
    setConfirmRequest(true);
  }
  function saveRequest() {
    void command.run(async signal => {
      try {
        await publicationCommand(org, item.publicId, "request", { description_en: english, description_ml: malayalam, sensitive, reviewed: true }, signal);
        if (!signal.aborted) { setConfirmRequest(false); setFormOpen(false); await reload(); }
      } catch (error) {
        if (!signal.aborted) { setConfirmRequest(false); setFormOpen(false); await state.reload(); }
        throw error;
      }
    });
  }
  return <section className={styles.panel} id="publication">
    <div className={styles.header}><h2 className="type-headline-md">{t("staffPub.heading")}</h2>
      <Button variant="secondary" size="sm" onClick={() => void state.reload()}>{t("staffPub.refresh")}</Button></div>
    <p className={styles.muted}>{t("staffPub.lead")}</p>
    <LoadState {...state}>
      {state.data ? <ReviewDecision key={state.data.revision + state.data.state + state.data.exceptionReason} org={org} review={state.data} itemStatus={item.status} onChanged={reload} /> :
        <p>{t("staffPub.noneRequested")}</p>}
      {item.status === "held" && <Button variant="secondary" onClick={() => {
        setEnglish(state.data?.descriptionEn ?? ""); setMalayalam(state.data?.descriptionMl ?? "");
        setSensitive(state.data?.sensitive ?? false); setConfirmed(false); setFormOpen(true);
      }}>{t("staffPub.prepareBtn")}</Button>}
    </LoadState>
    <Feedback command={command} />
    {formOpen && <form className={styles.form} onSubmit={request}>
      <Textarea label={t("staffPub.enLabel")} value={english} onChange={e => setEnglish(e.target.value)} maxLength={240} showCount softMaxLength={240} />
      <Textarea label={t("staffPub.mlLabel")} lang="ml" value={malayalam} onChange={e => setMalayalam(e.target.value)} maxLength={240} showCount softMaxLength={240} />
      <p className={styles.muted}>{t("staffPub.rulesNote")}</p>
      <Checkbox label={t("staffPub.sensitiveLabel")} checked={sensitive} onChange={e => setSensitive(e.target.checked)} />
      <Checkbox label={t("staffPub.confirmReviewedCheck")} checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />
      <div className={styles.actions}><Button variant="secondary" onClick={() => setFormOpen(false)}>{t("action.cancel")}</Button>
        <Button type="submit" disabled={!confirmed || (!english.trim() && !malayalam.trim()) || command.busy}>{t("staffPub.requestBtn")}</Button></div>
    </form>}
    <Dialog open={confirmRequest} onClose={() => { if (!command.busy) setConfirmRequest(false); }} title={t("staffPub.requestDialogTitle")}>
      <p>{t("staffPub.requestDialogBody")}</p>
      <Button busy={command.busy} onClick={saveRequest}>{t("staffPub.submitRequestBtn")}</Button>
    </Dialog>
  </section>;
}
