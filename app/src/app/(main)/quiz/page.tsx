"use client";

import { withSession } from "@/components/AppShell";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { Buddies } from "@/components/Buddies";
import { UploadCard } from "@/components/UploadCard";
import { ErrorNote } from "@/components/ErrorNote";
import { Button, ButtonLink, Card, CardSkeleton, Chip, EmptyState, PageTitle, cx } from "@/components/ui";
import { api } from "@/lib/api";
import { dayLabel, pct } from "@/lib/format";
import { useBuddyLang, useLang, useT, type Dict } from "@/lib/i18n";
import { useUser } from "@/lib/session";
import type { QuizAnswerOut, QuizItem } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export default withSession(QuizPage);

function QuizPage() {
  return (
    <Suspense fallback={<CardSkeleton lines={4} />}>
      <Quiz />
    </Suspense>
  );
}

function Quiz() {
  const params = useSearchParams();
  const concept = params.get("concept") || undefined;
  const n = Math.max(1, Math.min(20, Math.floor(Number(params.get("n")) || 5)));
  return <QuizWorkspace key={`${concept}:${n}`} concept={concept} initialLength={n} />;
}

function QuizWorkspace({ concept, initialLength }: { concept?: string; initialLength: number }) {
  const t = useT();
  const { userId: uid } = useUser();
  const docs = useApi(`docs:${uid}`, () => api.documents(uid));
  const [round, setRound] = useState(0);
  const [docId, setDocId] = useState<number>();
  const [n, setLength] = useState(initialLength);
  const [kind, setKind] = useState<QuizItem["kind"]>();
  const [perPage, setPerPage] = useState(2);
  const [submitting, setSubmitting] = useState(false);
  const [editing, setEditing] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [reading, setReading] = useState(false);
  const [making, setMaking] = useState(false);
  const [makeError, setMakeError] = useState<unknown>(null);
  const [notice, setNotice] = useState("");
  const [retry, setRetry] = useState<QuizItem[]>();
  const [locked, setLocked] = useState(false);

  const available = docs.data?.items ?? [];
  const selected = available.filter((d) => !docId || d.id === docId);
  const without = selected.filter((d) => d.n_questions === 0);
  const total = selected.reduce((sum, d) => sum + d.n_questions, 0);
  const quizKey = `quiz:${uid}:${concept ?? ""}:${docId ?? ""}:${kind ?? ""}:${n}:${round}`;
  const quiz = useApi(total && !retry ? quizKey : null, () => api.nextQuiz(uid, n, concept, docId, kind));

  function reset() {
    setLocked(false);
    setNotice("");
    setMakeError(null);
    setRetry(undefined);
    setRound((r) => r + 1);
  }

  async function makeQuestions(rebuild = false) {
    setMaking(true);
    setMakeError(null);
    setNotice("");
    try {
      for (const d of rebuild ? selected : without) {
        const result = await api.makeQuiz(uid, d.id, rebuild, perPage);
        if (rebuild) setNotice(result.mode === "existing" ? t.quiz.kept : t.quiz.rebuilt(result.n_questions));
        else if (!result.n_questions) setNotice(t.quiz.madeNone);
      }
      setEditing(false);
    } catch (err) {
      setMakeError(err);
    } finally {
      docs.reload();
      setRound((r) => r + 1);
      setMaking(false);
    }
  }

  if (docs.error) return <ErrorNote error={docs.error} onRetry={docs.reload} />;
  if (!docs.data) return <CardSkeleton lines={4} />;

  const selectClass =
    "mt-1.5 w-full min-w-0 truncate rounded-xl border border-line bg-page px-3 py-2.5 text-sm font-medium";
  const density = (
    <label className="block text-sm font-semibold">
      {t.quiz.perPage}
      <select
        className={selectClass}
        value={perPage}
        disabled={reading}
        onChange={(e) => setPerPage(Number(e.target.value))}
      >
        {[1, 2, 3, 4].map((count) => (
          <option key={count}>{count}</option>
        ))}
      </select>
    </label>
  );
  const upload = (
    <div className="space-y-3">
      {density}
      <UploadCard
        userId={uid}
        perPage={perPage}
        onBusy={setReading}
        courses={Array.from(new Set(available.map((d) => d.course)))}
        onDone={(doc) => {
          reset();
          setDocId(doc.id);
          setKind(undefined);
          setEditing(false);
          setUploading(false);
          if (!doc.n_questions) setNotice(t.quiz.madeNone);
          docs.reload();
        }}
      />
    </div>
  );
  if (!available.length)
    return (
      <Card className="mx-auto mt-4 grid max-w-3xl items-center gap-5 sm:grid-cols-[2fr_3fr] sm:gap-8 sm:p-8">
        <Buddies className="mx-auto w-52 sm:w-full" />
        <div>
          <PageTitle>{t.quiz.create}</PageTitle>
          <p className="mb-5 text-sm leading-relaxed text-ink-2">{t.quiz.intro}</p>
          {upload}
        </div>
      </Card>
    );

  const items = retry ?? (total ? quiz.data?.items : []);
  const title = concept && items?.length ? t.quiz.single(items[0].concept_name) : t.quiz.title;
  const settings = (
    <aside className="min-w-0">
      <Card className="py-3">
        <button
          className="flex w-full items-center justify-between gap-2 text-left md:hidden"
          aria-expanded={editing}
          disabled={reading || uploading}
          onClick={() => setEditing(!editing)}
        >
          <span className="min-w-0 truncate text-sm font-semibold">
            {selected.length === 1 ? selected[0].title : t.quiz.allDocs} · {t.quiz[kind ?? "mixed"]}
          </span>
          <span className="shrink-0 text-sm font-semibold text-brand">
            {t.quiz.setup} {editing ? "−" : "+"}
          </span>
        </button>
        <div className={cx("mt-4 space-y-4 md:mt-0 md:block", !editing && "hidden")}>
          <div className="hidden items-center gap-2 font-bold md:flex">
            <svg
              className="size-5 text-brand"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              aria-hidden
            >
              <path d="M2 7h5m5 0h10M2 17h10m5 0h5" />
              <circle cx="9.5" cy="7" r="2.5" />
              <circle cx="14.5" cy="17" r="2.5" />
            </svg>
            {t.quiz.setup}
          </div>
          <fieldset
            disabled={making || submitting || locked || uploading || docs.loading}
            className="min-w-0 space-y-4 text-sm font-semibold disabled:opacity-70"
          >
            <label className="block">
              {t.quiz.chooseDoc}
              <select
                aria-label={t.quiz.chooseDoc}
                className={selectClass}
                value={available.length === 1 ? available[0].id : (docId ?? "")}
                onChange={(e) => {
                  reset();
                  setDocId(Number(e.target.value) || undefined);
                }}
              >
                {available.length > 1 && <option value="">{t.quiz.allDocs}</option>}
                {available.map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.title}
                  </option>
                ))}
              </select>
              <span className="mt-1.5 block text-xs font-normal text-ink-2">{t.quiz.count(total)}</span>
            </label>
            <label className="block">
              {t.quiz.format}
              <select
                className={selectClass}
                value={kind ?? ""}
                onChange={(e) => {
                  setKind((e.target.value as QuizItem["kind"]) || undefined);
                  setEditing(false);
                }}
              >
                <option value="">{t.quiz.mixed}</option>
                <option value="mcq">{t.quiz.mcq}</option>
                <option value="short">{t.quiz.short}</option>
              </select>
            </label>
            <label className="block">
              {t.quiz.length}
              <select
                className={selectClass}
                value={n}
                onChange={(e) => {
                  setLength(Number(e.target.value));
                  setEditing(false);
                }}
              >
                {Array.from(new Set([3, 5, 10, 15, 20, initialLength]))
                  .sort((a, b) => a - b)
                  .map((count) => (
                    <option key={count} value={count}>
                      {t.quiz.upTo(count)}
                    </option>
                  ))}
              </select>
            </label>
            {!uploading && (selected.length === 1 || without.length > 0) && (
              <details className="border-t border-line pt-3">
                <summary className="text-brand">{t.quiz.create}</summary>
                <div className="mt-3">{density}</div>
                <Button
                  className="mt-3 w-full"
                  variant="soft"
                  busy={making}
                  onClick={() => makeQuestions(!without.length)}
                >
                  {without.length ? t.quiz.make : t.quiz.refresh}
                </Button>
              </details>
            )}
          </fieldset>
          {locked ? (
            <div>
              <p className="mb-2 text-xs text-ink-2">{t.quiz.saved}</p>
              <Button variant="soft" className="w-full" disabled={submitting} onClick={reset}>
                {t.quiz.change}
              </Button>
            </div>
          ) : (
            <Button
              variant="soft"
              className="w-full"
              disabled={making || submitting || reading}
              aria-expanded={uploading}
              onClick={() => setUploading(!uploading)}
            >
              {uploading ? t.common.cancel : "+ " + t.quiz.add}
            </Button>
          )}
          {uploading && upload}
        </div>
      </Card>
      <Buddies className="mx-auto mt-6 hidden w-44 md:block" />
    </aside>
  );

  function content() {
    if (uploading)
      return (
        <Card className="text-center">
          <p>{t.quiz.intro}</p>
        </Card>
      );
    if (making) return <Card role="status">{t.quiz.making}</Card>;
    if (total && quiz.error) return <ErrorNote error={quiz.error} onRetry={quiz.reload} />;
    if (!items || docs.loading || (!retry && total && quiz.loading)) return <CardSkeleton lines={5} />;
    if (items.length)
      return (
        <Session
          key={quizKey + (retry ? ":retry" : "")}
          uid={uid}
          items={items}
          onAgain={reset}
          busy={submitting}
          setBusy={setSubmitting}
          onLock={() => {
            setLocked(true);
            setNotice("");
          }}
          onRetry={(missed) => {
            setRetry(missed);
            setRound((r) => r + 1);
          }}
        />
      );
    if (concept)
      return (
        <EmptyState emoji="📚" title={t.quiz.noneForTopic}>
          <p className="text-sm text-ink-2">{t.quiz.noneForTopicBody}</p>
          <ButtonLink href="/quiz" variant="soft">
            {t.quiz.allTopics}
          </ButtonLink>
        </EmptyState>
      );
    if (kind && total)
      return (
        <EmptyState emoji="📚" title={t.quiz.noMatch}>
          <Button onClick={() => setKind(undefined)}>{t.quiz.resetFilter}</Button>
        </EmptyState>
      );
    if (without.length)
      return (
        <EmptyState emoji="✍️" title={t.quiz.makeTitle}>
          <p className="text-sm text-ink-2">{t.quiz.makeBody(without.length)}</p>
          <Button onClick={() => makeQuestions()}>{t.quiz.make}</Button>
        </EmptyState>
      );
    return (
      <EmptyState emoji="🎉" title={t.quiz.noneLeft}>
        <p className="text-sm text-ink-2">{t.quiz.noneLeftBody}</p>
        <ButtonLink href="/" variant="soft">
          {t.quiz.toToday}
        </ButtonLink>
      </EmptyState>
    );
  }

  return (
    <div className={cx("mx-auto max-w-2xl", !concept && "md:max-w-none")}>
      <PageTitle>{title}</PageTitle>
      <div
        className={cx(
          "grid items-start gap-4",
          !concept && "md:grid-cols-[16rem_minmax(0,1fr)] lg:grid-cols-[18rem_minmax(0,1fr)] lg:gap-6",
        )}
      >
        {!concept && settings}
        <div className="min-w-0 space-y-3 wrap-anywhere">
          {notice && (
            <p className="text-sm text-ink-2" role="status">
              {notice}
            </p>
          )}
          {makeError !== null && <ErrorNote error={makeError} />}
          {content()}
        </div>
      </div>
    </div>
  );
}

