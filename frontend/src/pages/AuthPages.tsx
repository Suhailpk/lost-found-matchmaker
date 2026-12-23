import { useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../auth/authApi";
import { safeReturnPath } from "../auth/safeRedirect";
import { Alert, BrandMark, Button, Input, StatusBadge } from "../components";
import { ArchiveStillLifeFigure } from "../components/brand/ArchiveStillLifeFigure";
import styles from "./AuthPages.module.css";

function AuthFrame({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <div className={styles.frame}>
      <section className={styles.editorial} aria-label="About matchmaker">
        <div className={styles.figure}><ArchiveStillLifeFigure /></div>
        <div className={styles.editorialCopy}>
          <BrandMark compact />
          <p className="type-title-lg">Every lost thing deserves a way home.</p>
          <p className={["type-body-sm", styles.muted].join(" ")}>Your session protects your private reports and ownership evidence. Authorized staff verify ownership before releasing any belonging.</p>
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
      setError(e instanceof ApiError ? e : new ApiError(0, "error", "The account request could not be completed."));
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
  const [visible, setVisible] = useState(false);
  return <Input name={name} label={label} type={visible ? "text" : "password"} required
    autoComplete={autoComplete} error={error} hint={hint}
    rightAction={<button type="button" className={styles.visibility}
      aria-label={`${visible ? "Hide" : "Show"} ${label.toLowerCase()}`}
      onClick={() => setVisible(value => !value)}>{visible ? "Hide" : "Show"}</button>} />;

}

const PASSWORD_HINT = "At least 8 characters. Avoid common passwords, all-numeric passwords and personal details.";
function values(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  return { form, get: (name: string) => String(data.get(name) ?? "") };
}
function confirmPasswords(password: string, confirm: string) {
  if (password !== confirm) throw new ApiError(400, "password_mismatch", "Check the password confirmation.", { confirm_password: "Passwords do not match." });
  if (password.length > 1024) throw new ApiError(400, "password_length", "Password is too long.", { password: "Use at most 1024 characters." });
}

export function SignInPage() {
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
  return <AuthFrame title="Sign in to matchmaker." description="Access your lost-item reports, search the archive and follow your claims.">
    {next && <p className="type-label-lg">Sign in to open this workspace.</p>}
    {params.get("expired") === "1" && <Alert tone="info">Your session expired. Sign in again to continue.</Alert>}
    {auth.session.status === "unavailable" && <Alert tone="warning">The account service is unreachable. You can retry when the backend is available.</Alert>}
    <Feedback action={action} />
    <form className={styles.form} onSubmit={submit}>
      <Input name="identifier" label="Email or username" autoComplete="username" required error={action.error?.fields.identifier} />
      <PasswordField name="password" label="Password" autoComplete="current-password" error={action.error?.fields.password} />
      <div className={styles.linkRow}><Link to="/forgot-password">Forgot password?</Link></div>
      <Button type="submit" fullWidth size="lg" busy={action.busy} loadingText="Signing in…">Sign in to matchmaker.</Button>
    </form>
    <p className="type-body-sm">New to matchmaker? <Link to="/register" className={styles.footerLink}>Create an account</Link></p>
  </AuthFrame>;
}

export function RegistrationPage() {
  const auth = useAuth();
  const action = useAction();
  const [created, setCreated] = useState(false);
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
  return <AuthFrame title="Create your account" description="Register to report lost belongings, search the archive and submit ownership claims.">
    {created ? <>
      <Alert tone="success" title="Account created">Sign in with your new account. Your email has not been verified.</Alert>
      <Link to="/sign-in" className={styles.footerLink}>Continue to sign in</Link>
    </> : <>
      <Feedback action={action} />
      <form className={styles.form} onSubmit={submit}>
        <Input name="username" label="Username" autoComplete="username" required error={action.error?.fields.username} hint="Letters, numbers and @ . + - _ are accepted." />
        <Input name="email" label="Email address" type="email" autoComplete="email" required error={action.error?.fields.email} />
        <Input name="first_name" label="First name" autoComplete="given-name" optionalText="Optional" error={action.error?.fields.first_name} />
        <Input name="last_name" label="Last name" autoComplete="family-name" optionalText="Optional" error={action.error?.fields.last_name} />
        <PasswordField name="password" label="Password" autoComplete="new-password" hint={PASSWORD_HINT} error={action.error?.fields.password} />
        <PasswordField name="confirm_password" label="Confirm password" autoComplete="new-password" error={action.error?.fields.confirm_password} />
        <Button type="submit" fullWidth busy={action.busy} loadingText="Creating account…">Create account</Button>
      </form>
      <Link to="/sign-in" className={styles.footerLink}>Back to sign in</Link>
    </>}
  </AuthFrame>;
}

export function ForgotPasswordPage() {
  const auth = useAuth();
  const action = useAction();
  const submit = (event: FormEvent<HTMLFormElement>) => {
    const { get, form } = values(event);
    const email = get("email");
    void action.run(async () => {
      await auth.requestReset(email);
      form.reset();
      action.setMessage("If an eligible account exists, recovery instructions will be sent. Actual email delivery is local-only in this prototype.");
    });
  };
  return <AuthFrame title="Recover your account" description="Enter the email associated with your account. A recovery link is valid for one hour.">
    <Feedback action={action} />
    <form className={styles.form} onSubmit={submit}>
      <Input name="email" label="Email address" type="email" autoComplete="email" required error={action.error?.fields.email} />
      <Button type="submit" fullWidth busy={action.busy} loadingText="Requesting recovery…">Request recovery link</Button>
    </form>
    <Link to="/sign-in" className={styles.footerLink}>Back to sign in</Link>
  </AuthFrame>;
}

export function PasswordResetPage() {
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
  return <AuthFrame title="Set a new password" description="Choose a new password to secure your account.">
    {done ? <><Alert tone="success">Password reset. Sign in with your new password.</Alert><Link to="/sign-in">Continue to sign in</Link></> :
      !credentials ? <><Alert tone="error">This recovery link is invalid or expired.</Alert><Link to="/forgot-password">Request a new recovery link</Link></> :
      <>
        <Feedback action={action} />
        <form className={styles.form} onSubmit={submit}>
          <PasswordField name="password" label="New password" autoComplete="new-password" hint={PASSWORD_HINT} error={action.error?.fields.password} />
          <PasswordField name="confirm_password" label="Confirm password" autoComplete="new-password" error={action.error?.fields.confirm_password} />
          <Button type="submit" fullWidth busy={action.busy} loadingText="Resetting password…">Set new password</Button>
        </form>
        <Link to="/forgot-password" className={styles.footerLink}>Request a new recovery link</Link>
      </>}
  </AuthFrame>;
}

export function OrganizationChoices() {
  const { session } = useAuth();
  if (session.status !== "authenticated") return null;
  const organizations = session.capabilities.organizations;
  return <>
    {organizations.length === 0 ? <p className={styles.muted}>You have no active organization memberships.</p> :
      <ul className={styles.memberships}>
        {organizations.map(org => <li key={org.publicId} className={styles.membership}>
          <strong className="type-title-md">{org.name}</strong>
          <div><StatusBadge tone="neutral" label={org.role === "org_admin" ? "Organization administrator" : "Staff"} /></div>
          {org.canUseStaffWorkspace ? (
            <>
              <Link className={styles.footerLink} to={`/staff/${org.publicId}`}>Open archive desk</Link>
              {org.canManageOrganization && (
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  Includes organization administrator publication review authority. Privileged tenant administration (locations, memberships, retention, dispute holds, and exports) remains in Django Admin until a dedicated interface is approved.
                </p>
              )}
            </>
          ) : (
            <>
              <p className={styles.muted}>No active operational location assignment.</p>
              {org.canManageOrganization && (
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  Staff archive entry requires an active operational location assignment. Privileged organization administration remains in Django Admin until an admin workspace is approved.
                </p>
              )}
            </>
          )}
        </li>)}
      </ul>}
  </>;
}

export function StaffSelectionPage() {
  return <section className={styles.account}>
    <div className={styles.heading}><h1 className="type-headline-lg">Choose an archive desk</h1>
      <p className={styles.muted}>Select an organization where you have a current location assignment.</p></div>
    <div className={styles.accountCard}><OrganizationChoices /><Link to="/account">Account settings</Link></div>
  </section>;
}

export function AccountPage() {
  const auth = useAuth();
  const profileAction = useAction();
  const passwordAction = useAction();
  const logoutAction = useAction();
  if (auth.session.status !== "authenticated") return null;
  const { user } = auth.session;
  const profileSubmit = (event: FormEvent<HTMLFormElement>) => {
    const { get } = values(event);
    const first = get("first_name"), last = get("last_name");
    void profileAction.run(async () => {
      await auth.updateProfile(first, last);
      profileAction.setMessage("Profile saved.");
    });
  };
  const passwordSubmit = (event: FormEvent<HTMLFormElement>) => {
    const { form, get } = values(event);
    const current = get("current_password"), password = get("password"), confirm = get("confirm_password");
    void passwordAction.run(async () => {
      confirmPasswords(password, confirm);
      await auth.changePassword(current, password, confirm);
      form.reset();
      passwordAction.setMessage("Password changed. Other sessions are invalidated.");
    });
  };
  return <section className={styles.account}>
    <header className={styles.heading}>
      <h1 className="type-headline-lg">Account &amp; profile</h1>
      <p className={styles.muted}>Manage your identity, password and active session.</p>
    </header>
    <div className={styles.accountGrid}>
      <div className={styles.accountCard}>
        <h2 className="type-title-lg">{user.displayName}</h2>
        <p className="type-mono-sm">{user.username}</p>
        <Feedback action={profileAction} />
        <form className={styles.form} onSubmit={profileSubmit}>
          <Input name="first_name" label="First name" autoComplete="given-name" defaultValue={user.firstName} error={profileAction.error?.fields.first_name} />
          <Input name="last_name" label="Last name" autoComplete="family-name" defaultValue={user.lastName} error={profileAction.error?.fields.last_name} />
          <Input name="email" label="Email address" type="email" value={user.email} readOnly autoComplete="email" hint="Email is read-only until verified email-change support is available." />
          <Button type="submit" busy={profileAction.busy} loadingText="Saving profile…">Save profile</Button>
        </form>
        <h2 className="type-title-md">Change password</h2>
        <Feedback action={passwordAction} />
        <form className={styles.form} onSubmit={passwordSubmit}>
          <PasswordField name="current_password" label="Current password" autoComplete="current-password" error={passwordAction.error?.fields.current_password} />
          <PasswordField name="password" label="New password" autoComplete="new-password" hint={PASSWORD_HINT} error={passwordAction.error?.fields.password} />
          <PasswordField name="confirm_password" label="Confirm new password" autoComplete="new-password" error={passwordAction.error?.fields.confirm_password} />
          <Button type="submit" busy={passwordAction.busy} loadingText="Changing password…">Change password</Button>
        </form>
      </div>
      <div className={styles.accountCard}>
        <h2 className="type-title-md">Organization memberships</h2>
        <OrganizationChoices />
        <h2 className="type-title-md">Privacy &amp; data handling</h2>
        <p className={styles.muted}>Search images are temporary. Authorized staff review the evidence that you submit for a claim.</p>
        <h2 className="type-title-md">Session</h2>
        <Feedback action={logoutAction} />
        <Button variant="secondary" busy={logoutAction.busy} loadingText="Signing out…" onClick={() => void logoutAction.run(async () => {
          await auth.logout();
        })}>Sign out</Button>
      </div>
    </div>
  </section>;
}
