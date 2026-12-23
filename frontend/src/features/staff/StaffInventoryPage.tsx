import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Button, Input, Pagination, Select } from "../../components";
import { firstImage, ITEM_STATUSES, listAssignedLocations, listItems, listStaffCategories, PAGE_SIZE, type StaffItem, type StaffLocation } from "../../api/staffInventoryApi";
import type { CategoryItem } from "../../api/ownerReportsApi";
import { localizedCategoryTitle, useI18n, type Locale, type TranslationKey } from "../../i18n";
import { RouterLinkButton } from "../owner/RouterLinkButton";
import { ArchivePhoto, Empty, ItemStatusBadge, LoadState, locationName, useLoad, useOrg } from "./staffShared";
import styles from "./staff.module.css";

export function categoryName(categories: CategoryItem[], item: StaffItem, locale: Locale = "en", t?: (key: TranslationKey) => string) {
  const match = categories.find(category => category.publicId === item.category);
  return match ? localizedCategoryTitle(match, locale) : (t ? t("staffShared.categoryUnavailable") : "Category unavailable");
}
export function InventoryRows({ items, categories, locations, org }: { items: StaffItem[]; categories: CategoryItem[]; locations: StaffLocation[]; org: string }) {
  const { locale, t, biText, formatShortDate } = useI18n();
  return <table className={styles.table} aria-label={t("staffInv.tableAria")}>
    <thead><tr><th scope="col">{t("staffInv.colDesc")}</th><th scope="col">{t("staffInv.colCategory")}</th><th scope="col">{t("staffInv.colCustody")}</th><th scope="col">{t("staffInv.colReceived")}</th><th scope="col">{t("staffInv.colStatus")}</th></tr></thead>
    <tbody>{items.map(item => <tr key={item.publicId}>
      <td><Link to={`/staff/${org}/inventory/${item.publicId}`}>{biText(item.descriptionEn, item.descriptionMl)}</Link>
        <p className="type-mono-sm">{item.publicId}</p></td>
      <td><span className={styles.mobileLabel}>{t("staffInv.mobileCat")}</span>{categoryName(categories, item, locale, t)}</td>
      <td><span className={styles.mobileLabel}>{t("staffInv.mobileCustody")}</span>{locationName(locations, item.custodyLocation, t)}</td>
      <td><span className={styles.mobileLabel}>{t("staffInv.mobileReceived")}</span>{formatShortDate(item.receivedAt)}</td>
      <td><ItemStatusBadge status={item.status} /></td>
    </tr>)}</tbody>
  </table>;
}
function GalleryCard({ item, org, categories, locations }: { item: StaffItem; org: string; categories: CategoryItem[]; locations: StaffLocation[] }) {
  const { locale, t, biText } = useI18n();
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
    <ArchivePhoto src={photo} alt={t("staffInv.galleryAlt")} />
    <ItemStatusBadge status={item.status} />
    <h2 className="type-title-md"><Link to={`/staff/${org}/inventory/${item.publicId}`}>{biText(item.descriptionEn, item.descriptionMl)}</Link></h2>
    <p>{categoryName(categories, item, locale, t)} · {locationName(locations, item.custodyLocation, t)}</p>
    <p className="type-mono-sm">{item.publicId}</p>
  </article>;
}
export function StaffInventoryPage() {
  const { locale, t, translateDynamicKey } = useI18n();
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
    <div className={styles.header}><div className={styles.heading}><h1 className="type-headline-lg">{t("staffInv.title")}</h1>
      <p className={styles.muted}>{t("staffInv.subtitle")}</p></div>
      <RouterLinkButton to={`/staff/${org}/inventory/new`} variant="primary">{t("staffDash.registerItem")}</RouterLinkButton></div>
    <div className={styles.panel}>
      <div className={styles.actions}>
        <Button variant={view === "table" ? "primary" : "secondary"} aria-pressed={view === "table"} onClick={() => setView("table")}>{t("staffInv.viewTable")}</Button>
        <Button variant={view === "gallery" ? "primary" : "secondary"} aria-pressed={view === "gallery"} onClick={() => setView("gallery")}>{t("staffInv.viewGallery")}</Button>
        <Button variant="secondary" onClick={() => void state.reload()}>{t("staffInv.refresh")}</Button></div>
      <p className={styles.muted}>{t("staffInv.filterScopeNote")}</p>
      <div className={styles.filters}>
        <Input label={t("staffInv.searchLabel")} value={query} onChange={event => setQuery(event.target.value)} />
        <Select label={t("staffInv.categoryFilter")} value={category} onChange={event => setCategory(event.target.value)} options={[{ value: "", label: t("staffInv.allCategories") }, ...(data?.categories ?? []).map(c => ({ value: c.publicId, label: localizedCategoryTitle(c, locale) }))]} />
        <Select label={t("staffInv.statusFilter")} value={status} onChange={event => setStatus(event.target.value)} options={[{ value: "", label: t("staffInv.allStatuses") }, ...ITEM_STATUSES.map(s => ({ value: s, label: translateDynamicKey(`status.item.${s}`, s) }))]} />
        <Select label={t("staffInv.locationFilter")} value={location} onChange={event => setLocation(event.target.value)} options={[{ value: "", label: t("staffInv.allLocations") }, ...(data?.locations ?? []).map(l => ({ value: l.publicId, label: l.name }))]} />
      </div>
      <LoadState {...state}>
        {data && <>
          <p role="status">{t("staffInv.countStatus", { matching: matching.length, total: data.inventory.count })}</p>
          {matching.length ? view === "table" ? <InventoryRows {...data} items={matching} org={org} /> :
            <div className={styles.gallery}>{matching.map(item => <GalleryCard key={item.publicId} {...data} item={item} org={org} />)}</div> :
            <Empty title={t("staffInv.emptyTitle")} description={t("staffInv.emptyDesc")} />}
          <Pagination page={offset / PAGE_SIZE + 1} pageSize={PAGE_SIZE} totalItems={data.inventory.count} onPageChange={p => setOffset((p - 1) * PAGE_SIZE)} />
        </>}
      </LoadState>
    </div>
  </div>;
}
