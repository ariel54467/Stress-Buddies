"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";
import { errorText } from "@/components/ErrorNote";
import { Buddies, Wordmark } from "@/components/Buddies";
import { Button, Card, cx } from "@/components/ui";
import { ApiError, EXPIRED_KEY, api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { saveSession, useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Mode = "signup" | "login";

export default function WelcomePage() {
  const t = useT();
  const router = useRouter();
  const { session, ready } = useSession();
  const health = useApi("health", () => api.health());
  const [mode, setMode] = useState<Mode>("signup");
  const [form, setForm] = useState({ name: "", username: "", password: "", invite: "" });
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // "your session ended" (set by the API client on a 401); read like the session, so the server render and
  // the first browser render agree; cleared after the next sign-in
  const expired = useSyncExternalStore(
    () => () => {},
    () => {
      try {
        return sessionStorage.getItem(EXPIRED_KEY) === "1";
      } catch {
        return false;
      }
    },
    () => false,
  );

  useEffect(() => {
    if (ready && session) router.replace("/");
  }, [ready, session, router]);

  const needsInvite = health.data?.auth.invite_code ?? false;
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const out =
        mode === "signup"
          ? await api.signup({
              username: form.username.trim(),
              password: form.password,
              name: form.name.trim() || form.username.trim(),
              invite_code: form.invite.trim() || undefined,
            })
          : await api.login(form.username.trim(), form.password);
      try {
        sessionStorage.removeItem(EXPIRED_KEY);
      } catch {
        /* private mode */
      }
      saveSession({ userId: out.user_id, name: out.name, token: out.token });
      router.replace("/");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setError(t.errors.wrongLogin);
      else if (err instanceof ApiError && err.status === 403) setError(t.errors.inviteNeeded);
      else if (err instanceof ApiError && err.status === 422) setError(err.detail);
      else setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  const field =
    "w-full rounded-xl border border-line bg-page/70 px-3 py-2.5 text-base outline-none focus:border-brand focus:ring-3 focus:ring-brand/10";
  return (
    <main className="mx-auto grid min-h-dvh max-w-lg content-center items-center gap-6 px-5 py-7 lg:max-w-5xl lg:grid-cols-2 lg:gap-20 lg:px-8">
      <section>
        <Wordmark />
        <Buddies className="mx-auto my-3 w-48 lg:my-7 lg:w-88" />
        <h1 className="text-3xl font-extrabold tracking-tight lg:text-5xl lg:leading-[1.1]">{t.welcome.hi}</h1>
        <p className="mt-3 leading-relaxed text-ink-2 lg:text-lg">{t.welcome.lead}</p>
        <ul className="mt-6 hidden space-y-3 text-sm font-medium lg:block">
          {t.welcome.points.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      </section>
      <div>
        {expired && (
          <p role="status" className="mt-6 rounded-xl bg-warn/15 px-3 py-2 text-sm">
            {t.auth.expired}
          </p>
        )}
        <Card className="lg:rounded-3xl lg:p-7">
          <div className="mb-4 flex rounded-xl bg-muted p-1" role="tablist">
            {(["signup", "login"] as const).map((m) => (
              <button
                key={m}
                role="tab"
                aria-selected={mode === m}
                onClick={() => {
                  setMode(m);
                  setError("");
                }}
                className={cx(
                  "flex-1 rounded-lg py-1.5 text-sm font-semibold",
                  mode === m ? "bg-card text-ink shadow-sm" : "text-ink-2",
                )}
              >
                {m === "signup" ? t.auth.signup : t.auth.login}
              </button>
            ))}
          </div>
          <form onSubmit={submit} className="space-y-3">
            {mode === "signup" && (
              <label className="block text-sm font-medium">
                {t.welcome.nameLabel}
                <input
                  value={form.name}
                  onChange={set("name")}
                  placeholder={t.welcome.namePh}
                  autoComplete="nickname"
                  maxLength={40}
                  className={cx(field, "mt-1")}
                />
              </label>
            )}
            <label className="block text-sm font-medium">
              {t.auth.username}
              <input
                value={form.username}
                onChange={set("username")}
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                required
                minLength={3}
                maxLength={32}
                className={cx(field, "mt-1")}
              />
              {mode === "signup" && (
                <span className="mt-1 block text-xs font-normal text-ink-2">{t.auth.usernameHelp}</span>
              )}
            </label>
            <label className="block text-sm font-medium">
              {t.auth.password}
              <input
                type="password"
                value={form.password}
                onChange={set("password")}
                autoComplete={mode === "signup" ? "new-password" : "current-password"}
                required
                minLength={mode === "signup" ? 8 : 1}
                maxLength={128}
                className={cx(field, "mt-1")}
              />
              {mode === "signup" && (
                <span className="mt-1 block text-xs font-normal text-ink-2">{t.auth.passwordHelp}</span>
              )}
            </label>
            {mode === "signup" && needsInvite && (
              <label className="block text-sm font-medium">
                {t.auth.invite}
                <input
                  value={form.invite}
                  onChange={set("invite")}
                  required
                  autoComplete="off"
                  className={cx(field, "mt-1")}
                />
              </label>
            )}
            {mode === "signup" && (
              <label className="flex items-start gap-2 text-xs text-ink-2">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(e) => setConsent(e.target.checked)}
                  required
                  className="mt-0.5 h-4 w-4 shrink-0 accent-brand"
                />
                <span>{t.auth.consent}</span>
              </label>
            )}
            {error && (
              <p role="alert" className="text-sm text-bad-ink">
                {error}
              </p>
            )}
            <Button type="submit" size="lg" busy={busy}>
              {mode === "signup" ? t.auth.createAccount : t.auth.logIn}
            </Button>
          </form>
        </Card>
        <p className="mt-4 text-center text-xs text-ink-2">{t.welcome.privacy}</p>
      </div>
    </main>
  );
}
