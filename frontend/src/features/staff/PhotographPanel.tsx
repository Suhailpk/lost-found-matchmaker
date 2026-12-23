import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Checkbox, Dialog, ImageUpload, StatusBadge } from "../../components";
import { fetchPreparedPreview, imageCommand, listImages, uploadImage, type StaffImage, type ImageOperation } from "../../api/staffInventoryApi";
import { ArchivePhoto, Empty, Feedback, LoadState, useCommand, useLoad } from "./staffShared";
import styles from "./staff.module.css";

function PreviewApproval({ org, image, onClose, onChanged }: { org: string; image: StaffImage; onClose: () => void; onChanged: () => Promise<void> }) {
  const [preview, setPreview] = useState<{ url: string; token: string } | null>(null);
  const [error, setError] = useState("");
  const [reviewed, setReviewed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const command = useCommand();
  useEffect(() => {
    const controller = new AbortController(); let url: string | undefined;
    void fetchPreparedPreview(org, image, controller.signal).then(result => {
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(result.blob);
      setPreview({ url, token: result.token });
    }).catch(() => { if (!controller.signal.aborted) setError("The prepared image is unavailable. Close this dialog and refresh photographs."); });
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [org, image]);
  function approve() {
    if (!preview || !reviewed || !loaded) return;
    void command.run(async signal => {
      try { await imageCommand(org, image.publicId, "approve", signal, preview.token); }
      catch (error) { if (!signal.aborted) { setReviewed(false); setError("Approval failed. Close and reload the current preview before attempting approval again."); } throw error; }
      if (!signal.aborted) { onClose(); await onChanged(); }
    });
  }
  return <Dialog open onClose={() => { if (!command.busy) onClose(); }} title="Inspect prepared public photograph"
    description="This sanitized derivative is the exact image associated with the current approval token.">
    <div className={styles.form}>
      {error ? <Alert tone="error">{error}</Alert> : preview ? <>
        <img className={styles.photo} src={preview.url} alt="Prepared public derivative for human review" onLoad={() => setLoaded(true)} onError={() => setError("The prepared image could not be displayed.")} />
        <Checkbox label="I inspected this preview and confirmed it is safe for public use." checked={reviewed} onChange={e => setReviewed(e.target.checked)} disabled={!loaded} />
        <Button busy={command.busy} disabled={!reviewed || !loaded} onClick={approve}>Approve photograph</Button>
      </> : <p role="status">Loading prepared photograph…</p>}
      <Feedback command={command} />
      <Button variant="secondary" disabled={command.busy} onClick={onClose}>Close</Button>
    </div>
  </Dialog>;
}

export function PhotographPanel({ org, item, editable, onChanged }: {
  org: string; item: string; editable: boolean; onChanged: () => Promise<void>;
}) {
  const load = useCallback((signal: AbortSignal) => listImages(org, item, signal), [org, item]);
  const state = useLoad(load);
  const command = useCommand();
  const [file, setFile] = useState<File | null>(null);
  const [approval, setApproval] = useState<StaffImage | null>(null);
  const [confirm, setConfirm] = useState<{ image: StaffImage; operation: ImageOperation } | null>(null);
  const [uncertain, setUncertain] = useState(false);
  async function upload() {
    if (!file) return;
    await command.run(async signal => {
      try { await uploadImage(org, item, file, signal); }
      catch (error) {
        if (!signal.aborted) { setUncertain(true); setFile(null); await state.reload(); }
        throw error;
      }
      if (!signal.aborted) { setFile(null); await onChanged(); }
    });
  }
  function perform(image: StaffImage, operation: ImageOperation) {
    void command.run(async signal => {
      try { await imageCommand(org, image.publicId, operation, signal); }
      catch (error) {
        if (!signal.aborted) { setConfirm(null); await state.reload(); }
        throw error;
      }
      if (!signal.aborted) { setConfirm(null); await onChanged(); }
    });
  }
  return <section className={styles.panel} id="photos">
    <div className={styles.header}><h2 className="type-headline-md">Photograph management</h2>
      <Button size="sm" variant="secondary" onClick={() => void state.reload()}>Refresh photographs</Button></div>
    <p className={styles.muted}>Originals are restricted staff media. Prepare and inspect the separate sanitized derivative before approving it for publication. Photograph changes may invalidate review or withdraw a listing.</p>
    <Feedback command={command} />
    {uncertain && <Alert tone="warning" actions={<Button size="sm" variant="secondary" onClick={() => setUncertain(false)}>I checked the current photographs</Button>}>
      The upload outcome may be uncertain. Inspect the refreshed inventory before selecting another file.
    </Alert>}
    {editable && <div className={styles.form}>
      <ImageUpload label="Add reference photograph" value={file} onChange={setFile} disabled={command.busy || uncertain}
        hint="JPEG or PNG, one frame, up to 8 MiB, 12 million pixels and 6000 px per edge. Server validates decoded content."
        privacyNotice="Private original; only an explicitly reviewed derivative can be published." />
      <Button disabled={!file || uncertain} busy={command.busy} onClick={() => void upload()}>Upload private photograph</Button>
    </div>}
    <LoadState {...state}>
      {state.data?.length ? <div className={styles.grid}>{state.data.map((image, index) => <article className={styles.card} key={image.publicId}>
        <ArchivePhoto src={image.original} alt={`Private original photograph ${index + 1}`} />
        <div className={styles.actions}><StatusBadge label={image.visibility === "public" ? "Approved preview" : image.preview ? "Prepared, private" : "Private original"} tone={image.visibility === "public" ? "success" : "neutral"} /></div>
        {image.preview && <ArchivePhoto src={image.preview} alt={`Prepared derivative ${index + 1}`} />}
        {editable && <div className={styles.actions}>
          {image.visibility === "private" && !image.preview && <Button size="sm" variant="secondary" disabled={command.busy} onClick={() => perform(image, "prepare")}>Prepare preview</Button>}
          {image.visibility === "private" && image.preview && <Button size="sm" disabled={command.busy} onClick={() => setApproval(image)}>Inspect &amp; approve</Button>}
          {image.visibility === "public" && <Button size="sm" variant="secondary" disabled={command.busy} onClick={() => setConfirm({ image, operation: "revoke" })}>Revoke preview</Button>}
          <Button size="sm" variant="secondary" disabled={command.busy} onClick={() => setConfirm({ image, operation: "delete" })}>Delete photograph</Button>
        </div>}
      </article>)}</div> : <Empty title="No photographs" description="Add a private reference photograph when permitted." />}
    </LoadState>
    {approval && <PreviewApproval org={org} image={approval} onClose={() => setApproval(null)} onChanged={onChanged} />}
    <Dialog open={confirm !== null} onClose={() => { if (!command.busy) setConfirm(null); }} title={confirm?.operation === "delete" ? "Delete photograph?" : "Revoke preview?"}>
      <p>This can withdraw the public listing or invalidate a publication review. Retention holds and server validation still apply.</p>
      <div className={styles.actions}><Button variant="secondary" disabled={command.busy} onClick={() => setConfirm(null)}>Cancel</Button>
        <Button busy={command.busy} onClick={() => { if (confirm) perform(confirm.image, confirm.operation); }}>Confirm</Button></div>
    </Dialog>
  </section>;
}
