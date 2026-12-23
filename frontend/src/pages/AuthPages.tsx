import { useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../auth/authApi";
import { safeReturnPath } from "../auth/safeRedirect";
import { Alert, BrandMark, Button, Input, LanguageSwitcher, StatusBadge } from "../components";
import { ArchiveStillLifeFigure } from "../components/brand/ArchiveStillLifeFigure";
import { useI18n } from "../i18n";
import styles from "./AuthPages.module.css";

function AuthFrame({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <div className={styles.frame}>
      <section className={styles.editorial} aria-label={t("auth.aboutAria")}>
        <div className={styles.figure}><ArchiveStillLifeFigure /></div>
        <div className={styles.editorialCopy}>
          <BrandMark compact />
          <p className="type-title-lg">{t("brand.tagline")}</p>
          <p className={["type-body-sm", styles.muted].join(" ")}>{t("auth.securityBlurb")}</p>
        </div>
      </section>
      <section className={styles.panel} aria-labelledby="auth-heading">
        <div className={styles.heading}>
          <h1 id="auth-heading" className="type-headline-md">{title}</h1>
          <p className={styles.muted}>{description}</p>
        </div>
        {children}
      </section>
    </div>
  );
}

function useAction() {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const working = useRef(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [message, setMessage] = useState("");
  async function run(action: () => Promise<void>) {
    if (working.current) return;
    working.current = true;
    setBusy(true); setError(null); setMessage("");
    try { await action(); }
    catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "error", t("auth.genericRequestError")));
    } finally { working.current = false; setBusy(false); }
  }
  return { busy, error, message, setMessage, run };
}

function Feedback({ action }: { action: ReturnType<typeof useAction> }) {
  return <>
    {action.error && <Alert tone="error">{action.error.message}</Alert>}
    {action.message && <Alert tone="success">{action.message}</Alert>}
  </>;
}

function PasswordField({ name, label, autoComplete, error, hint }: {
  name: string; label: string; autoComplete: "current-password" | "new-password"; error?: string; hint?: string;
}) {
  const { t } = useI18n();
  const [visible, setVisible] = useState(false);
  const normalizedLabel = label.toLowerCase();
  return <Input name={name} label={label} type={visible ? "text" : "password"} required
    autoComplete={autoComplete} error={error} hint={hint}
    rightAction={<button type="button" className={styles.visibility}
      aria-label={visible ? t("auth.hideFieldAria", { label: normalizedLabel }) : t("auth.showFieldAria", { label: normalizedLabel })}
      onClick={() => setVisible(value => !value)}>{visible ? t("auth.hidePassword") : t("auth.showPassword")}</button>} />;
}

function values(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  return { form, get: (name: string) => String(data.get(name) ?? "") };
}

export function SignInPage() {
  const { t } = useI18n();
  const auth = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const action = useAction();
  const next = safeReturnPath(params.get("next"));
  const submit = (event: FormEvent<HTMLFormElement>) => {
    const { get } = values(event);
    const identifier = get("identifier"), password = get("password");
    void action.run(async () => {
      const identity = await auth.login(identifier, password);
      navigate(safeReturnPath(next, identity) ?? "/owner", { replace: true });
    });
  };
  return <AuthFrame title={t("auth.signInTitle")} description={t("auth.signInDesc")}>
    {next && <p className="type-label-lg">{t("auth.signInWorkspaceNotice")}</p>}
    {params.get("expired") === "1" && <Alert tone="info">{t("auth.sessionExpiredNotice")}</Alert>}
    {auth.session.status === "unavailable" && <Alert tone="warning">{t("auth.serviceUnavailableNotice")}</Alert>}
    <Feedback action={action} />
    <form className={styles.form} onSubmit={submit}>
      <Input name="identifier" label={t("auth.identifierLabel")} autoComplete="username" required error={action.error?.fields.identifier} />
      <PasswordField name="password" label={t("auth.passwordLabel")} autoComplete="current-password" error={action.error?.fields.password} />
      <div className={styles.linkRow}><Link to="/forgot-password">{t("auth.forgotPasswordLink")}</Link></div>
      <Button type="submit" fullWidth size="lg" busy={action.busy} loadingText={t("auth.signInBusy")}>{t("auth.signInCta")}</Button>
    </form>
    <p className="type-body-sm">{t("auth.newUserPrompt")} <Link to="/register" className={styles.footerLink}>{t("auth.createAccountLink")}</Link></p>
  </AuthFrame>;
}

