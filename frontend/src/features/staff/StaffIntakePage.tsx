import { useCallback, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Alert, Button, ImageUpload, Input, Select, Textarea } from "../../components";
import { listAssignedLocations, listStaffCategories, receiveItem, uploadImage, putPrivateDetails, listImages, type StaffItem, type Receipt } from "../../api/staffInventoryApi";
import { OwnerApiError } from "../../api/ownerReportsApi";
import { localizedCategoryTitle, useI18n } from "../../i18n";
import { Feedback, LoadState, localReceiptTime, receiptIso, useCommand, useLoad, useOrg } from "./staffShared";
import styles from "./staff.module.css";

export function StaffIntakePage() {
  const { locale, t } = useI18n();
  const org = useOrg();
  const load = useCallback(async (signal: AbortSignal) => {
    const [locations, categories] = await Promise.all([listAssignedLocations(org, signal), listStaffCategories(signal)]);
    return { locations, categories };
  }, [org]);
  const options = useLoad(load);
  const command = useCommand();
  const [created, setCreated] = useState<StaffItem | null>(null);
  const received = useRef<StaffItem | null>(null);
  const [uncertain, setUncertain] = useState(false);
  const [uploadUncertain, setUploadUncertain] = useState(false);
  const [queuedFiles, setQueuedFiles] = useState<File[]>([]);
  const files = useRef<File[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [serial, setSerial] = useState("");
  const [notes, setNotes] = useState("");
  const [privateSaved, setPrivateSaved] = useState(false);
  const [done, setDone] = useState(false);
  const [receivedAt, setReceivedAt] = useState(localReceiptTime);
  function enqueue() {
    if (!file) return;
    files.current = [...files.current, file]; setQueuedFiles(files.current); setFile(null);
  }
  async function finish(item: StaffItem, signal: AbortSignal) {
    while (files.current.length && !signal.aborted) {
      const pending = files.current[0];
      try { await uploadImage(org, item.publicId, pending, signal); }
      catch (error) {
        if (!signal.aborted) {
          setUploadUncertain(true);
          // Re-read existing photographs, then require human reconciliation.
          try { await listImages(org, item.publicId, signal); } catch { /* detail link remains available */ }
        }
        throw error;
      }
      if (signal.aborted) return;
      files.current = files.current.slice(1); setQueuedFiles(files.current);
    }
    if (!signal.aborted && !privateSaved && (serial.trim() || notes.trim())) {
      await putPrivateDetails(org, item.publicId, { serial_number: serial, verification_notes: notes }, signal);
      if (signal.aborted) return;
      setPrivateSaved(true);
    }
    if (!signal.aborted) { setDone(true); command.setNotice(t("staffIntake.savedNotice")); }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (uncertain || uploadUncertain || done) return;
    const fields = new FormData(event.currentTarget);
    const value = (name: string) => String(fields.get(name) ?? "");
    void command.run(async signal => {
      if (!received.current) {
        const en = value("description_en"), ml = value("description_ml");
        if (!en.trim() && !ml.trim()) { command.setError(t("staffIntake.descRequiredErr")); return; }
        const body: Receipt = { category: value("category"), custody_location: value("custody_location"), received_at: receiptIso(receivedAt, t),
          description_en: en, description_ml: ml, found_on: value("found_on") || null,
          found_location: value("found_location") || null, found_location_hint: value("found_location_hint") };
        try {
          received.current = await receiveItem(org, body, signal);
        } catch (error) {
          // Network errors and malformed success responses are ambiguous. Never resubmit this intake automatically.
          if (!signal.aborted && (!(error instanceof OwnerApiError) || error.status === 0 || error.status >= 500)) setUncertain(true);
          throw error;
        }
        if (signal.aborted) return;
        setCreated(received.current);
      }
      await finish(received.current, signal);
    });
  }
  return <div className={styles.page}>
    <Link to={`/staff/${org}/inventory`}>{t("staffIntake.backCatalog")}</Link>
    <div className={styles.heading}><h1 className="type-headline-lg">{t("staffIntake.title")}</h1>
      <p className={styles.muted}>{t("staffIntake.subtitle")}</p></div>
    <Feedback command={command} />
    {uncertain && <Alert tone="warning">{t("staffIntake.uncertainReceipt")}</Alert>}
    {created && <Alert tone="success" title={t("staffIntake.recordedTitle")}><Link to={`/staff/${org}/inventory/${created.publicId}`}>{t("staffIntake.openHeldPrefix", { id: created.publicId })}</Link>{t("staffIntake.recordedContinueSuffix")}</Alert>}
    {uploadUncertain && <Alert tone="warning">{t("staffIntake.uploadUncertain")}</Alert>}
    <LoadState {...options}>
      {options.data && <form className={styles.form} onSubmit={submit}>
        <fieldset className={styles.panel} disabled={command.busy || !!created || uncertain}>
          <legend className="type-title-lg">{t("staffIntake.sectionId")}</legend>
          <Select name="category" label={t("staffIntake.category")} required placeholder={t("staffIntake.categoryPlaceholder")} options={options.data.categories.map(c => ({ value: c.publicId, label: localizedCategoryTitle(c, locale) }))} />
          <Textarea name="description_en" label={t("staffIntake.descEn")} maxLength={4000} />
          <Textarea name="description_ml" lang="ml" label={t("staffIntake.descMl")} maxLength={4000} />
          <div className={styles.grid}>
            <Input name="received_at" label={t("staffIntake.receivedAt")} required type="datetime-local" value={receivedAt} onChange={event => setReceivedAt(event.target.value)} max={localReceiptTime()} />
            <Input name="found_on" label={t("staffIntake.foundOn")} type="date" max={receivedAt.slice(0, 10)} />
          </div>
          <Select name="found_location" label={t("staffIntake.foundLocation")} placeholder={t("staffIntake.foundLocationPlaceholder")} options={options.data.locations.map(l => ({ value: l.publicId, label: l.name }))} />
          <Input name="found_location_hint" label={t("staffIntake.foundHint")} maxLength={240} hint={t("staffIntake.foundHintHelp")} />
          <Select name="custody_location" label={t("staffIntake.custodyLocation")} required placeholder={t("staffIntake.custodyPlaceholder")} options={options.data.locations.map(l => ({ value: l.publicId, label: l.name }))} />
        </fieldset>
        <fieldset className={`${styles.panel} ${styles.private}`} disabled={command.busy || done || uncertain}>
          <legend className="type-title-lg">{t("staffIntake.sectionPrivate")}</legend>
          <Input label={t("staffIntake.serialLabel")} value={serial} maxLength={128} onChange={e => setSerial(e.target.value)} />
          <Textarea label={t("staffIntake.notesLabel")} value={notes} maxLength={4000} onChange={e => setNotes(e.target.value)} />
        </fieldset>
        <fieldset className={styles.panel} disabled={command.busy || done || uncertain || uploadUncertain}>
          <legend className="type-title-lg">{t("staffIntake.sectionPhotos")}</legend>
          <ImageUpload label={t("staffIntake.photoUploadLabel")} value={file} onChange={setFile} disabled={command.busy || done || uploadUncertain}
            hint={t("staffIntake.photoUploadHint")} privacyNotice={t("staffIntake.photoPrivacy")} />
          <Button variant="secondary" disabled={!file} onClick={enqueue}>{t("staffIntake.enqueueBtn")}</Button>
          {queuedFiles.length > 0 && <ul>{queuedFiles.map((f, index) => <li key={index}>{f.name} <Button size="sm" variant="quiet" onClick={() => { files.current = files.current.filter((_, i) => i !== index); setQueuedFiles(files.current); }}>{t("action.remove")}</Button></li>)}</ul>}
          {file && <Alert tone="info">{t("staffIntake.pendingEnqueueAlert")}</Alert>}
        </fieldset>
        {!done && !uploadUncertain && <Button type="submit" busy={command.busy} disabled={uncertain || !!file || !options.data.locations.length || !options.data.categories.length}>{created ? t("staffIntake.resumeBtn") : t("staffIntake.submitBtn")}</Button>}
      </form>}
    </LoadState>
  </div>;
}
