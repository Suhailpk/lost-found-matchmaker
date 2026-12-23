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
import { localizedCategoryTitle, useI18n } from "../../i18n";
import { Feedback, ItemStatusBadge, LoadState, locationName, useCommand, useLoad, useOrg } from "./staffShared";
import { PhotographPanel } from "./PhotographPanel";
import { PublicationPanel } from "./PublicationPanel";
import styles from "./staff.module.css";

function PrivatePanel({ org, item, editable }: { org: string; item: string; editable: boolean }) {
  const { t } = useI18n();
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
        if (!signal.aborted) { setFields(saved); command.setNotice(t("staffItem.privateSaved")); }
      } catch (error) { if (!signal.aborted) await state.reload(); throw error; }
    });
  }
  return <section className={`${styles.panel} ${styles.private}`}>
    <h2 className="type-headline-md">{t("staffItem.privateHeading")}</h2>
    <p className={styles.muted}>{t("staffItem.privateLead")}</p>
    <Feedback command={command} />
    <LoadState {...state}>
      <form className={styles.form} onSubmit={save}>
        <Input label={t("staffIntake.serialLabel")} value={fields.serial_number} maxLength={128} readOnly={!editable} onChange={e => setFields({ ...fields, serial_number: e.target.value })} />
        <Textarea label={t("staffIntake.notesLabel")} value={fields.verification_notes} maxLength={4000} readOnly={!editable} onChange={e => setFields({ ...fields, verification_notes: e.target.value })} />
        {editable && <Button type="submit" busy={command.busy}>{t("staffItem.savePrivateBtn")}</Button>}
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
  const { t } = useI18n();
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
          command.setNotice(t("staffTransfer.transferredNotice", { location: selectedDest.name }));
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
      <h2 id="custody-transfer-heading" className="type-headline-md">{t("staffTransfer.heading")}</h2>
      <p className={styles.muted}>
        {t("staffTransfer.currentPrefix")} <strong>{locationName(locations, item.custodyLocation, t)}</strong>. {t("staffTransfer.disclosure")}
      </p>
      <Feedback command={command} />
      {item.status !== "held" ? (
        <Alert tone="info" title={t("staffTransfer.unavailableTitle")}>
          <span>
            {t("staffTransfer.unavailableLead")}{" "}
            {item.status === "listed"
              ? t("staffTransfer.unavailableBody")
              : item.status === "reserved"
                ? t("staffTransfer.unavailableReserved")
                : t("staffTransfer.unavailableReturned")}
          </span>
        </Alert>
      ) : destinations.length === 0 ? (
        <p className={styles.muted}>
          {t("staffTransfer.noOtherLocations")}
        </p>
      ) : (
        <div className={styles.form}>
          <Select
            label={t("staffTransfer.destLabel")}
            placeholder={t("staffTransfer.destPlaceholder")}
            value={destination}
            onChange={(e) => setDestination(e.target.value)}
            options={destinations.map((loc) => ({
              value: loc.publicId,
              label: `${loc.name} (${loc.code})`,
            }))}
            disabled={command.busy}
            hint={t("staffTransfer.destHint")}
          />
          <div className={styles.actions}>
            <Button
              type="button"
              variant="secondary"
              disabled={!selectedDest || command.busy}
              onClick={() => setConfirmOpen(true)}
            >
              {t("staffTransfer.cta")}
            </Button>
          </div>
          <ConfirmationDialog
            open={confirmOpen}
            onClose={() => setConfirmOpen(false)}
            onConfirm={() => void confirmTransfer()}
            title={t("staffTransfer.confirmTitle")}
            description={t("staffTransfer.confirmDesc", {
              from: locationName(locations, item.custodyLocation, t),
              to: selectedDest?.name ?? t("staffTransfer.selectedFallback"),
            })}
            confirmLabel={t("staffTransfer.confirmBtn")}
            busy={command.busy}
          />
        </div>
      )}
    </section>
  );
}

function Detail({ org, itemId }: { org: string; itemId: string }) {
  const { locale, t, formatCalendarDate, formatDateTime } = useI18n();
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
  const matchedCat = data?.categories.find(row => row.publicId === data.item.category);
  return <div className={styles.page}>
    <Link to={`/staff/${org}/inventory`}>{t("staffIntake.backCatalog")}</Link>
    <LoadState {...state}>
      {data && <>
        <div className={styles.header}><div className={styles.heading}><h1 className="type-headline-lg">{t("staffItem.title")}</h1>
          <p className="type-mono-sm">{data.item.publicId}</p></div><ItemStatusBadge status={data.item.status} /></div>
        <section className={styles.panel}>
          <h2 className="type-headline-md">{t("staffItem.overviewHeading")}</h2>
          <dl className={styles.dl}>
            <div><dt>{t("staffItem.dtCategory")}</dt><dd>{matchedCat ? localizedCategoryTitle(matchedCat, locale) : t("staffShared.categoryUnavailable")}</dd></div>
            <div><dt>{t("staffItem.dtDescEn")}</dt><dd>{data.item.descriptionEn || t("staffItem.notProvided")}</dd></div>
            <div><dt>{t("staffItem.dtDescMl")}</dt><dd lang="ml">{data.item.descriptionMl || t("staffItem.notProvided")}</dd></div>
            <div><dt>{t("staffItem.dtReceived")}</dt><dd>{formatDateTime(data.item.receivedAt)}</dd></div>
            <div><dt>{t("staffItem.dtFoundOn")}</dt><dd>{data.item.foundOn ? formatCalendarDate(data.item.foundOn) : t("common.unknown")}</dd></div>
            <div><dt>{t("staffItem.dtFoundLoc")}</dt><dd>{locationName(data.locations, data.item.foundLocation, t)}</dd></div>
            <div><dt>{t("staffItem.dtHint")}</dt><dd>{data.item.foundLocationHint || t("staffItem.notProvided")}</dd></div>
            <div><dt>{t("staffItem.dtCustody")}</dt><dd>{locationName(data.locations, data.item.custodyLocation, t)}</dd></div>
          </dl>
          <p className={styles.muted}>{t("staffItem.intakeFixedNote")}</p>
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
  const { t } = useI18n();
  const org = useOrg(); const { itemId } = useParams<{ itemId: string }>();
  if (!isValidUuid(itemId)) return <Alert tone="error">{t("staffItem.invalidId")}</Alert>;
  return <Detail key={org + itemId.toLowerCase()} org={org} itemId={itemId.toLowerCase()} />;
}
