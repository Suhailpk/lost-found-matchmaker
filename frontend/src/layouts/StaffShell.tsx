import { useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useParams } from "react-router-dom";
import { BrandMark, Drawer, Icon, IconButton, LanguageSwitcher, StatusBadge } from "../components";
import { useI18n } from "../i18n";
import styles from "./StaffShell.module.css";

export interface StaffShellProps {
  /** Development-only visual preview flag; never grants live API access. */
  previewMode?: boolean;
  organizationLabel?: string;
  roleLabel?: string;
  children?: ReactNode;
}

export function StaffShell({
  previewMode = false,
  organizationLabel,
  roleLabel,
  children,
}: StaffShellProps) {
  const { t } = useI18n();
  const { orgId } = useParams<{ orgId: string }>();
  const [drawerOpen, setDrawerOpen] = useState(false);

  const safeOrg = orgId ?? "preview-org";
  const basePath = `/staff/${safeOrg}`;

  const sidebarItems = [
    { label: t("staff.nav.deskOverview"), to: basePath, icon: "inbox" as const, end: true },
    { label: t("staff.nav.catalog"), to: `${basePath}/inventory`, icon: "grid" as const, end: false },
    { label: t("staff.nav.intake"), to: `${basePath}/inventory/new`, icon: "plus" as const, end: false },
    { label: t("staff.nav.claims"), to: `${basePath}/claims`, icon: "shield-check" as const, end: false },
    { label: t("staff.nav.handovers"), to: `${basePath}/handovers`, icon: "check-circle" as const, end: false },
  ];

  const mobileTabs = [
    { label: t("staff.mobile.desk"), to: basePath, icon: "inbox" as const, end: true },
    { label: t("staff.mobile.catalog"), to: `${basePath}/inventory`, icon: "grid" as const, end: false },
    { label: t("staff.mobile.intake"), to: `${basePath}/inventory/new`, icon: "plus" as const, end: false },
    { label: t("staff.mobile.claims"), to: `${basePath}/claims`, icon: "shield-check" as const, end: false },
  ];

  const orgDisplayName = organizationLabel ?? t("staff.drawerOrgFallback", { org: safeOrg });

  return (
    <div className={styles.shell}>
      <a href="#staff-main" className="skip-link">
        {t("nav.skipStaff")}
      </a>

      <aside className={styles.sidebar} aria-label={t("staff.sidebarAria")}>
        <div className={styles.sidebarTop}>
          <div className={styles.sidebarBrandRow}>
            <Link to={previewMode ? "/__dev/preview/staff" : basePath} style={{ textDecoration: "none" }}>
              <BrandMark compact size={24} />
            </Link>
            <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {t("brand.archiveTag")}
            </span>
          </div>

          <div className={styles.orgBadgeBox}>
            <span className="type-label-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {t("staff.orgContext")}
            </span>
            <span className="type-title-md">
              {organizationLabel ?? t("staff.verifiedOrg")}
            </span>
            {roleLabel && (
              <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                {roleLabel}
              </span>
            )}
            <span className={styles.orgContextCode}>{safeOrg}</span>
          </div>

          <nav aria-label={t("staff.navAria")} className={styles.sidebarNav}>
            {sidebarItems.map((item) =>
              previewMode ? (
                <span
                  key={item.to}
                  aria-current={item.end ? "page" : undefined}
                  className={[
                    styles.sidebarLink,
                    item.end ? styles.sidebarLinkActive : "",
                  ]
                    .filter(Boolean)
                    .join(" ")}
                >
                  <Icon name={item.icon} size={18} />
                  <span>{item.label}</span>
                </span>
              ) : (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    [styles.sidebarLink, isActive ? styles.sidebarLinkActive : ""]
                      .filter(Boolean)
                      .join(" ")
                  }
                >
                  <Icon name={item.icon} size={18} />
                  <span>{item.label}</span>
                </NavLink>
              ),
            )}
          </nav>
        </div>

        <div className={styles.sidebarFooter}>
          {previewMode ? (
            <StatusBadge label={t("owner.devPreview")} tone="info" />
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-sm)" }}>
              <LanguageSwitcher compact />
              <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
                <Link to="/staff" className="type-label-sm">
                  {t("staff.switchDesk")}
                </Link>
                <Link to="/account" className="type-label-sm">
                  {t("staff.accountProfile")}
                </Link>
              </div>
            </div>
          )}
        </div>
      </aside>

      <div className={styles.workspaceColumn}>
        <header className={styles.topBar}>
          <div className={styles.mobileBrand}>
            <BrandMark compact size={22} />
            <span className={["type-mono-sm", styles.mobileArchiveTag].join(" ")}>
              {t("brand.archiveTag")}
            </span>
          </div>

          <div className={styles.desktopHeaderMeta}>
            <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {organizationLabel ?? t("staff.headerFallback")}
            </span>
            {previewMode && <StatusBadge label={t("owner.devPreview")} tone="info" />}
          </div>

          <div className={styles.topActions}>
            {previewMode ? (
              <span className={styles.intakeCta}>
                <Icon name="plus" size={16} />
                <span className={styles.intakeLabelFull}>{t("staff.logFoundItem")}</span>
                <span className={styles.intakeLabelShort}>{t("staff.logItemShort")}</span>
              </span>
            ) : (
              <Link to={`${basePath}/inventory/new`} className={styles.intakeCta} aria-label={t("staff.logFoundItem")}>
                <Icon name="plus" size={16} />
                <span className={styles.intakeLabelFull}>{t("staff.logFoundItem")}</span>
                <span className={styles.intakeLabelShort}>{t("staff.logItemShort")}</span>
              </Link>
            )}

            <div className={styles.mobileMenuOnly}>
              <IconButton
                ariaLabel={t("staff.openMenu")}
                aria-expanded={drawerOpen}
                aria-controls="staff-mobile-drawer"
                icon={<Icon name="menu" size={20} />}
                onClick={() => setDrawerOpen(true)}
              />
            </div>
          </div>
        </header>

        <main id="staff-main" className={styles.main} tabIndex={-1}>
          {children ?? <Outlet />}
        </main>
      </div>

      <nav aria-label={t("staff.mobileNavAria")} className={styles.bottomNav}>
        {mobileTabs.map((tab) =>
          previewMode ? (
            <span
              key={tab.to}
              aria-current={tab.end ? "page" : undefined}
              className={[
                styles.bottomNavItem,
                tab.end ? styles.bottomNavItemActive : "",
              ]
                .filter(Boolean)
                .join(" ")}
            >
              <Icon name={tab.icon} size={20} />
              <span>{tab.label}</span>
            </span>
          ) : (
            <NavLink
              key={tab.to}
              to={tab.to}
              end={tab.end}
              className={({ isActive }) =>
                [
                  styles.bottomNavItem,
                  isActive ? styles.bottomNavItemActive : "",
                ]
                  .filter(Boolean)
                  .join(" ")
              }
            >
              <Icon name={tab.icon} size={20} />
              <span>{tab.label}</span>
            </NavLink>
          ),
        )}
      </nav>

      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title={t("staff.drawerTitle")}
        description={roleLabel ? `${orgDisplayName} · ${roleLabel}` : orgDisplayName}
      >
        <div style={{ marginBottom: "var(--space-md)" }}>
          <LanguageSwitcher />
        </div>
        <nav id="staff-mobile-drawer" aria-label={t("staff.secondaryNavAria")} className={styles.sidebarNav}>
          {sidebarItems.map((item) =>
            previewMode ? (
              <span key={item.to} className={styles.sidebarLink}>
                <Icon name={item.icon} size={18} />
                <span>{item.label}</span>
              </span>
            ) : (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => setDrawerOpen(false)}
                className={({ isActive }) =>
                  [styles.sidebarLink, isActive ? styles.sidebarLinkActive : ""]
                    .filter(Boolean)
                    .join(" ")
                }
              >
                <Icon name={item.icon} size={18} />
                <span>{item.label}</span>
              </NavLink>
            ),
          )}
          {!previewMode && (
            <>
              <NavLink
                to="/staff"
                onClick={() => setDrawerOpen(false)}
                className={styles.sidebarLink}
              >
                <Icon name="layers" size={18} />
                <span>{t("staff.switchDesk")}</span>
              </NavLink>
              <NavLink
                to="/account"
                onClick={() => setDrawerOpen(false)}
                className={styles.sidebarLink}
              >
                <Icon name="lock" size={18} />
                <span>{t("staff.accountProfile")}</span>
              </NavLink>
            </>
          )}
        </nav>
      </Drawer>
    </div>
  );
}
