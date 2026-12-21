import { useState, type ReactNode } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { BrandMark, Drawer, Icon, IconButton, StatusBadge } from "../components";
import styles from "./OwnerShell.module.css";

export interface OwnerShellProps {
  /** Development-only visual preview flag; never grants live API access. */
  previewMode?: boolean;
  /** Initials shown only when supplied from a verified session or dev preview fixture. */
  accountLabel?: string;
  children?: ReactNode;
}

const OWNER_DESKTOP_NAV = [
  { label: "Overview", to: "/owner", end: true },
  { label: "AI Search", to: "/search", end: false },
  { label: "My Reports", to: "/owner/reports", end: false },
  { label: "Claims", to: "/owner/claims", end: false },
] as const;

const OWNER_MOBILE_TABS = [
  { label: "Home", to: "/owner", icon: "inbox" as const, end: true },
  { label: "Search", to: "/search", icon: "search" as const, end: false },
  { label: "Reports", to: "/owner/reports", icon: "notes" as const, end: false },
  { label: "Account", to: "/account", icon: "shield-check" as const, end: false },
] as const;

export function OwnerShell({
  previewMode = false,
  accountLabel = "Account",
  children,
}: OwnerShellProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);

  return (
    <div className={styles.shell}>
      <a href="#owner-main" className="skip-link">
        Skip to workspace content
      </a>

      <header className={styles.header}>
        <div className={styles.headerInner}>
          <div className={styles.leftGroup}>
            <Link to={previewMode ? "/__dev/preview/owner" : "/owner"} className={styles.brandLink}>
              <BrandMark compact />
            </Link>

            <nav aria-label="Owner navigation" className={styles.desktopNav}>
              {OWNER_DESKTOP_NAV.map((item) =>
                previewMode ? (
                  <span
                    key={item.to}
                    aria-current={item.to === "/owner" ? "page" : undefined}
                    className={[
                      styles.navLink,
                      item.to === "/owner" ? styles.navLinkActive : "",
                    ]
                      .filter(Boolean)
                      .join(" ")}
                  >
                    {item.label}
                  </span>
                ) : (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) =>
                      [styles.navLink, isActive ? styles.navLinkActive : ""]
                        .filter(Boolean)
                        .join(" ")
                    }
                  >
                    {item.label}
                  </NavLink>
                ),
              )}
            </nav>
          </div>

          <div className={styles.rightGroup}>
            <div className={styles.desktopOnlyCta}>
              {previewMode && <StatusBadge label="Dev Shell Preview" tone="info" />}
              {previewMode ? (
                <span className={styles.ctaButtonLink}>Report lost item</span>
              ) : (
                <Link to="/owner/reports/new" className={styles.ctaButtonLink}>
                  Report lost item
                </Link>
              )}

              <Link
                to={previewMode ? "/__dev/preview/owner" : "/account"}
                className={styles.accountChip}
              >
                <span className={styles.avatarDot} aria-hidden="true">
                  {accountLabel.slice(0, 2).toUpperCase()}
                </span>
                <span>{accountLabel}</span>
              </Link>
            </div>

            <div className={styles.mobileMenuButton}>
              <IconButton
                ariaLabel="Open owner workspace menu"
                aria-expanded={drawerOpen}
                aria-controls="owner-secondary-drawer"
                icon={<Icon name="menu" size={20} />}
                onClick={() => setDrawerOpen(true)}
              />
            </div>
          </div>
        </div>
      </header>

      <main id="owner-main" className={styles.main} tabIndex={-1}>
        {children ?? <Outlet />}
      </main>

      <nav aria-label="Mobile owner navigation" className={styles.bottomNav}>
        {OWNER_MOBILE_TABS.map((tab) =>
          previewMode ? (
            <span
              key={tab.to}
              aria-current={tab.to === "/owner" ? "page" : undefined}
              className={[
                styles.bottomNavItem,
                tab.to === "/owner" ? styles.bottomNavItemActive : "",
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
        title="Owner Workspace Menu"
        description="Secondary recovery and claim destinations"
      >
        <nav
          id="owner-secondary-drawer"
          aria-label="Secondary owner navigation"
          className={styles.drawerNavList}
        >
          {!previewMode ? (
            <>
              <Link
                to="/owner/reports/new"
                className={styles.drawerNavLink}
                onClick={() => setDrawerOpen(false)}
              >
                <Icon name="plus" size={18} />
                <span>Report lost item</span>
              </Link>
              <Link
                to="/owner/claims"
                className={styles.drawerNavLink}
                onClick={() => setDrawerOpen(false)}
              >
                <Icon name="shield-check" size={18} />
                <span>Claims</span>
              </Link>
              <Link
                to="/owner/recovery"
                className={styles.drawerNavLink}
                onClick={() => setDrawerOpen(false)}
              >
                <Icon name="check-circle" size={18} />
                <span>Recovery history</span>
              </Link>
            </>
          ) : (
            <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              Preview navigation showcases secondary owner routes (Report lost item, Claims, Recovery history) without granting live API access.
            </p>
          )}
        </nav>
      </Drawer>
    </div>
  );
}