export function RegistrationPage() {
  const { t } = useI18n();
  const auth = useAuth();
  const action = useAction();
  const [created, setCreated] = useState(false);
  const confirmPasswords = (password: string, confirm: string) => {
    if (password !== confirm) {
      throw new ApiError(400, "password_mismatch", t("auth.checkConfirm"), {
        confirm_password: t("auth.passwordsDoNotMatch"),
      });
    }
    if (password.length > 1024) {
      throw new ApiError(400, "password_length", t("auth.passwordTooLong"), {
        password: t("auth.passwordMaxChars"),
      });
    }
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    const { get, form } = values(event);
    const data = { username: get("username"), email: get("email"), first_name: get("first_name"), last_name: get("last_name"),
      password: get("password"), confirm_password: get("confirm_password") };
    void action.run(async () => {
      confirmPasswords(data.password, data.confirm_password);
      await auth.register(data);
      form.reset();
      setCreated(true);
    });
  };
  return <AuthFrame title={t("auth.registerTitle")} description={t("auth.registerDesc")}>
    {created ? <>
      <Alert tone="success" title={t("auth.accountCreatedTitle")}>{t("auth.accountCreatedBody")}</Alert>
      <Link to="/sign-in" className={styles.footerLink}>{t("auth.continueToSignIn")}</Link>
    </> : <>
      <Feedback action={action} />
      <form className={styles.form} onSubmit={submit}>
        <Input name="username" label={t("auth.usernameLabel")} autoComplete="username" required error={action.error?.fields.username} hint={t("auth.usernameHint")} />
        <Input name="email" label={t("auth.emailLabel")} type="email" autoComplete="email" required error={action.error?.fields.email} />
        <Input name="first_name" label={t("auth.firstNameLabel")} autoComplete="given-name" optionalText={t("auth.optionalText")} error={action.error?.fields.first_name} />
        <Input name="last_name" label={t("auth.lastNameLabel")} autoComplete="family-name" optionalText={t("auth.optionalText")} error={action.error?.fields.last_name} />
        <PasswordField name="password" label={t("auth.passwordLabel")} autoComplete="new-password" hint={t("auth.passwordHint")} error={action.error?.fields.password} />
        <PasswordField name="confirm_password" label={t("auth.confirmPasswordLabel")} autoComplete="new-password" error={action.error?.fields.confirm_password} />
        <Button type="submit" fullWidth busy={action.busy} loadingText={t("auth.createAccountBusy")}>{t("auth.createAccountCta")}</Button>
      </form>
      <Link to="/sign-in" className={styles.footerLink}>{t("auth.backToSignIn")}</Link>
    </>}
  </AuthFrame>;
}

export function ForgotPasswordPage() {
  const { t } = useI18n();
  const auth = useAuth();
  const action = useAction();
  const submit = (event: FormEvent<HTMLFormElement>) => {
    const { get, form } = values(event);
    const email = get("email");
    void action.run(async () => {
      await auth.requestReset(email);
      form.reset();
      action.setMessage(t("auth.forgotSuccess"));
    });
  };
  return <AuthFrame title={t("auth.forgotTitle")} description={t("auth.forgotDesc")}>
    <Feedback action={action} />
    <form className={styles.form} onSubmit={submit}>
      <Input name="email" label={t("auth.emailLabel")} type="email" autoComplete="email" required error={action.error?.fields.email} />
      <Button type="submit" fullWidth busy={action.busy} loadingText={t("auth.requestRecoveryBusy")}>{t("auth.requestRecoveryCta")}</Button>
    </form>
    <Link to="/sign-in" className={styles.footerLink}>{t("auth.backToSignIn")}</Link>
  </AuthFrame>;
}