type Done = { item: QuizItem; out: QuizAnswerOut; given: string };

/** "Why this question": the queue's reason with the model's own numbers (M10: explain the ML in the UI). */
function whyText(item: QuizItem, t: Dict) {
  switch (item.reason_kind) {
    case "review":
      return t.quiz.why.review(pct(item.p_recall === null ? null : 1 - item.p_recall));
    case "weak":
      return t.quiz.why.weak(pct(item.mastery));
    case "new":
      return t.quiz.why.new(item.page);
    case "fresh":
      return t.quiz.why.fresh;
    default:
      return t.quiz.why.practice(pct(item.mastery));
  }
}

const FAR_DAYS = 60;
const daysAhead = (iso: string) => (Date.parse(iso) - Date.now()) / 86_400_000;

const now = () => performance.now();
/** seconds since `start`, one decimal: the response time the forgetting model uses */
const secondsSince = (start: number) => Math.round((now() - start) / 100) / 10;

type RoundActions = { onAgain: () => void; onRetry: (items: QuizItem[]) => void };

function Session({
  uid,
  items,
  onAgain,
  onRetry,
  onLock,
  busy,
  setBusy,
}: RoundActions & {
  uid: string;
  items: QuizItem[];
  onLock: () => void;
  busy: boolean;
  setBusy: (busy: boolean) => void;
}) {
  const t = useT();
  const lang = useBuddyLang(); // the setting, or (auto) how you write
  const { ui } = useLang();
  const [index, setIndex] = useState(0);
  const [done, setDone] = useState<Done[]>([]);
  const [current, setCurrent] = useState<{ out: QuizAnswerOut; choice?: number } | null>(null);
  const [choice, setChoice] = useState<number>();
  const [text, setText] = useState("");
  const [error, setError] = useState<unknown>(null);
  const shownAt = useRef(0);

  useEffect(() => {
    shownAt.current = now();
    if (index > 0) window.scrollTo(0, 0);
  }, [index]);

  if (index >= items.length) return <Summary done={done} onAgain={onAgain} onRetry={onRetry} />;
  const item = items[index];

  async function submit(a: { choice?: number; answer?: string }) {
    if (busy || current) return;
    setBusy(true);
    setError(null);
    try {
      const out = await api.answer(uid, item.question_id, {
        ...a,
        response_time: secondsSince(shownAt.current),
        lang,
      });
      setCurrent({ out, choice: a.choice });
      onLock();
      const given = a.choice === undefined ? (a.answer ?? "") : item.options[a.choice];
      setDone((d) => [...d, { item, out, given }]);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  function next() {
    setCurrent(null);
    setChoice(undefined);
    setText("");
    setIndex((i) => i + 1);
  }

  const out = current?.out;
  return (
    <div className="space-y-4">
      <Card className="lg:p-7">
        <div className="mb-4 sm:mb-6">
          <div className="mb-2 flex justify-between text-sm font-semibold text-ink-2">
            <span>{t.quiz.progress(index + 1, items.length)}</span>
            <span>{t.quiz.score(done.filter((d) => d.out.correct).length)}</span>
          </div>
          <div className="flex gap-1" aria-hidden>
            {items.map((it, i) => (
              <div
                key={it.question_id}
                className={cx(
                  "h-1.5 flex-1 rounded-full",
                  i < done.length
                    ? done[i].out.correct
                      ? "bg-good"
                      : "bg-bad"
                    : i === index
                      ? "bg-brand"
                      : "bg-muted",
                )}
              />
            ))}
          </div>
        </div>

        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Chip className="bg-brand-soft font-semibold text-brand">{t.quiz[item.kind]}</Chip>
          {out && <Chip>{item.concept_name}</Chip>}
          <span className="text-xs text-ink-2">{t.common.page(item.page)}</span>
        </div>
        <h2
          className="whitespace-pre-line text-lg font-semibold leading-snug tracking-tight sm:text-2xl"
          aria-live="polite"
        >
          {item.question}
        </h2>

        {item.kind === "mcq" ? (
          <>
            <ul className="mt-4 space-y-2 sm:mt-5 sm:space-y-2.5">
              {item.options.map((opt, i) => {
                const isAnswer = out && out.answer_index === i;
                const isWrongPick = out && current?.choice === i && !out.correct;
                return (
                  <li key={i}>
                    <button
                      disabled={!!out || busy}
                      aria-pressed={choice === i}
                      onClick={() => setChoice(i)}
                      className={cx(
                        "flex w-full items-center gap-3 rounded-xl border px-3 py-2 text-left text-sm font-medium transition sm:py-3 sm:text-base",
                        !out && choice !== i && "border-line hover:border-brand hover:bg-brand-soft/40",
                        !out && choice === i && "border-brand bg-brand-soft ring-1 ring-brand",
                        isAnswer && "border-good bg-good/10",
                        isWrongPick && "border-bad bg-bad/10",
                        out && !isAnswer && !isWrongPick && "border-line opacity-60",
                      )}
                    >
                      <span
                        className={cx(
                          "grid size-8 shrink-0 place-items-center rounded-lg text-sm font-bold",
                          choice === i && !out ? "bg-brand text-brand-ink" : "bg-muted text-ink-2",
                        )}
                      >
                        {"ABCD"[i]}
                      </span>
                      <span className="flex-1">{opt}</span>
                      {isAnswer && <span aria-label={t.quiz.right}>✅</span>}
                      {isWrongPick && <span aria-label={t.quiz.picked}>❌</span>}
                    </button>
                  </li>
                );
              })}
            </ul>
            {!out && (
              <Button
                size="lg"
                className="mt-4"
                disabled={choice === undefined}
                busy={busy}
                onClick={() => submit({ choice })}
              >
                {t.quiz.check}
              </Button>
            )}
          </>
        ) : (
          <form
            className="mt-4 space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (text.trim()) void submit({ answer: text.trim() });
            }}
          >
            <textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              disabled={!!out || busy}
              rows={3}
              maxLength={500}
              aria-label={t.quiz.typeAnswer}
              placeholder={t.quiz.typeAnswer}
              className="w-full rounded-xl border border-line bg-page px-3 py-2 text-base outline-none focus:border-brand"
            />
            {!out && (
              <div className="flex gap-2">
                <Button type="submit" busy={busy} disabled={!text.trim()} className="flex-1">
                  {t.quiz.check}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => submit({ answer: t.quiz.dontKnow })}
                >
                  {t.quiz.dontKnow}
                </Button>
              </div>
            )}
          </form>
        )}
        <p className="mt-4 text-xs leading-relaxed text-ink-2">
          <span className="font-semibold">{t.quiz.whyThis}:</span> {whyText(item, t)}
        </p>
        {error !== null && <ErrorNote error={error} className="mt-3" />}
      </Card>

      {out && (
        <Card className={out.correct ? "border-good/50" : "border-bad/40"} aria-live="polite">
          <div className="text-lg font-semibold">
            {out.buddy?.message ?? (out.correct ? t.quiz.right : t.quiz.wrong)}
          </div>
          {out.feedback && <p className="mt-1 text-sm">{out.feedback}</p>}
          {!out.correct && (
            <p className="mt-2 text-sm">
              <span className="font-semibold">{t.quiz.answerWas}: </span>
              {out.correct_answer}
            </p>
          )}
          {out.explanation && <p className="mt-2 text-sm text-ink-2">{out.explanation}</p>}
          <p className="mt-3 text-xs text-ink-2">
            📄 {t.quiz.source}: {out.citation.document_title} · {t.common.page(out.citation.page)}
          </p>
          <p className="mt-2 text-xs text-ink-2">
            {daysAhead(out.logged.next_review_at) > FAR_DAYS
              ? t.quiz.nextReviewFar
              : t.quiz.nextReview(dayLabel(out.logged.next_review_at, new Date(), ui))}
          </p>
          <div className="mt-3 grid grid-cols-2 gap-2 text-center">
            <div className="rounded-xl bg-muted p-2">
              <div className="text-xs text-ink-2">{t.quiz.recallNow}</div>
              <div className="font-semibold">{pct(out.logged.p_recall_now)}</div>
            </div>
            <div className="rounded-xl bg-muted p-2">
              <div className="text-xs text-ink-2">{t.quiz.mastery}</div>
              <div className="font-semibold">{pct(out.logged.mastery)}</div>
            </div>
          </div>
          <Button size="lg" className="mt-4" onClick={next} autoFocus>
            {index + 1 < items.length ? t.quiz.next : t.quiz.results}
          </Button>
        </Card>
      )}
    </div>
  );
}

