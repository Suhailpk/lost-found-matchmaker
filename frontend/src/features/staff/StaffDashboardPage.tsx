import { useCallback, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Alert, Button, Dialog, Input, Pagination, Select } from "../../components";
import { acceptReport, ITEM_STATUSES, listAssignedLocations, listFoundReports, listItems, listPendingReviews, listStaffCategories, PAGE_SIZE, rejectReport, type FoundReport, type StaffLocation } from "../../api/staffInventoryApi";
import type { CategoryItem } from "../../api/ownerReportsApi";
import { useAuth } from "../../auth/AuthContext";
import { localizedCategoryTitle, useI18n } from "../../i18n";
import { RouterLinkButton } from "../owner/RouterLinkButton";
import { Empty, Feedback, LoadState, localReceiptTime, locationName, receiptIso, useCommand, useLoad, useOrg } from "./staffShared";
import { InventoryRows } from "./StaffInventoryPage";
import { ReviewDecision } from "./PublicationPanel";
import styles from "./staff.module.css";

function FoundReportQueue({ org, locations, categories }: { org: string; locations: StaffLocation[]; categories: CategoryItem[] }) {
  const { locale, t, biText, formatCalendarDate, formatShortDate } = useI18n();
  const navigate = useNavigate();
  const [offset, setOffset] = useState(0);
  const load = useCallback((signal: AbortSignal) => listFoundReports(org, offset, signal), [org, offset]);
  const state = useLoad(load);
  const command = useCommand();
  const [decision, setDecision] = useState<{ report: FoundReport; action: "accept" | "reject" } | null>(null);
  const [reason, setReason] = useState("");
  const [receipt, setReceipt] = useState(localReceiptTime);
  const pending = state.data?.results.filter(report => report.status === "pending") ?? [];
  function decide() {
    if (!decision) return;
    const selected = decision;
    void command.run(async signal => {
      try {
        if (selected.action === "accept") {
          const item = await acceptReport(org, selected.report, receiptIso(receipt, t), signal);
          if (!signal.aborted) navigate(`/staff/${org}/inventory/${item.publicId}`);
        } else {
          await rejectReport(org, selected.report.publicId, reason, signal);
        }
      } finally {
        if (!signal.aborted) { setDecision(null); await state.reload(); }
      }
    });
  }
  return <section className={styles.panel} id="found-reports">
    <div className={styles.header}><h2 className="type-headline-md">{t("staffDash.foundReportsHeading")}</h2><Button variant="secondary" size="sm" onClick={() => void state.reload()}>{t("staffDash.refreshReports")}</Button></div>
    <p className={styles.muted}>{t("staffDash.foundReportsLead")}</p>
    <Feedback command={command} />
    <LoadState {...state}>
      {pending.length ? pending.map(report => {
        const matchedCat = categories.find(c => c.publicId === report.category);
        const catLabel = matchedCat ? localizedCategoryTitle(matchedCat, locale) : t("staffShared.categoryUnavailable");
        const secondaryText = locale === "ml" ? report.descriptionEn : report.descriptionMl;
        const secondaryLang = locale === "ml" ? "en" : "ml";
        return <article className={styles.card} key={report.publicId}>
          <h3 className="type-title-md">{biText(report.descriptionEn, report.descriptionMl)}</h3>
          {report.descriptionEn && report.descriptionMl && secondaryText && <p lang={secondaryLang}>{secondaryText}</p>}
          <p className="type-mono-sm">{report.publicId}</p>
          <p>{t("staffDash.reportCategory", { category: catLabel })}</p>
          <p>{t("staffDash.reportIntakeLoc", { location: locationName(locations, report.intakeLocation, t) })}</p>
          <p>{t("staffDash.reportDates", { foundOn: report.foundOn ? formatCalendarDate(report.foundOn) : t("common.unknown"), submitted: formatShortDate(report.createdAt) })}</p>
          <div className={styles.actions}><Button size="sm" onClick={() => { setReceipt(localReceiptTime()); setDecision({ report, action: "accept" }); }}>{t("staffDash.receiveReport")}</Button>
            <Button size="sm" variant="secondary" onClick={() => { setReason(""); setDecision({ report, action: "reject" }); }}>{t("staffDash.rejectReport")}</Button></div>
        </article>;
      }) : <Empty title={t("staffDash.noPendingReportsTitle")} description={t("staffDash.noPendingReportsDesc")} />}
      {state.data && <Pagination page={offset / PAGE_SIZE + 1} pageSize={PAGE_SIZE} totalItems={state.data.count} onPageChange={p => setOffset((p - 1) * PAGE_SIZE)} ariaLabel={t("staffDash.paginationReports")} />}
    </LoadState>
    <Dialog open={!!decision} onClose={() => { if (!command.busy) setDecision(null); }} title={decision?.action === "accept" ? t("staffDash.confirmReceiptTitle") : t("staffDash.rejectReportTitle")}>
      <div className={styles.form}>
        {decision?.action === "accept" ? <Input label={t("staffDash.receiptTimeLabel")} type="datetime-local" value={receipt} onChange={e => setReceipt(e.target.value)} /> :
          <Select label={t("staffDash.rejectionReasonLabel")} placeholder={t("staffDash.rejectionPlaceholder")} value={reason} onChange={e => setReason(e.target.value)} options={[
            { value: "duplicate", label: t("staffDash.reasonDuplicate") }, { value: "ineligible", label: t("staffDash.reasonIneligible") }, { value: "drop_off_failed", label: t("staffDash.reasonDropOffFailed") }]} />}
        <Button busy={command.busy} disabled={decision?.action === "reject" && !reason} onClick={decide}>{t("staffDash.confirmDecision")}</Button>
      </div>
    </Dialog>
  </section>;
}
function ReviewQueue({ org }: { org: string }) {
  const { t } = useI18n();
  const [offset, setOffset] = useState(0);
  const load = useCallback((signal: AbortSignal) => listPendingReviews(org, offset, signal), [org, offset]);
  const state = useLoad(load);
  return <section className={styles.panel} id="publication-reviews">
    <div className={styles.header}><h2 className="type-headline-md">{t("staffDash.pubReviewsHeading")}</h2><Button variant="secondary" size="sm" onClick={() => void state.reload()}>{t("staffDash.refreshReviews")}</Button></div>
    <LoadState {...state}>
      {state.data && <><p>{t("staffDash.pubReviewsScope", { count: state.data.count })}</p>
        {state.data.results.length ? state.data.results.map(review => <article className={styles.card} key={review.revision + review.exceptionReason}>
          <h3 className="type-title-md">{t("staffDash.pubReviewCardTitle")}</h3><p className="type-mono-sm">{review.item}</p>
          <Link to={`/staff/${org}/inventory/${review.item}`}>{t("staffDash.openItem")}</Link>
          <ReviewDecision org={org} review={review} onChanged={state.reload} />
        </article>) : <Empty title={t("staffDash.noPendingReviewsTitle")} description={t("staffDash.noPendingReviewsDesc")} />}
        <Pagination page={offset / PAGE_SIZE + 1} pageSize={PAGE_SIZE} totalItems={state.data.count} onPageChange={p => setOffset((p - 1) * PAGE_SIZE)} ariaLabel={t("staffDash.paginationReviews")} /></>}
    </LoadState>
  </section>;
}
export function StaffDashboardPage() {
  const { t, translateDynamicKey } = useI18n();
  const org = useOrg();
  const { session } = useAuth();
  const membership = session.status === "authenticated" ? session.capabilities.organizations.find(o => o.publicId === org) : undefined;
  const load = useCallback(async (signal: AbortSignal) => {
    const [inventory, locations, categories] = await Promise.all([listItems(org, 0, signal), listAssignedLocations(org, signal), listStaffCategories(signal)]);
    return { inventory, locations, categories };
  }, [org]);
  const state = useLoad(load);
  const data = state.data;
  const roleLabel = membership?.role === "org_admin" ? t("role.org_admin") : t("role.assignedStaff");
  return <div className={styles.page}>
    <div className={styles.header}><div className={styles.heading}><h1 className="type-headline-lg">{t("staffDash.title")}</h1>
      <p className={styles.muted}>{t("staffDash.roleSummary", { orgName: membership?.name ?? "", roleLabel })}</p></div>
      <div className={styles.actions}>
        <RouterLinkButton to={`/staff/${org}/handovers`} variant="secondary">{t("staffDash.handoverTasks")}</RouterLinkButton>
        <RouterLinkButton to={`/staff/${org}/inventory/new`} variant="primary">{t("staffDash.registerItem")}</RouterLinkButton>
      </div></div>
    <LoadState {...state}>
      {data && <>
        {!data.locations.length && <Alert tone="warning">{t("staffDash.noLocations")}</Alert>}
        <section className={styles.panel}><h2 className="type-headline-md">{t("staffDash.assignedLocations")}</h2>
          <ul>{data.locations.map(location => <li key={location.publicId}>{location.name} · {location.code}</li>)}</ul>
          <Link to="/staff">{t("staffDash.switchOrg")}</Link>
        </section>
        <section className={styles.section}><div className={styles.header}><h2 className="type-headline-md">{t("staffDash.inventoryOverview")}</h2>
          <Link to={`/staff/${org}/inventory`}>{t("staffDash.openCatalog")}</Link></div>
          <div className={styles.metrics}><div className={styles.metric}><span>{t("staffDash.assignedTotal")}</span><strong className={styles.metricValue}>{data.inventory.count}</strong></div>
            {ITEM_STATUSES.map(status => <div className={styles.metric} key={status}><span>{translateDynamicKey(`status.item.${status}`, status[0].toUpperCase() + status.slice(1))}</span><strong className={styles.metricValue}>{data.inventory.results.filter(item => item.status === status).length}</strong></div>)}</div>
          <p className={styles.muted}>{t("staffDash.statusCountsNote", { count: data.inventory.results.length })}</p>
        </section>
        <section className={styles.panel}><h2 className="type-headline-md">{t("staffDash.recentlyReceived")}</h2>
          {data.inventory.results.length ? <InventoryRows items={[...data.inventory.results].sort((a,b) => b.receivedAt.localeCompare(a.receivedAt)).slice(0,5)} {...data} org={org} /> :
            <Empty title={t("staffDash.noItemsTitle")} description={t("staffDash.noItemsDesc")} />}
        </section>
        <div className={styles.split}><ReviewQueue org={org} /><FoundReportQueue org={org} locations={data.locations} categories={data.categories} /></div>
      </>}
    </LoadState>
  </div>;
}
