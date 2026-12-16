"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ComponentType, type ReactNode } from "react";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Wordmark } from "./Buddies";
import { cx, Skeleton } from "./ui";

const ICONS: Record<string, ReactNode> = {
  today: <path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z" />,
  chat: <path d="M4 5h16v11H8l-4 4zM8 9h8M8 12h5" />,
  quiz: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="4.5" />
      <circle cx="12" cy="12" r="0.8" />
    </>
  ),
  progress: <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />,
};

const TABS = [
  { href: "/", key: "today" },
  { href: "/chat", key: "chat" },
  { href: "/quiz", key: "quiz" },
  { href: "/progress", key: "progress" },
] as const;

export function AppShell({ children }: { children: ReactNode }) {
  const { session, ready } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const t = useT();
  const uid = session?.userId;
  // the study streak, refreshed on every screen change (a quiz on one tab can start it)
  const progress = useApi(uid ? `streak:${uid}:${pathname}` : null, () => api.progress(uid!));
  const streak = progress.data?.progress.streak_days ?? 0;

  useEffect(() => {
    if (ready && !session) router.replace("/welcome");
  }, [ready, session, router]);

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-20 border-b border-line/80 bg-card">
        <div className="mx-auto flex h-15 max-w-6xl items-center justify-between px-4 md:h-18 md:px-8">
          <Link href="/" className="flex items-center">
            <Wordmark />
          </Link>
          <nav className="pb-safe fixed inset-x-0 bottom-0 z-20 border-t border-line bg-card/95 backdrop-blur md:static md:border-none md:bg-transparent">
            <ul className="mx-auto grid max-w-xl grid-cols-4 md:flex md:gap-1">
              {TABS.map((tab) => {
                const active = tab.href === "/" ? pathname === "/" : pathname.startsWith(tab.href);
                return (
                  <li key={tab.key}>
                    <Link
                      href={tab.href}
                      aria-current={active ? "page" : undefined}
                      className={cx(
                        "flex flex-col items-center gap-0.5 pt-2 text-[11px] font-semibold md:flex-row md:gap-2 md:rounded-xl md:px-3 md:py-2 md:text-sm",
                        active ? "text-brand md:bg-brand-soft" : "text-ink-2 hover:text-brand",
                      )}
                    >
                      <svg
                        viewBox="0 0 24 24"
                        className="h-6 w-6 md:size-5"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth={active ? 2.2 : 1.8}
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        aria-hidden
                      >
                        {ICONS[tab.key]}
                      </svg>
                      {t.nav[tab.key]}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>
          {session && (
            <div className="flex items-center gap-2">
              {streak > 0 && (
                <Link
                  href="/progress"
                  aria-label={t.me.streak(streak)}
                  title={t.me.streak(streak)}
                  className="flex items-center gap-1 rounded-full bg-flame/10 px-2.5 py-1 text-sm font-semibold text-flame"
                >
                  <span aria-hidden>🔥</span>
                  {streak}
                </Link>
              )}
              <Link
                href="/me"
                aria-label={t.nav.me}
                className={cx(
                  "flex h-9 w-9 items-center justify-center rounded-full bg-brand-soft font-semibold text-brand",
                  pathname === "/me" && "ring-2 ring-brand",
                )}
              >
                {(session.name || session.userId).slice(0, 1).toUpperCase()}
              </Link>
            </div>
          )}
        </div>
      </header>

      <main
        className={cx(
          "mx-auto w-full flex-1 px-4 pb-28 pt-5 md:pt-9",
          pathname === "/quiz" ? "max-w-5xl" : "max-w-2xl",
        )}
      >
        {children}
      </main>
    </div>
  );
}

// Keep the page segment in the layout while the browser restores its session.
// Mount user-specific state only after sign-in, and reset it if another tab changes accounts.
export function withSession(Page: ComponentType) {
  return function SignedInPage() {
    const { session, ready } = useSession();
    if (ready && session) return <Page key={session.userId} />;
    return (
      <div className="space-y-3" aria-busy>
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  };
}