function Summary({ done, onAgain, onRetry }: RoundActions & { done: Done[] }) {
  const t = useT();
  const missed = done.filter((d) => !d.out.correct);
  const right = done.length - missed.length;
  return (
    <div className="space-y-4">
      <Card className="text-center">
        <div className="text-4xl" aria-hidden>
          {right === done.length ? "🏆" : right >= done.length / 2 ? "🔥" : "💪"}
        </div>
        <h2 className="mt-2 text-2xl font-bold">{t.quiz.doneTitle(right, done.length)}</h2>
        <p className="mt-1 text-sm text-ink-2">{right >= done.length * 0.7 ? t.quiz.doneGreat : t.quiz.doneOk}</p>
        <Link href="/me#feedback" className="mt-2 inline-block text-xs text-brand underline">
          {t.me.tellMe}
        </Link>
      </Card>
      {missed.length > 0 && (
        <Button
          size="lg"
          onClick={() => {
            window.scrollTo(0, 0);
            onRetry(missed.map((d) => d.item));
          }}
        >
          {t.quiz.retry(missed.length)}
        </Button>
      )}
      <Card>
        <h3 className="mb-2 font-bold">{t.quiz.reviewAnswers}</h3>
        <ul className="divide-y divide-line text-sm">
          {done.map(({ item, out, given }) => (
            <li key={item.question_id}>
              <details className="py-3">
                <summary className="font-semibold">
                  <span className={out.correct ? "text-good-ink" : "text-bad-ink"}>{out.correct ? "✓" : "✕"}</span>{" "}
                  {item.concept_name} · {t.quiz.mastery} {pct(out.logged.mastery)}
                </summary>
                <p className="mt-3 whitespace-pre-line font-medium">{item.question}</p>
                <p className="mt-2">
                  {t.quiz.picked} · {given}
                </p>
                {!out.correct && (
                  <p className="font-semibold text-good-ink">
                    {t.quiz.answerWas} · {out.correct_answer}
                  </p>
                )}
                <p className="mt-2 text-ink-2">{out.explanation}</p>
                <p className="mt-1 text-xs text-ink-2">
                  {item.document_title} · {t.common.page(item.page)}
                </p>
              </details>
            </li>
          ))}
        </ul>
      </Card>
      <div className="grid grid-cols-2 gap-2">
        <Button variant="soft" onClick={onAgain}>
          {t.quiz.again}
        </Button>
        <ButtonLink href="/">{t.quiz.toToday}</ButtonLink>
      </div>
    </div>
  );
}
