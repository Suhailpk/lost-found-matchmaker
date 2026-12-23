import { useCallback, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Alert, Button, ImageUpload, Input, Select, Textarea } from "../../components";
import { listAssignedLocations, listStaffCategories, receiveItem, uploadImage, putPrivateDetails, listImages, type StaffItem, type Receipt } from "../../api/staffInventoryApi";
import { OwnerApiError } from "../../api/ownerReportsApi";
import { Feedback, LoadState, localReceiptTime, receiptIso, useCommand, useLoad, useOrg } from "./staffShared";
import styles from "./staff.module.css";

export function StaffIntakePage() {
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
    if (!signal.aborted) { setDone(true); command.setNotice("Receipt saved. The item remains held until publication review."); }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (uncertain || uploadUncertain || done) return;
    const fields = new FormData(event.currentTarget);
    const value = (name: string) => String(fields.get(name) ?? "");
    void command.run(async signal => {
      if (!received.current) {
        const en = value("description_en"), ml = value("description_ml");
        if (!en.trim() && !ml.trim()) { command.setError("Enter an English or Malayalam / Manglish description."); return; }
        const body: Receipt = { category: value("category"), custody_location: value("custody_location"), received_at: receiptIso(receivedAt),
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
    <Link to={`/staff/${org}/inventory`}>← Found-item catalog</Link>
    <div className={styles.heading}><h1 className="type-headline-lg">Log recovered belonging</h1>
      <p className={styles.muted}>Record physical receipt into your assigned custody. Public listing is a separate review.</p></div>
    <Feedback command={command} />
    {uncertain && <Alert tone="warning">The receipt outcome is uncertain. Do not submit it again. Check the inventory for the existing record before starting a new receipt.</Alert>}
    {created && <Alert tone="success" title="Receipt recorded"><Link to={`/staff/${org}/inventory/${created.publicId}`}>Open held item {created.publicId}</Link>. Continue here or resume on its detail page.</Alert>}
    {uploadUncertain && <Alert tone="warning">A photograph upload did not return a confirmed result. Open the existing item, inspect its photographs and upload only those missing. The receipt will never be repeated.</Alert>}
    <LoadState {...options}>
      {options.data && <form className={styles.form} onSubmit={submit}>
        <fieldset className={styles.panel} disabled={command.busy || !!created || uncertain}>
          <legend className="type-title-lg">Item identification &amp; discovery</legend>
          <Select name="category" label="Category" required placeholder="Choose category" options={options.data.categories.map(c => ({ value: c.publicId, label: c.nameEn }))} />
          <Textarea name="description_en" label="English description" maxLength={4000} />
          <Textarea name="description_ml" lang="ml" label="Malayalam / Manglish description" maxLength={4000} />
          <div className={styles.grid}>
            <Input name="received_at" label="Date and time received" required type="datetime-local" value={receivedAt} onChange={event => setReceivedAt(event.target.value)} max={localReceiptTime()} />
            <Input name="found_on" label="Date found (if known)" type="date" max={receivedAt.slice(0, 10)} />
          </div>
          <Select name="found_location" label="Found location (if assigned and known)" placeholder="Unknown or another discovery location" options={options.data.locations.map(l => ({ value: l.publicId, label: l.name }))} />
          <Input name="found_location_hint" label="Private discovery hint" maxLength={240} hint="Use a private hint if exact discovery location is not in your assigned locations." />
          <Select name="custody_location" label="Current custody location" required placeholder="Choose assigned location" options={options.data.locations.map(l => ({ value: l.publicId, label: l.name }))} />
        </fieldset>
        <fieldset className={`${styles.panel} ${styles.private}`} disabled={command.busy || done || uncertain}>
          <legend className="type-title-lg">Private verification details (optional)</legend>
          <Input label="Serial number" value={serial} maxLength={128} onChange={e => setSerial(e.target.value)} />
          <Textarea label="Verification notes" value={notes} maxLength={4000} onChange={e => setNotes(e.target.value)} />
        </fieldset>
        <fieldset className={styles.panel} disabled={command.busy || done || uncertain || uploadUncertain}>
          <legend className="type-title-lg">Reference photographs (optional)</legend>
          <ImageUpload label="Select a private photograph" value={file} onChange={setFile} disabled={command.busy || done || uploadUncertain}
            hint="Single-frame JPEG/PNG, up to 8 MiB each. Server checks pixel and edge limits." privacyNotice="Photographs remain private until explicitly moderated." />
          <Button variant="secondary" disabled={!file} onClick={enqueue}>Add to upload queue</Button>
          {queuedFiles.length > 0 && <ul>{queuedFiles.map((f, index) => <li key={index}>{f.name} <Button size="sm" variant="quiet" onClick={() => { files.current = files.current.filter((_, i) => i !== index); setQueuedFiles(files.current); }}>Remove</Button></li>)}</ul>}
          {file && <Alert tone="info">Add the selected photograph to the queue before registering.</Alert>}
        </fieldset>
        {!done && !uploadUncertain && <Button type="submit" busy={command.busy} disabled={uncertain || !!file || !options.data.locations.length || !options.data.categories.length}>{created ? "Resume remaining receipt steps" : "Register held item"}</Button>}
      </form>}
    </LoadState>
  </div>;
}
