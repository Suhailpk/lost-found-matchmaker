import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Button, Input, Pagination, Select } from "../../components";
import { firstImage, ITEM_STATUSES, listAssignedLocations, listItems, listStaffCategories, PAGE_SIZE, type StaffItem, type StaffLocation } from "../../api/staffInventoryApi";
import type { CategoryItem } from "../../api/ownerReportsApi";
import { RouterLinkButton } from "../owner/RouterLinkButton";
import { ArchivePhoto, Empty, ItemStatusBadge, LoadState, locationName, useLoad, useOrg } from "./staffShared";
import styles from "./staff.module.css";

export function categoryName(categories: CategoryItem[], item: StaffItem) {
  return categories.find(category => category.publicId === item.category)?.nameEn ?? "Category unavailable";
}
export function InventoryRows({ items, categories, locations, org }: { items: StaffItem[]; categories: CategoryItem[]; locations: StaffLocation[]; org: string }) {
  return <table className={styles.table} aria-label="Found-item inventory">
    <thead><tr><th scope="col">Item description</th><th scope="col">Category</th><th scope="col">Custody</th><th scope="col">Received</th><th scope="col">Status</th></tr></thead>
    <tbody>{items.map(item => <tr key={item.publicId}>
      <td><Link to={`/staff/${org}/inventory/${item.publicId}`}>{item.descriptionEn || item.descriptionMl}</Link>
        <p className="type-mono-sm">{item.publicId}</p></td>
      <td><span className={styles.mobileLabel}>Category:</span>{categoryName(categories, item)}</td>
      <td><span className={styles.mobileLabel}>Custody:</span>{locationName(locations, item.custodyLocation)}</td>
      <td><span className={styles.mobileLabel}>Received:</span>{new Date(item.receivedAt).toLocaleDateString()}</td>
      <td><ItemStatusBadge status={item.status} /></td>
    </tr>)}</tbody>
  </table>;
}
function GalleryCard({ item, org, categories, locations }: { item: StaffItem; org: string; categories: CategoryItem[]; locations: StaffLocation[] }) {
  const element = useRef<HTMLElement>(null);
  const [visible, setVisible] = useState(false);
  const [photo, setPhoto] = useState<string | null>(null);
  useEffect(() => {
    const node = element.current;
    if (!node || typeof IntersectionObserver === "undefined") { setVisible(true); return; }
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) { setVisible(true); observer.disconnect(); }
    });
    observer.observe(node); return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (!visible) return;
    const controller = new AbortController();
    void firstImage(org, item.publicId, controller.signal).then(image => {
      if (!controller.signal.aborted) setPhoto(image?.original ?? null);
    }).catch(() => { if (!controller.signal.aborted) setPhoto(null); });
    return () => controller.abort();
  }, [org, item.publicId, visible]);
  return <article ref={element} className={styles.card}>
    <ArchivePhoto src={photo} alt="Restricted inventory photograph" />
    <ItemStatusBadge status={item.status} />
    <h2 className="type-title-md"><Link to={`/staff/${org}/inventory/${item.publicId}`}>{item.descriptionEn || item.descriptionMl}</Link></h2>
    <p>{categoryName(categories, item)} · {locationName(locations, item.custodyLocation)}</p>
    <p className="type-mono-sm">{item.publicId}</p>
  </article>;
}
export function StaffInventoryPage() {
  const org = useOrg();
  const [offset, setOffset] = useState(0);
  const [view, setView] = useState<"table" | "gallery">("table");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [location, setLocation] = useState("");
  const load = useCallback(async (signal: AbortSignal) => {
    const [inventory, categories, locations] = await Promise.all([listItems(org, offset, signal), listStaffCategories(signal), listAssignedLocations(org, signal)]);
    return { inventory, categories, locations };
  }, [org, offset]);
  const state = useLoad(load);
  const data = state.data;
  const normalized = query.trim().normalize("NFC").toLocaleLowerCase();
  const matching = data?.inventory.results.filter(item => (!category || item.category === category) && (!status || item.status === status) &&
    (!location || item.custodyLocation === location) && (!normalized ||
      [item.descriptionEn, item.descriptionMl, item.publicId].some(value => value.normalize("NFC").toLocaleLowerCase().includes(normalized)))) ?? [];
  return <div className={styles.page}>
    <div className={styles.header}><div className={styles.heading}><h1 className="type-headline-lg">Found-item catalog</h1>
      <p className={styles.muted}>Browse belongings currently assigned to your archive locations.</p></div>
      <RouterLinkButton to={`/staff/${org}/inventory/new`} variant="primary">Register found item</RouterLinkButton></div>
    <div className={styles.panel}>
      <div className={styles.actions}>
        <Button variant={view === "table" ? "primary" : "secondary"} aria-pressed={view === "table"} onClick={() => setView("table")}>Table</Button>
        <Button variant={view === "gallery" ? "primary" : "secondary"} aria-pressed={view === "gallery"} onClick={() => setView("gallery")}>Gallery</Button>
        <Button variant="secondary" onClick={() => void state.reload()}>Refresh inventory</Button></div>
      <p className={styles.muted}>Search and filters apply only to the current page. Use pagination to inspect other records.</p>
      <div className={styles.filters}>
        <Input label="Search current page" value={query} onChange={event => setQuery(event.target.value)} />
        <Select label="Category filter" value={category} onChange={event => setCategory(event.target.value)} options={[{ value: "", label: "All categories" }, ...(data?.categories ?? []).map(c => ({ value: c.publicId, label: c.nameEn }))]} />
        <Select label="Status filter" value={status} onChange={event => setStatus(event.target.value)} options={[{ value: "", label: "All statuses" }, ...ITEM_STATUSES.map(s => ({ value: s, label: s }))]} />
        <Select label="Location filter" value={location} onChange={event => setLocation(event.target.value)} options={[{ value: "", label: "All assigned locations" }, ...(data?.locations ?? []).map(l => ({ value: l.publicId, label: l.name }))]} />
      </div>
      <LoadState {...state}>
        {data && <>
          <p role="status">{matching.length} matching records on this page · {data.inventory.count} assigned inventory records total</p>
          {matching.length ? view === "table" ? <InventoryRows {...data} items={matching} org={org} /> :
            <div className={styles.gallery}>{matching.map(item => <GalleryCard key={item.publicId} {...data} item={item} org={org} />)}</div> :
            <Empty title="No items on this page" description="Change current-page filters or navigate to another page." />}
          <Pagination page={offset / PAGE_SIZE + 1} pageSize={PAGE_SIZE} totalItems={data.inventory.count} onPageChange={p => setOffset((p - 1) * PAGE_SIZE)} />
        </>}
      </LoadState>
    </div>
  </div>;
}
