import { useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useParams } from "react-router-dom";
import { BrandMark, Drawer, Icon, IconButton, StatusBadge } from "../components";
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
  const { orgId } = useParams<{ orgId: string }>();
  const [drawerOpen, setDrawerOpen] = useState(false);

  const safeOrg = orgId ?? "preview-org";
  const basePath = `/staff/${safeOrg}`;

  const sidebarItems = [
    { label: "Desk Overview", to: basePath, icon: "inbox" as const, end: true },
    { label: "Found-Item Catalog", to: `${basePath}/inventory`, icon: "grid" as const, end: false },
    { label: "Item Intake", to: `${basePath}/inventory/new`, icon: "plus" as const, end: false },
    { label: "Pending Claims", to: `${basePath}/claims`, icon: "shield-check" as const, end: false },
    { label: "Handover Tasks", to: `${basePath}/handovers`, icon: "check-circle" as const, end: false },
  ];

  const mobileTabs = [
    { label: "Desk", to: basePath, icon: "inbox" as const, end: true },
    { label: "Catalog", to: `${basePath}/inventory`, icon: "grid" as const, end: false },
    { label: "Intake", to: `${basePath}/inventory/new`, icon: "plus" as const, end: false },
    { label: "Claims", to: `${basePath}/claims`, icon: "shield-check" as const, end: false },
  ];

  return (
    <div className={styles.shell}>
      <a href="#staff-main" className="skip-link">
        Skip to staff workspace
      </a>

      <aside className={styles.sidebar} aria-label="Staff Archive Sidebar">
        <div className={styles.sidebarTop}>
          <div className={styles.sidebarBrandRow}>
            <Link to={previewMode ? "/__dev/preview/staff" : basePath} style={{ textDecoration: "none" }}>
              <BrandMark compact size={24} />
            </Link>
            <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              ARCHIVE
            </span>
          </div>

          <div className={styles.orgBadgeBox}>
            <span className="type-label-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              Organization Context
            </span>
            <span className="type-title-md">
              {organizationLabel ?? "Verified Organization"}
            </span>
            {roleLabel && (
              <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                {roleLabel}
              </span>
            )}
            <span className={styles.orgContextCode}>{safeOrg}</span>
          </div>

          <nav aria-label="Staff navigation" className={styles.sidebarNav}>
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
            <StatusBadge label="Dev Shell Preview" tone="info" />
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
              <Link to="/staff" className="type-label-sm">
                Switch archive desk
              </Link>
              <Link to="/account" className="type-label-sm">
                Account &amp; profile
              </Link>
            </div>
          )}
        </div>
      </aside>

      <div className={styles.workspaceColumn}>
        <header className={styles.topBar}>
          <div className={styles.mobileBrand}>
            <BrandMark compact size={22} />
            <span className={["type-mono-sm", styles.mobileArchiveTag].join(" ")}>
              ARCHIVE
            </span>
          </div>

          <div className={styles.desktopHeaderMeta}>
            <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {organizationLabel ?? "STAFF ARCHIVE"}
            </span>
            {previewMode && <StatusBadge label="Dev Shell Preview" tone="info" />}
          </div>

          <div className={styles.topActions}>
            {previewMode ? (
              <span className={styles.intakeCta}>
                <Icon name="plus" size={16} />
                <span className={styles.intakeLabelFull}>Log found item</span>
                <span className={styles.intakeLabelShort}>Log item</span>
              </span>
            ) : (
              <Link to={`${basePath}/inventory/new`} className={styles.intakeCta} aria-label="Log found item">
                <Icon name="plus" size={16} />
                <span className={styles.intakeLabelFull}>Log found item</span>
                <span className={styles.intakeLabelShort}>Log item</span>
              </Link>
            )}

            <div className={styles.mobileMenuOnly}>
              <IconButton
                ariaLabel="Open staff archive navigation menu"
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

      <nav aria-label="Mobile staff navigation" className={styles.bottomNav}>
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
        title="Staff Archive Navigation"
        description={
          roleLabel
            ? `${organizationLabel ?? `Organization ${safeOrg}`} · ${roleLabel}`
            : (organizationLabel ?? `Organization ${safeOrg}`)
        }
      >
        <nav id="staff-mobile-drawer" aria-label="Secondary staff navigation" className={styles.sidebarNav}>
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
                <span>Switch archive desk</span>
              </NavLink>
              <NavLink
                to="/account"
                onClick={() => setDrawerOpen(false)}
                className={styles.sidebarLink}
              >
                <Icon name="lock" size={18} />
                <span>Account &amp; profile</span>
              </NavLink>
            </>
          )}
        </nav>
      </Drawer>
    </div>
  );
}