export function PasswordResetPage() {
  const { t } = useI18n();
  const auth = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  // Recovery secrets exist only in the fragment, then in this component's memory.
  const [credentials, setCredentials] = useState(() => {
    const params = new URLSearchParams(location.hash.slice(1));
    const uid = params.get("uid"), token = params.get("token");
    return uid && token && /^[A-Za-z0-9_-]{1,128}$/.test(uid) && /^[A-Za-z0-9_-]{1,128}$/.test(token) ? { uid, token } : null;
  });
  useLayoutEffect(() => {
    if (location.hash || location.search) navigate("/password-reset", { replace: true });
  }, [location.hash, location.search, navigate]);
  const action = useAction();
  const [done, setDone] = useState(false);
  const confirmPasswords = (password: string, confirm: string) => {
    if (password !== confirm) {
      throw new ApiError(400, "password_mismatch", t("auth.checkConfirm"), {
        confirm_password: t("auth.passwordsDoNotMatch"),
      });
    }
    if (password.length > 1024) {
      throw new ApiError(400, "password_length", t("auth.passwordTooLong"), {
        password: t("auth.passwordMaxChars"),
      });
    }
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    const { get, form } = values(event);
    const password = get("password"), confirm = get("confirm_password");
    if (!credentials) return;
    void action.run(async () => {
      confirmPasswords(password, confirm);
      await auth.confirmReset(credentials.uid, credentials.token, password, confirm);
      form.reset();
      setCredentials(null); setDone(true);
    });
  };
  return <AuthFrame title={t("auth.resetTitle")} description={t("auth.resetDesc")}>
    {done ? <><Alert tone="success">{t("auth.resetSuccess")}</Alert><Link to="/sign-in">{t("auth.continueToSignIn")}</Link></> :
      !credentials ? <><Alert tone="error">{t("auth.resetInvalid")}</Alert><Link to="/forgot-password">{t("auth.requestNewLink")}</Link></> :
      <>
        <Feedback action={action} />
        <form className={styles.form} onSubmit={submit}>
          <PasswordField name="password" label={t("auth.newPasswordLabel")} autoComplete="new-password" hint={t("auth.passwordHint")} error={action.error?.fields.password} />
          <PasswordField name="confirm_password" label={t("auth.confirmPasswordLabel")} autoComplete="new-password" error={action.error?.fields.confirm_password} />
          <Button type="submit" fullWidth busy={action.busy} loadingText={t("auth.setPasswordBusy")}>{t("auth.setPasswordCta")}</Button>
        </form>
        <Link to="/forgot-password" className={styles.footerLink}>{t("auth.requestNewLink")}</Link>
      </>}
  </AuthFrame>;
}

export function OrganizationChoices() {
  const { t } = useI18n();
  const { session } = useAuth();
  if (session.status !== "authenticated") return null;
  const organizations = session.capabilities.organizations;
  return <>
    {organizations.length === 0 ? <p className={styles.muted}>{t("auth.noMemberships")}</p> :
      <ul className={styles.memberships}>
        {organizations.map(org => <li key={org.publicId} className={styles.membership}>
          <strong className="type-title-md">{org.name}</strong>
          <div><StatusBadge tone="neutral" label={org.role === "org_admin" ? t("role.org_admin") : t("role.staff")} /></div>
          {org.canUseStaffWorkspace ? (
            <>
              <Link className={styles.footerLink} to={`/staff/${org.publicId}`}>{t("auth.openArchiveDesk")}</Link>
              {org.canManageOrganization && (
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  {t("auth.adminIncludedNote")}
                </p>
              )}
            </>
          ) : (
            <>
              <p className={styles.muted}>{t("auth.noAssignment")}</p>
              {org.canManageOrganization && (
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  {t("auth.adminUnassignedNote")}
                </p>
              )}
            </>
          )}
        </li>)}
      </ul>}
  </>;
}

export function StaffSelectionPage() {
  const { t } = useI18n();
  return <section className={styles.account}>
    <div className={styles.heading}><h1 className="type-headline-lg">{t("auth.staffChooserTitle")}</h1>
      <p className={styles.muted}>{t("auth.staffChooserDesc")}</p></div>
    <div className={styles.accountCard}><OrganizationChoices /><Link to="/account">{t("auth.accountSettingsLink")}</Link></div>
  </section>;
}

