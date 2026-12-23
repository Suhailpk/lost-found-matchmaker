import { useCallback, useState, type FormEvent } from "react";
import { Button, Checkbox, Dialog, Select, StatusBadge, Textarea, Alert } from "../../components";
import { getPublication, publicationCommand, type PublicationOperation, type PublicationReview, type StaffItem } from "../../api/staffInventoryApi";
import { useAuth } from "../../auth/AuthContext";
import { OwnerApiError } from "../../api/ownerReportsApi";
import { ArchivePhoto, Feedback, LoadState, useCommand, useLoad } from "./staffShared";
import styles from "./staff.module.css";

const manualReasons = [
  { value: "privacy", label: "Privacy or personal information" },
  { value: "incorrect_details", label: "Inaccurate public information" },
  { value: "custody_review", label: "Custody needs review" },
];
const photoReasons = [manualReasons[0], { value: "unsafe_photo", label: "No photograph can be safely published" }];

export function ReviewDecision({ org, review, itemStatus, onChanged }: {
  org: string; review: PublicationReview; itemStatus?: StaffItem["status"]; onChanged: () => Promise<void>;
}) {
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
    <div className={styles.actions}><StatusBadge label={review.state} tone={review.state === "published" ? "success" : "neutral"} />
      {review.sensitive && <StatusBadge label="Independent administrator review" tone="warning" />}</div>
    <div className={styles.reviewPreview}>
      <h3 className="type-title-md">Owner-visible preview</h3>
      {review.descriptionEn && <p>{review.descriptionEn}</p>}
      {review.descriptionMl && <p lang="ml">{review.descriptionMl}</p>}
      <p className={styles.muted}>{review.locationLabel}</p>
      {review.previews.length ? <div className={styles.grid}>{review.previews.map((src, index) => <ArchivePhoto key={src} src={src} alt={`Review photograph ${index + 1}`} />)}</div> :
        <p className={styles.muted}>No approved preview in this revision.</p>}
      <p className="type-mono-sm">Revision {review.revision}</p>
      {review.exceptionReason && <p>Photo exception: {review.exceptionReason.replaceAll("_", " ")}</p>}
    </div>
    <Feedback command={command} />
    {stale ? <Alert tone="warning" actions={<Button variant="secondary" onClick={() => void onChanged()}>Reload current revision</Button>}>Reload the current revision before deciding again.</Alert> : <>
      {pending && <Checkbox label="I have inspected the public description and all approved previews." checked={reviewed} onChange={e => setReviewed(e.target.checked)} />}
      <div className={styles.actions}>
        {pending && itemStatus === "held" && !review.sensitive && <Button disabled={!reviewed || command.busy || !review.approvedPreviewCount} onClick={() => open("publish")}>Publish item</Button>}
        {pending && admin && review.sensitive && <Button disabled={!reviewed || command.busy || (!review.approvedPreviewCount && !review.exceptionReason)} onClick={() => open("approve")}>Approve sensitive publication</Button>}
        {pending && admin && review.sensitive && !review.approvedPreviewCount && <Button variant="secondary" disabled={command.busy} onClick={() => open("photo-exception")}>Approve photo exception</Button>}
        {pending && admin && <Button variant="secondary" disabled={command.busy} onClick={() => open("reject")}>Reject review</Button>}
        {listed && <Button variant="secondary" disabled={command.busy} onClick={() => open("unpublish")}>Withdraw publication</Button>}
      </div>
      {pending && review.sensitive && <p className={styles.muted}>A different organization administrator must decide this request. Django enforces independence and current permissions.</p>}
    </>}
    <Dialog open={operation !== null} onClose={() => { if (!command.busy) setOperation(null); }}
      title="Confirm publication decision" description="The current revision and authority will be checked by the server.">
      <div className={styles.form}>
        <p>{operation?.replaceAll("-", " ")}</p>
        {needsReason && <Select label="Decision reason" required placeholder="Choose a reason" value={reason} onChange={e => setReason(e.target.value)} options={operation === "photo-exception" ? photoReasons : manualReasons} />}
        <div className={styles.actions}><Button variant="secondary" disabled={command.busy} onClick={() => setOperation(null)}>Cancel</Button>
          <Button busy={command.busy} disabled={needsReason && !reason} onClick={submit}>Confirm decision</Button></div>
      </div>
    </Dialog>
  </section>;
}

export function PublicationPanel({ org, item, onChanged }: { org: string; item: StaffItem; onChanged: () => Promise<void> }) {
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
  async function reload() { await onChanged(); }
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
    <div className={styles.header}><h2 className="type-headline-md">Publication review</h2>
      <Button variant="secondary" size="sm" onClick={() => void state.reload()}>Refresh review</Button></div>
    <p className={styles.muted}>Only reviewed general descriptions, approximate public location and approved sanitized photographs enter the catalog and matching index.</p>
    <LoadState {...state}>
      {state.data ? <ReviewDecision key={state.data.revision + state.data.state + state.data.exceptionReason} org={org} review={state.data} itemStatus={item.status} onChanged={reload} /> :
        <p>No publication revision has been requested.</p>}
      {item.status === "held" && <Button variant="secondary" onClick={() => {
        setEnglish(state.data?.descriptionEn ?? ""); setMalayalam(state.data?.descriptionMl ?? "");
        setSensitive(state.data?.sensitive ?? false); setConfirmed(false); setFormOpen(true);
      }}>Prepare publication review</Button>}
    </LoadState>
    <Feedback command={command} />
    {formOpen && <form className={styles.form} onSubmit={request}>
      <Textarea label="Reviewed public English description" value={english} onChange={e => setEnglish(e.target.value)} maxLength={240} showCount softMaxLength={240} />
      <Textarea label="Reviewed public Malayalam description" lang="ml" value={malayalam} onChange={e => setMalayalam(e.target.value)} maxLength={240} showCount softMaxLength={240} />
      <p className={styles.muted}>Maximum 240 characters per language. Keep serial numbers, links, identifying marks and private verification details out. Category or prior review may require independent approval even if unchecked.</p>
      <Checkbox label="Sensitive item" checked={sensitive} onChange={e => setSensitive(e.target.checked)} />
      <Checkbox label="I reviewed the public-safe text and approved photographs." checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />
      <div className={styles.actions}><Button variant="secondary" onClick={() => setFormOpen(false)}>Cancel</Button>
        <Button type="submit" disabled={!confirmed || (!english.trim() && !malayalam.trim()) || command.busy}>Request review</Button></div>
    </form>}
    <Dialog open={confirmRequest} onClose={() => { if (!command.busy) setConfirmRequest(false); }} title="Request publication review">
      <p>Confirm these public-safe details and the current approved photo snapshot.</p>
      <Button busy={command.busy} onClick={saveRequest}>Submit review request</Button>
    </Dialog>
  </section>;
}
