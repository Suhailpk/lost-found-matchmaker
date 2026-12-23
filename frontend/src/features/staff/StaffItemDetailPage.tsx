import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Alert, Button, ConfirmationDialog, Input, Select, Textarea } from "../../components";
import {
  getItem,
  getPrivateDetails,
  listAssignedLocations,
  listStaffCategories,
  putPrivateDetails,
  transferItemCustody,
  type PrivateDetails,
  type StaffItem,
  type StaffLocation,
} from "../../api/staffInventoryApi";
import { OwnerApiError } from "../../api/ownerReportsApi";
import { isValidUuid } from "../../auth/sessionContract";
import { Feedback, ItemStatusBadge, LoadState, locationName, useCommand, useLoad, useOrg } from "./staffShared";
import { PhotographPanel } from "./PhotographPanel";
import { PublicationPanel } from "./PublicationPanel";
import styles from "./staff.module.css";

function PrivatePanel({ org, item, editable }: { org: string; item: string; editable: boolean }) {
  const command = useCommand();
  const load = useCallback(async (signal: AbortSignal) => {
    try { return await getPrivateDetails(org, item, signal); }
    catch (error) {
      if (error instanceof OwnerApiError && error.status === 404) {
        // The private details row is optional. Confirm the parent is still assigned.
        await getItem(org, item, signal);
        return { serial_number: "", verification_notes: "" };
      }
      throw error;
    }
  }, [org, item]);
  const state = useLoad(load);
  const [fields, setFields] = useState<PrivateDetails>({ serial_number: "", verification_notes: "" });
  useEffect(() => { if (state.data) setFields(state.data); }, [state.data]);
  function save(event: FormEvent) {
    event.preventDefault();
    void command.run(async signal => {
      try {
        const saved = await putPrivateDetails(org, item, fields, signal);
        if (!signal.aborted) { setFields(saved); command.setNotice("Private verification details saved."); }
      } catch (error) { if (!signal.aborted) await state.reload(); throw error; }
    });
  }
  return <section className={`${styles.panel} ${styles.private}`}>
    <h2 className="type-headline-md">Private verification details</h2>
    <p className={styles.muted}>Restricted staff information. Never copied into public descriptions or matching data.</p>
    <Feedback command={command} />
    <LoadState {...state}>
      <form className={styles.form} onSubmit={save}>
        <Input label="Serial number" value={fields.serial_number} maxLength={128} readOnly={!editable} onChange={e => setFields({ ...fields, serial_number: e.target.value })} />
        <Textarea label="Verification notes" value={fields.verification_notes} maxLength={4000} readOnly={!editable} onChange={e => setFields({ ...fields, verification_notes: e.target.value })} />
        {editable && <Button type="submit" busy={command.busy}>Save private details</Button>}
      </form>
    </LoadState>
  </section>;
}
function CustodyTransferPanel({
  org,
  item,
  locations,
  onTransferred,
}: {
  org: string;
  item: StaffItem;
  locations: StaffLocation[];
  onTransferred: () => Promise<void>;
}) {
  const command = useCommand();
  const [destination, setDestination] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);

  const destinations = locations.filter((loc) => loc.publicId !== item.custodyLocation);
  const selectedDest = destinations.find((loc) => loc.publicId === destination);

  useEffect(() => {
    setDestination("");
    setConfirmOpen(false);
  }, [item.custodyLocation, item.publicId]);

  async function confirmTransfer() {
    if (!selectedDest || command.busy) return;
    await command.run(async (signal) => {
      try {
        await transferItemCustody(org, item.publicId, selectedDest.publicId, signal);
        if (!signal.aborted) {
          setConfirmOpen(false);
          setDestination("");
          command.setNotice(`Custody transferred to ${selectedDest.name}.`);
          await onTransferred();
        }
      } catch (error) {
        if (!signal.aborted) {
          setConfirmOpen(false);
          await onTransferred();
        }
        throw error;
      }
    });
  }

  return (
    <section className={styles.panel} id="custody" aria-labelledby="custody-transfer-heading">
      <h2 id="custody-transfer-heading" className="type-headline-md">Custody &amp; transfer</h2>
      <p className={styles.muted}>
        Current custody location: <strong>{locationName(locations, item.custodyLocation)}</strong>. Unrestricted per-item custody movement logs and internal physical bin codes are not exposed by current API endpoints.
      </p>
      <Feedback command={command} />
      {item.status !== "held" ? (
        <Alert tone="info" title="Custody transfer unavailable for current status">
          <span>
            Only held inventory can transfer between assigned custody locations.{" "}
            {item.status === "listed"
              ? "Unpublish the item below to return it to held custody before transferring."
              : item.status === "reserved"
                ? "Reserved items are locked at the current location for approved claim handover."
                : "Returned items have completed recovery and cannot be transferred."}
          </span>
        </Alert>
      ) : destinations.length === 0 ? (
        <p className={styles.muted}>
          No other active custody locations are currently assigned to your account within this organization. Both origin and destination assignments are required for transfer.
        </p>
      ) : (
        <div className={styles.form}>
          <Select
            label="Destination custody location"
            placeholder="Select destination custody location"
            value={destination}
            onChange={(e) => setDestination(e.target.value)}
            options={destinations.map((loc) => ({
              value: loc.publicId,
              label: `${loc.name} (${loc.code})`,
            }))}
            disabled={command.busy}
            hint="Transfers are restricted to active locations within this organization where you hold an active assignment."
          />
          <div className={styles.actions}>
            <Button
              type="button"
              variant="secondary"
              disabled={!selectedDest || command.busy}
              onClick={() => setConfirmOpen(true)}
            >
              Review &amp; transfer custody
            </Button>
          </div>
          <ConfirmationDialog
            open={confirmOpen}
            onClose={() => setConfirmOpen(false)}
            onConfirm={() => void confirmTransfer()}
            title="Confirm custody transfer"
            description={`Transfer custody of this held item from ${locationName(locations, item.custodyLocation)} to ${selectedDest?.name ?? "selected destination"}?`}
            confirmLabel="Confirm transfer"
            busy={command.busy}
          />
        </div>
      )}
    </section>
  );
}