export function AccountPage() {
  const { t } = useI18n();
  const auth = useAuth();
  const profileAction = useAction();
  const passwordAction = useAction();
  const logoutAction = useAction();
  if (auth.session.status !== "authenticated") return null;
  const { user } = auth.session;
  const confirmPasswords = (password: string, confirm: string) => {
    if (password !== confirm) {
      throw new ApiError(400, "password_mismatch", t("auth.checkConfirm"), {
        confirm_password: t("auth.passwordsDoNotMatch"),
      });
    }
    if (password.length > 1024) {
      throw new ApiError(400, "password_length", t("auth.passwordTooLong"), {
        password: t("auth.passwordMaxChars"),
      });
    }
  };
  const profileSubmit = (event: FormEvent<HTMLFormElement>) => {
    const { get } = values(event);
    const first = get("first_name"), last = get("last_name");
    void profileAction.run(async () => {
      await auth.updateProfile(first, last);
      profileAction.setMessage(t("auth.profileSaved"));
    });
  };
  const passwordSubmit = (event: FormEvent<HTMLFormElement>) => {
    const { form, get } = values(event);
    const current = get("current_password"), password = get("password"), confirm = get("confirm_password");
    void passwordAction.run(async () => {
      confirmPasswords(password, confirm);
      await auth.changePassword(current, password, confirm);
      form.reset();
      passwordAction.setMessage(t("auth.passwordChangedMsg"));
    });
  };
  return <section className={styles.account}>
    <header className={styles.heading}>
      <h1 className="type-headline-lg">{t("auth.accountTitle")}</h1>
      <p className={styles.muted}>{t("auth.accountDesc")}</p>
    </header>
    <div className={styles.accountGrid}>
      <div className={styles.accountCard}>
        <h2 className="type-title-lg">{user.displayName}</h2>
        <p className="type-mono-sm">{user.username}</p>
        <Feedback action={profileAction} />
        <form className={styles.form} onSubmit={profileSubmit}>
          <Input name="first_name" label={t("auth.firstNameLabel")} autoComplete="given-name" defaultValue={user.firstName} error={profileAction.error?.fields.first_name} />
          <Input name="last_name" label={t("auth.lastNameLabel")} autoComplete="family-name" defaultValue={user.lastName} error={profileAction.error?.fields.last_name} />
          <Input name="email" label={t("auth.emailLabel")} type="email" value={user.email} readOnly autoComplete="email" hint={t("auth.emailReadOnlyHint")} />
          <Button type="submit" busy={profileAction.busy} loadingText={t("auth.saveProfileBusy")}>{t("auth.saveProfileCta")}</Button>
        </form>
        <h2 className="type-title-md">{t("auth.changePasswordHeading")}</h2>
        <Feedback action={passwordAction} />
        <form className={styles.form} onSubmit={passwordSubmit}>
          <PasswordField name="current_password" label={t("auth.currentPasswordLabel")} autoComplete="current-password" error={passwordAction.error?.fields.current_password} />
          <PasswordField name="password" label={t("auth.newPasswordLabel")} autoComplete="new-password" hint={t("auth.passwordHint")} error={passwordAction.error?.fields.password} />
          <PasswordField name="confirm_password" label={t("auth.confirmNewPasswordLabel")} autoComplete="new-password" error={passwordAction.error?.fields.confirm_password} />
          <Button type="submit" busy={passwordAction.busy} loadingText={t("auth.changePasswordBusy")}>{t("auth.changePasswordCta")}</Button>
        </form>
      </div>
      <div className={styles.accountCard}>
        <h2 className="type-title-md">{t("auth.membershipsHeading")}</h2>
        <OrganizationChoices />
        <h2 className="type-title-md">{t("lang.switcherLabel")}</h2>
        <LanguageSwitcher />
        <h2 className="type-title-md">{t("auth.privacyHeading")}</h2>
        <p className={styles.muted}>{t("auth.privacySummary")}</p>
        <h2 className="type-title-md">{t("auth.sessionHeading")}</h2>
        <Feedback action={logoutAction} />
        <Button variant="secondary" busy={logoutAction.busy} loadingText={t("auth.signOutBusy")} onClick={() => void logoutAction.run(async () => {
          await auth.logout();
        })}>{t("auth.signOutCta")}</Button>
      </div>
    </div>
  </section>;
}
