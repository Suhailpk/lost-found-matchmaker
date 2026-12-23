import { useCallback, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Alert, Button, Dialog, Input, Pagination, Select } from "../../components";
import { acceptReport, ITEM_STATUSES, listAssignedLocations, listFoundReports, listItems, listPendingReviews, listStaffCategories, PAGE_SIZE, rejectReport, type FoundReport, type StaffLocation } from "../../api/staffInventoryApi";
import type { CategoryItem } from "../../api/ownerReportsApi";
import { useAuth } from "../../auth/AuthContext";
import { RouterLinkButton } from "../owner/RouterLinkButton";
import { Empty, Feedback, LoadState, localReceiptTime, locationName, receiptIso, useCommand, useLoad, useOrg } from "./staffShared";
import { InventoryRows } from "./StaffInventoryPage";
import { ReviewDecision } from "./PublicationPanel";
import styles from "./staff.module.css";

function FoundReportQueue({ org, locations, categories }: { org: string; locations: StaffLocation[]; categories: CategoryItem[] }) {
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
          const item = await acceptReport(org, selected.report, receiptIso(receipt), signal);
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
    <div className={styles.header}><h2 className="type-headline-md">Submitted found reports</h2><Button variant="secondary" size="sm" onClick={() => void state.reload()}>Refresh reports</Button></div>
    <p className={styles.muted}>Pending reports on this page. Accept only upon actual physical receipt at the assigned intake desk.</p>
    <Feedback command={command} />
    <LoadState {...state}>
      {pending.length ? pending.map(report => <article className={styles.card} key={report.publicId}>
        <h3 className="type-title-md">{report.descriptionEn || report.descriptionMl}</h3>
        {report.descriptionEn && report.descriptionMl && <p lang="ml">{report.descriptionMl}</p>}
        <p className="type-mono-sm">{report.publicId}</p>
        <p>Category: {categories.find(c => c.publicId === report.category)?.nameEn ?? "Category unavailable"}</p>
        <p>Intake location: {locationName(locations, report.intakeLocation)}</p>
        <p>Date found: {report.foundOn ?? "Unknown"} · Submitted {new Date(report.createdAt).toLocaleDateString()}</p>
        <div className={styles.actions}><Button size="sm" onClick={() => { setReceipt(localReceiptTime()); setDecision({ report, action: "accept" }); }}>Receive report</Button>
          <Button size="sm" variant="secondary" onClick={() => { setReason(""); setDecision({ report, action: "reject" }); }}>Reject report</Button></div>
      </article>) : <Empty title="No pending reports on this page" description="Check other pages or register a directly received item." />}
      {state.data && <Pagination page={offset / PAGE_SIZE + 1} pageSize={PAGE_SIZE} totalItems={state.data.count} onPageChange={p => setOffset((p - 1) * PAGE_SIZE)} ariaLabel="Found reports pagination" />}
    </LoadState>
    <Dialog open={!!decision} onClose={() => { if (!command.busy) setDecision(null); }} title={decision?.action === "accept" ? "Confirm physical receipt" : "Reject found report"}>
      <div className={styles.form}>
        {decision?.action === "accept" ? <Input label="Actual receipt time" type="datetime-local" value={receipt} onChange={e => setReceipt(e.target.value)} /> :
          <Select label="Rejection reason" placeholder="Choose reason" value={reason} onChange={e => setReason(e.target.value)} options={[
            { value: "duplicate", label: "Duplicate" }, { value: "ineligible", label: "Ineligible" }, { value: "drop_off_failed", label: "Drop-off failed" }]} />}
        <Button busy={command.busy} disabled={decision?.action === "reject" && !reason} onClick={decide}>Confirm report decision</Button>
      </div>
    </Dialog>
  </section>;
}
function ReviewQueue({ org }: { org: string }) {
  const [offset, setOffset] = useState(0);
  const load = useCallback((signal: AbortSignal) => listPendingReviews(org, offset, signal), [org, offset]);
  const state = useLoad(load);
  return <section className={styles.panel} id="publication-reviews">
    <div className={styles.header}><h2 className="type-headline-md">Pending publication reviews</h2><Button variant="secondary" size="sm" onClick={() => void state.reload()}>Refresh reviews</Button></div>
    <LoadState {...state}>
      {state.data && <><p>{state.data.count} pending in your authorized review scope.</p>
        {state.data.results.length ? state.data.results.map(review => <article className={styles.card} key={review.revision + review.exceptionReason}>
          <h3 className="type-title-md">Publication review</h3><p className="type-mono-sm">{review.item}</p>
          <Link to={`/staff/${org}/inventory/${review.item}`}>Open assigned item record</Link>
          <ReviewDecision org={org} review={review} onChanged={state.reload} />
        </article>) : <Empty title="No pending reviews" description="Publication requests appear here when authorized." />}
        <Pagination page={offset / PAGE_SIZE + 1} pageSize={PAGE_SIZE} totalItems={state.data.count} onPageChange={p => setOffset((p - 1) * PAGE_SIZE)} ariaLabel="Publication reviews pagination" /></>}
    </LoadState>
  </section>;
}
export function StaffDashboardPage() {
  const org = useOrg();
  const { session } = useAuth();
  const membership = session.status === "authenticated" ? session.capabilities.organizations.find(o => o.publicId === org) : undefined;
  const load = useCallback(async (signal: AbortSignal) => {
    const [inventory, locations, categories] = await Promise.all([listItems(org, 0, signal), listAssignedLocations(org, signal), listStaffCategories(signal)]);
    return { inventory, locations, categories };
  }, [org]);
  const state = useLoad(load);
  const data = state.data;
  return <div className={styles.page}>
    <div className={styles.header}><div className={styles.heading}><h1 className="type-headline-lg">Staff desk overview</h1>
      <p className={styles.muted}>{membership?.name} · {membership?.role === "org_admin" ? "Organization administrator" : "Assigned staff"}</p></div>
      <div className={styles.actions}>
        <RouterLinkButton to={`/staff/${org}/handovers`} variant="secondary">Handover tasks</RouterLinkButton>
        <RouterLinkButton to={`/staff/${org}/inventory/new`} variant="primary">Register found item</RouterLinkButton>
      </div></div>
    <LoadState {...state}>
      {data && <>
        {!data.locations.length && <Alert tone="warning">No current custody location assignments.</Alert>}
        <section className={styles.panel}><h2 className="type-headline-md">Assigned custody locations</h2>
          <ul>{data.locations.map(location => <li key={location.publicId}>{location.name} · {location.code}</li>)}</ul>
          <Link to="/staff">Switch organization</Link>
        </section>
        <section className={styles.section}><div className={styles.header}><h2 className="type-headline-md">Inventory overview</h2>
          <Link to={`/staff/${org}/inventory`}>Open catalog</Link></div>
          <div className={styles.metrics}><div className={styles.metric}><span>Assigned total</span><strong className={styles.metricValue}>{data.inventory.count}</strong></div>
            {ITEM_STATUSES.map(status => <div className={styles.metric} key={status}><span>{status[0].toUpperCase() + status.slice(1)}</span><strong className={styles.metricValue}>{data.inventory.results.filter(item => item.status === status).length}</strong></div>)}</div>
          <p className={styles.muted}>Status counts reflect the first {data.inventory.results.length} loaded records only.</p>
        </section>
        <section className={styles.panel}><h2 className="type-headline-md">Recently received in loaded records</h2>
          {data.inventory.results.length ? <InventoryRows items={[...data.inventory.results].sort((a,b) => b.receivedAt.localeCompare(a.receivedAt)).slice(0,5)} {...data} org={org} /> :
            <Empty title="No recovered belongings" description="Register a physical receipt to begin." />}
        </section>
        <div className={styles.split}><ReviewQueue org={org} /><FoundReportQueue org={org} locations={data.locations} categories={data.categories} /></div>
      </>}
    </LoadState>
  </div>;
}