function Detail({ org, itemId }: { org: string; itemId: string }) {
  const load = useCallback(async (signal: AbortSignal) => {
    const [item, locations, categories] = await Promise.all([getItem(org, itemId, signal), listAssignedLocations(org, signal), listStaffCategories(signal)]);
    return { item, locations, categories };
  }, [org, itemId]);
  const state = useLoad(load);
  useEffect(() => {
    function revalidate() {
      if (document.visibilityState === "visible") void state.reload();
    }
    document.addEventListener("visibilitychange", revalidate);
    return () => document.removeEventListener("visibilitychange", revalidate);
  }, [state.reload]);
  const data = state.data;
  return <div className={styles.page}>
    <Link to={`/staff/${org}/inventory`}>← Found-item catalog</Link>
    <LoadState {...state}>
      {data && <>
        <div className={styles.header}><div className={styles.heading}><h1 className="type-headline-lg">Found item record</h1>
          <p className="type-mono-sm">{data.item.publicId}</p></div><ItemStatusBadge status={data.item.status} /></div>
        <section className={styles.panel}>
          <h2 className="type-headline-md">Item overview &amp; custody</h2>
          <dl className={styles.dl}>
            <div><dt>Category</dt><dd>{data.categories.find(row => row.publicId === data.item.category)?.nameEn ?? "Category unavailable"}</dd></div>
            <div><dt>English intake description</dt><dd>{data.item.descriptionEn || "Not provided"}</dd></div>
            <div><dt>Malayalam / Manglish intake description</dt><dd lang="ml">{data.item.descriptionMl || "Not provided"}</dd></div>
            <div><dt>Received</dt><dd>{new Date(data.item.receivedAt).toLocaleString()}</dd></div>
            <div><dt>Date found</dt><dd>{data.item.foundOn ?? "Unknown"}</dd></div>
            <div><dt>Found location</dt><dd>{locationName(data.locations, data.item.foundLocation)}</dd></div>
            <div><dt>Private discovery hint</dt><dd>{data.item.foundLocationHint || "Not provided"}</dd></div>
            <div><dt>Current custody</dt><dd>{locationName(data.locations, data.item.custodyLocation)}</dd></div>
          </dl>
          <p className={styles.muted}>Receipt fields are fixed upon intake. Custody transfers for held items are recorded on the audit trail below.</p>
        </section>
        <CustodyTransferPanel org={org} item={data.item} locations={data.locations} onTransferred={state.reload} />
        <PrivatePanel org={org} item={itemId} editable={data.item.status === "held" || data.item.status === "listed"} />
        <PhotographPanel org={org} item={itemId} editable={data.item.status === "held" || data.item.status === "listed"} onChanged={state.reload} />
        <PublicationPanel org={org} item={data.item} onChanged={state.reload} />
      </>}
    </LoadState>
  </div>;
}
export function StaffItemDetailPage() {
  const org = useOrg(); const { itemId } = useParams<{ itemId: string }>();
  if (!isValidUuid(itemId)) return <Alert tone="error">Invalid archive item identifier.</Alert>;
  return <Detail key={org + itemId.toLowerCase()} org={org} itemId={itemId.toLowerCase()} />;
}
