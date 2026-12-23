import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, Button, Checkbox, Dialog, ImageUpload, StatusBadge } from "../../components";
import { fetchPreparedPreview, imageCommand, listImages, uploadImage, type StaffImage, type ImageOperation } from "../../api/staffInventoryApi";
import { useI18n } from "../../i18n";
import { ArchivePhoto, Empty, Feedback, LoadState, useCommand, useLoad } from "./staffShared";
import styles from "./staff.module.css";

function PreviewApproval({ org, image, onClose, onChanged }: { org: string; image: StaffImage; onClose: () => void; onChanged: () => Promise<void> }) {
  const { t } = useI18n();
  const tRef = useRef(t);
  tRef.current = t;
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
    }).catch(() => { if (!controller.signal.aborted) setError(tRef.current("staffPhoto.previewUnavailable")); });
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [org, image]);
  function approve() {
    if (!preview || !reviewed || !loaded) return;
    void command.run(async signal => {
      try { await imageCommand(org, image.publicId, "approve", signal, preview.token); }
      catch (error) { if (!signal.aborted) { setReviewed(false); setError(t("staffPhoto.approvalFailed")); } throw error; }
      if (!signal.aborted) { onClose(); await onChanged(); }
    });
  }
  return <Dialog open onClose={() => { if (!command.busy) onClose(); }} title={t("staffPhoto.previewTitle")}
    description={t("staffPhoto.previewDesc")}>
    <div className={styles.form}>
      {error ? <Alert tone="error">{error}</Alert> : preview ? <>
        <img className={styles.photo} src={preview.url} alt={t("staffPhoto.previewImgAlt")} onLoad={() => setLoaded(true)} onError={() => setError(t("staffPhoto.previewDisplayError"))} />
        <Checkbox label={t("staffPhoto.previewConfirmCheck")} checked={reviewed} onChange={e => setReviewed(e.target.checked)} disabled={!loaded} />
        <Button busy={command.busy} disabled={!reviewed || !loaded} onClick={approve}>{t("staffPhoto.approveBtn")}</Button>
      </> : <p role="status">{t("staffPhoto.loadingPreview")}</p>}
      <Feedback command={command} />
      <Button variant="secondary" disabled={command.busy} onClick={onClose}>{t("action.close")}</Button>
    </div>
  </Dialog>;
}

export function PhotographPanel({ org, item, editable, onChanged }: {
  org: string; item: string; editable: boolean; onChanged: () => Promise<void>;
}) {
  const { t } = useI18n();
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
      if (!signal.aborted) { setFile(null); await Promise.all([state.reload(), onChanged()]); }
    });
  }
  function perform(image: StaffImage, operation: ImageOperation) {
    void command.run(async signal => {
      try { await imageCommand(org, image.publicId, operation, signal); }
      catch (error) {
        if (!signal.aborted) { setConfirm(null); await state.reload(); }
        throw error;
      }
      if (!signal.aborted) { setConfirm(null); await Promise.all([state.reload(), onChanged()]); }
    });
  }
  return <section className={styles.panel} id="photos">
    <div className={styles.header}><h2 className="type-headline-md">{t("staffPhoto.heading")}</h2>
      <Button size="sm" variant="secondary" onClick={() => void state.reload()}>{t("staffPhoto.refresh")}</Button></div>
    <p className={styles.muted}>{t("staffPhoto.lead")}</p>
    <Feedback command={command} />
    {uncertain && <Alert tone="warning" actions={<Button size="sm" variant="secondary" onClick={() => setUncertain(false)}>{t("staffPhoto.uncertainReset")}</Button>}>
      {t("staffPhoto.uncertainAlert")}
    </Alert>}
    {editable && <div className={styles.form}>
      <ImageUpload label={t("staffPhoto.addLabel")} value={file} onChange={setFile} disabled={command.busy || uncertain}
        hint={t("staffPhoto.addHint")}
        privacyNotice={t("staffPhoto.addPrivacy")} />
      <Button disabled={!file || uncertain} busy={command.busy} onClick={() => void upload()}>{t("staffPhoto.uploadBtn")}</Button>
    </div>}
    <LoadState {...state}>
      {state.data?.length ? <div className={styles.grid}>{state.data.map((image, index) => <article className={styles.card} key={image.publicId}>
        <ArchivePhoto src={image.original} alt={t("staffPhoto.originalAlt", { index: index + 1 })} />
        <div className={styles.actions}><StatusBadge label={image.visibility === "public" ? t("staffPhoto.statusApproved") : image.preview ? t("staffPhoto.statusPrepared") : t("staffPhoto.statusOriginal")} tone={image.visibility === "public" ? "success" : "neutral"} /></div>
        {image.preview && <ArchivePhoto src={image.preview} alt={t("staffPhoto.preparedAlt", { index: index + 1 })} />}
        {editable && <div className={styles.actions}>
          {image.visibility === "private" && !image.preview && <Button size="sm" variant="secondary" disabled={command.busy} onClick={() => perform(image, "prepare")}>{t("staffPhoto.prepareBtn")}</Button>}
          {image.visibility === "private" && image.preview && <Button size="sm" disabled={command.busy} onClick={() => setApproval(image)}>{t("staffPhoto.inspectBtn")}</Button>}
          {image.visibility === "public" && <Button size="sm" variant="secondary" disabled={command.busy} onClick={() => setConfirm({ image, operation: "revoke" })}>{t("staffPhoto.revokeBtn")}</Button>}
          <Button size="sm" variant="secondary" disabled={command.busy} onClick={() => setConfirm({ image, operation: "delete" })}>{t("staffPhoto.deleteBtn")}</Button>
        </div>}
      </article>)}</div> : <Empty title={t("staffPhoto.emptyTitle")} description={t("staffPhoto.emptyDesc")} />}
    </LoadState>
    {approval && (
      <PreviewApproval
        org={org}
        image={approval}
        onClose={() => setApproval(null)}
        onChanged={async () => {
          await Promise.all([state.reload(), onChanged()]);
        }}
      />
    )}
    <Dialog open={confirm !== null} onClose={() => { if (!command.busy) setConfirm(null); }} title={confirm?.operation === "delete" ? t("staffPhoto.deleteDialogTitle") : t("staffPhoto.revokeDialogTitle")}>
      <p>{t("staffPhoto.confirmDesc")}</p>
      <div className={styles.actions}><Button variant="secondary" disabled={command.busy} onClick={() => setConfirm(null)}>{t("action.cancel")}</Button>
        <Button busy={command.busy} onClick={() => { if (confirm) perform(confirm.image, confirm.operation); }}>{t("action.confirm")}</Button></div>
    </Dialog>
  </section>;
}
