"""M7 quiz generation: concepts and questions from lecture chunks, validation, and grading.

Every question carries a concept_id ("<course>:<slug>", e.g. "signals:region-of-convergence"). Answers go
to /log_answer under that concept, so the forgetting model and BKT track it like any other concept, and
classmates who upload the same course share concept ids (the item-difficulty features use that).

With Claude: one structured-output call lists the concepts, then one call per group of pages writes the
questions; concept_id is a JSON-schema enum of the listed concepts, so it can't be invented. Offline:
concepts = slide titles, and questions are made from patterns on the slides ("term: definition",
"x = formula", "f(t) ↔ F(s)"). Both pass the same validator.
"""

from __future__ import annotations

import math
import random
import re
import unicodedata
import zlib
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from typing import Literal

from stressbuddies.notes.chunking import NAVIGATION_HEADING_RE, Chunk, is_navigation
from stressbuddies.notes.llm import LLMConfig, LLMUnavailable, parse, prompt
from stressbuddies.notes.quiz_code import Exercise, is_r_slide, r_exercises
from stressbuddies.notes.text import CJK_RE, CJK_RUN_RE, approx_tokens, body_lines, slug, tokens
from stressbuddies.persona.voice import system_prompt

_BULLET_CHARS = "•●○◦▪▫■□‣⁃∙·-–—*➢➤►▶✓ "
_NOT_A_TERM_RE = re.compile(r"^(e\.?g\.?|examples?|rule\s*#?\d+|step \d+|notes?|notation|assume|applications?|"
                            r"tips?|take\s*away|key takeaway|introduction|definition|warning|questions?|output|"
                            r"answers?|error|solution|exercise|reference material|fall|spring|summer|winter|"
                            r"it|this|that|there|these|those|what|how|why|which|we|they|you|he|she|"
                            r"例|範例|例子|注意|目標|缺點|優點|保證|結論)\b", re.I)
_ADMIN_RE = re.compile(r"^(?:what.s in this|what is in this|table of contents|syllabus|course logistics|"
                       r"learning objectives|housekeeping|reading list|課程大綱|學習目標)", re.I)
_CODE_RE = re.compile(r"^(?:[>#➤⇝]|\[\d+|\w+\([^()]* = [^()]*\)$)|<-|->|#|�|https?://")


@dataclass
class Concept:
    concept_id: str
    name: str
    pages: list[int]


@dataclass
class Question:
    page: int
    concept_id: str
    kind: str  # mcq | short
    question: str
    options: list[str]
    answer_index: int | None
    answer: str
    explanation: str
    lang: str
    source: str  # claude | rules

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class QuizBuild:
    concepts: list[Concept]
    questions: list[Question]
    rejected: list[tuple[str, str]] = field(default_factory=list)  # (reason, question text)
    mode: str = "rules"
    note: str | None = None


def course_key(course: str | None) -> str:
    return slug(course or "", 40) if course and course.strip() else "general"


def concept_id(course: str, concept_slug: str) -> str:
    return f"{course}:{slug(concept_slug)}"[:128]


def is_quiz_page(chunk: Chunk) -> bool:
    """Pages worth questions: not the title, outline, summary or a page with almost no text."""
    if not chunk.text or _ADMIN_RE.match(chunk.heading):
        return False
    if is_navigation(chunk.heading, chunk.page, chunk.text) and (
        NAVIGATION_HEADING_RE.match(chunk.heading) or not any(_definitions(chunk))
    ):
        return False
    if chunk.page == 1 and re.search(r"\b(?:reference material|university|department of|instructor:)\b",
                                     chunk.text, re.I) and chunk.text.count("\n") <= 4:
        return False
    return bool(body_lines(chunk.text, chunk.heading)) and approx_tokens(chunk.text) >= 15


def _bullets(chunk: Chunk) -> list[str]:
    lines = body_lines(chunk.text, chunk.heading)
    return [b for ln in lines if len(b := ln.strip(_BULLET_CHARS)) > 3 and not _CODE_RE.search(b)]


def _lang(chunk: Chunk) -> str:
    return "zh" if chunk.lang == "zh" else "en"


def _norm(s: str) -> str:
    # NFKC alone would collapse x² and x2 to the same answer.
    s = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: "^" + m[0], s)
    s = unicodedata.normalize("NFKC", s).lower().replace("−", "-").replace("–", "-")
    s = re.sub(r"[\s_`'\"“”‘’「」『』]", "", s)
    return s.rstrip(".。,，;；!！")


def _num(s: str) -> float | None:
    try:
        if "/" in s and re.fullmatch(r"-?\d+(\.\d+)?/\d+(\.\d+)?", s):
            a, b = s.split("/")
            return float(a) / float(b)
        return float(s)
    except (ValueError, ZeroDivisionError):
        return None


# ------------------------------------------------------------------------------------------ validation
def gives_away(question: str, answer: str) -> bool:
    """The answer is written in the question: as a substring for longer answers, as a whole token for
    short ones ('p_i' in '(s − p_i)' gives it away; 'R1' in 'R10' does not)."""
    a = _norm(answer)
    if len(a) > 3 or CJK_RE.search(a):
        return a in _norm(question)
    token = answer.strip()
    return bool(token) and re.search(rf"(?<![\w]){re.escape(token)}(?![\w])", question, re.I) is not None


def validate(questions: list[Question], pages_ok: set[int], concepts_ok: set[str]) -> tuple[list[Question],
                                                                                             list[tuple[str, str]]]:
    kept, rejected, seen = [], [], set()
    for q in questions:
        reason = _problem(q, pages_ok, concepts_ok)
        key = _norm(q.question)
        if reason is None and key in seen:
            reason = "duplicate question"
        if reason:
            rejected.append((reason, q.question))
        else:
            seen.add(key)
            kept.append(q)
    return kept, rejected


def _problem(q: Question, pages_ok: set[int], concepts_ok: set[str]) -> str | None:
    if q.page not in pages_ok:
        return f"page {q.page} is not in this document"
    if q.concept_id not in concepts_ok:
        return f"unknown concept {q.concept_id!r}"
    if not q.question.strip() or len(q.question) > 600:
        return "empty or too long question"
    if q.kind == "mcq":
        opts = [o.strip() for o in q.options]
        if len(opts) != 4 or any(not o for o in opts):
            return "a multiple-choice question needs 4 non-empty options"
        normed = [_norm(o) for o in opts]
        if len({v if (v := _num(o)) is not None else o for o in normed}) != 4:
            return "duplicate options"
        if q.answer and _norm(q.answer) not in normed:
            return "answer text is not an option"
        if q.answer:
            q.answer_index = normed.index(_norm(q.answer))  # trust the answer text over the index
        if q.answer_index is None or not 0 <= q.answer_index < 4:
            return "the correct option is not marked"
        q.options, q.answer = opts, opts[q.answer_index]
    elif q.kind == "short":
        q.options, q.answer_index = [], None
        if not q.answer.strip() or len(q.answer) > 200:
            return "a short answer must be 1-200 characters"
        if gives_away(q.question, q.answer):
            return "the question gives the answer away"
    else:
        return f"unknown kind {q.kind!r}"
    return None


# -------------------------------------------------------------------------------------- offline (rules)
# slide titles that name no topic: "Definition" in lecture 6 and lecture 7 are different concepts
GENERIC_SLUGS = frozenset("""definition definitions property properties example examples introduction intro
motivation background overview review exercise exercises practice notes theorem theorems proof proofs
applications application method methods algorithm summary basics basic""".split())


def topic_slug(doc_title: str, chunks: list[Chunk]) -> str:
    """The lecture's topic from its title page ('Lecture 6: The Laplace Transform' -> 'laplace-transform')."""
    first = next((c for c in chunks if c.page == 1 and c.heading), None)
    s = slug(first.heading if first else doc_title)
    s = re.sub(r"^(lecture|lec|chapter|ch|week|unit|part)-?\d+-", "", s)
    s = re.sub(r"^\d+-", "", s)
    return re.sub(r"(^|-)the-", r"\1", s)


def concepts_from_headings(chunks: list[Chunk], course: str, topic: str = "") -> list[Concept]:
    out: dict[str, Concept] = {}
    for c in chunks:
        if not is_quiz_page(c):
            continue
        name = re.sub(r"\s*[(（]\s*\d+\s*[)）]\s*$", "", c.heading or "").strip() or c.text.split("\n")[0][:60]
        s = slug(name)
        if topic and s in GENERIC_SLUGS:
            s = f"{topic}-{s}"
        cid = concept_id(course, s)
        concept = out.setdefault(cid, Concept(cid, name, []))
        if c.page not in concept.pages:
            concept.pages.append(c.page)
    return list(out.values())


_DEF_RE = re.compile(r"^(?P<term>[^:：=↔]{2,60}?)\s*[:：]\s*(?P<def>.{6,})$")
_PROSE_DEF_RE = re.compile(
    r"^(?:An? |The )?([A-Za-z][\w -]{1,40}?) (?:is (?:an?|the) |are (?:the )?|refers to |"
    r"is defined as |means |describes |denotes )(.{10,})$", re.I)
_ZH_DEF_RE = re.compile(r"^([㐀-鿿A-Za-z]{2,12}?)(?:是指|指的是|意指|定義為|是)(.{6,})$")
_NAMED_RE = re.compile(r"^(.{12,160}?) (?:is|are) (?:also )?(?:called|known as|termed) "
                       r"(?:an? |the )?([A-Za-z][\w -]{1,40})[.]?$", re.I)
_PREDICATE = (r"(?:converts?|transforms?|stores?|maps?|transmits?|transfers?|prevents?|measures?|"
              r"controls?|regulates?|reduces?|increases?|requires?|produces?|provides?) .{12,}")
_FUNCTION_RE = re.compile(
    rf"^(?:An? |The )?([A-Za-z][\w-]*(?: [A-Za-z][\w-]*){{0,3}}?) ({_PREDICATE})$", re.I)
_ZH_FUNCTION_RE = re.compile(r"^([㐀-鿿]{2,8}?)((?:負責|用於|可將|能將|可以將|能夠將|主要功能是).{6,})$")


_ZH_NOT_TERM = re.compile("[很不要會是的了能可就都也]")  # verbs / particles: a phrase, not a name


def _is_term(term: str) -> bool:
    words = len(re.findall(r"[A-Za-z]+", term))
    zh = len(CJK_RE.findall(term))
    return 0 < words + zh and words <= 7 and zh <= 10 and not _NOT_A_TERM_RE.match(term) and \
        not re.search(r'^[\d\W]|[=↔<>#"{};]|\(\)|\b(?:is|are|can|will|should|to)$', term, re.I) and \
        not _ZH_NOT_TERM.search(term)


def _definitions(c: Chunk) -> Iterator[tuple[str, str]]:
    # In readings a heading often ends with a colon and its explanation starts
    # on the following line. Reassemble split sentences before testing them.
    lines = [s for line in body_lines(c.text, c.heading)
             for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])|(?<=[。！？])\s*", line) if s]
    for i, line in enumerate(lines):
        b = line.strip(_BULLET_CHARS)
        if _CODE_RE.search(b) or b.startswith("o "):
            continue
        for continuation in lines[i + 1:i + 4]:
            if len(b) > 240 or re.search(r"[.!?。？]$", b) or _CODE_RE.search(continuation):
                break
            if b.endswith((":", "：")) and not re.search(r"[:：]|^[•●▪*-]", continuation):
                b += " " + continuation.removeprefix("o ")
            elif continuation[:1].islower() and not continuation.startswith("o ") and ":" not in continuation:
                b += " " + continuation
            else:
                break
        named = _NAMED_RE.match(b)
        if named:
            desc, term = named.groups()
        elif m := (_DEF_RE.match(b) or _PROSE_DEF_RE.match(b) or _ZH_DEF_RE.match(b)
                   or _FUNCTION_RE.match(b) or _ZH_FUNCTION_RE.match(b)):
            term, desc = (v.strip() for v in m.groups())
        else:
            continue
        if (not desc or not _is_term(term)
                or re.search(r"\b(?:called|known as|termed|is|are|when|if|because|and|or|not|never)\b", term, re.I)
                or re.match(r"(?:not |called |known as |also called |termed |不是|否)", desc, re.I)
                or re.search(r"\b(?:it|this|that|they|these|those)\b", desc.split()[0], re.I)
                or re.search(r"[?？:：,，]$|\b(?:is|are|the|of|and|or|to|for|in|a|an|can|will)$", desc, re.I)
                or re.search(r"[=↔]|\(\)|�", desc) or len(desc) > 240
                or len(re.findall(r"[A-Za-z]+|[㐀-鿿]", desc)) < 3):
            continue
        yield term, desc


def _strip_paren(s: str) -> str:
    """Drop a trailing note in brackets ('n / m（元素個數 / bucket 個數）', '(plus the initial voltage)') but
    keep math brackets ('1/(s + a)')."""
    m = re.search(r"\s*[（(]([^()（）]*)[)）]\s*$", s)
    if m and (CJK_RE.search(m.group(1)) or len(re.findall(r"[A-Za-z]{3,}", m.group(1))) >= 2):
        return s[:m.start()].strip()
    return s.strip()


_PROSE_RE = re.compile(r"[A-Za-z]{3,}\s+[A-Za-z]{3,}\s+[A-Za-z]{3,}")  # three real words in a row
# a spaced arrow starts a consequence ("s = 1 → unstable"); an unspaced one is math ("lim s→∞")
_FORMULA_END_RE = re.compile(r",\s|，|;\s|；|\s+[→⇒]\s| where | is | so | if | when |\s*(?=[（㐀-鿿])")
_FILLER_RE = re.compile(r"\b(the|a|an|of|to|for|from|and|or|with|is|are|that|this|output|input)\b", re.I)


def _formula_key(rhs: str) -> str | None:
    """The formula part of a right-hand side: 'σ + jω is a complex frequency' -> 'σ + jω'; None for prose."""
    key = _strip_paren(_FORMULA_END_RE.split(rhs, maxsplit=1)[0]).strip()
    if not 1 <= len(key) <= 40 or not re.search(r"[A-Za-z0-9]", key) or _PROSE_RE.search(key) \
            or _FILLER_RE.search(key):
        return None
    return key


def _formula_lhs_ok(lhs: str) -> bool:
    """The left side must name a quantity, not be a sentence: 'Closed-loop gain: v_O / v_I' is fine,
    'Assume x(t) = 0 for t < 0 and no impulses at t' is not."""
    tail = re.split(r"[:：]\s*", lhs)[-1]
    return len(lhs) <= 70 and len(re.findall(r"[A-Za-z]{2,}", tail)) <= 5 and \
        not re.search(r"e\.g\.|例如|^assume|^假設", tail, re.I)


def _rng(*key) -> random.Random:
    return random.Random(zlib.crc32("|".join(map(str, key)).encode("utf-8")))


def _reading_exercises(c: Chunk, facts: list[tuple[str, str]]) -> Iterator[Exercise]:
    # A list of examples with parenthetical explanations (e.g. benefits and their meanings).
    items = [line[2:].strip() for line in c.text.splitlines() if line.startswith("o ") and len(line) <= 80]
    labels = [re.split(r" \(", item)[0] for item in items]
    if len(labels) >= 4:
        for item, label in zip(items, labels, strict=True):
            m = re.search(r" \(([^()]{8,60})\)$", item)
            if m and len(m[1].split()) >= 3:
                others = tuple(s for s in labels if s != label)
                yield Exercise(f"Which option does the reading describe as “{m[1]}”?", label, item, others)

    # Use the situation as the question and the recommended action as the answer.
    actions = []
    for _, desc in facts:
        scenario = re.fullmatch(r"((?:When|If) [^,]{5,110}),\s+(.{10,150})", re.sub(r" \([^()]*\)", "", desc))
        action = scenario[2] if scenario else desc
        if re.match(r"(?:always|use|ask|look|approach|defer|avoid|request|consider|check|shift) ", action, re.I):
            actions.append((scenario, action[0].upper() + action[1:], desc))
    for scenario, answer, evidence in actions:
        if scenario and len(actions) >= 4:
            others = tuple(a for _, a, _ in actions if a != answer)
            yield Exercise(f"{scenario[1]}, what does the reading recommend?", answer, evidence, others)

    for term, desc in sorted(facts, key=lambda f: _dice(*f)):
        if any(_norm(t) != _norm(term) and _norm(d) == _norm(desc) for t, d in facts):
            continue  # two terms share the same definition
        if re.search(r"\bO\(", desc) and re.search(r"平均|最壞|worst case|average", desc, re.I):
            continue  # test the bound directly instead of guessing the operation
        # Draw alternatives only from the same page. Otherwise prefer recall over random fillers.
        others = tuple(t for t, d in facts if _norm(t) != _norm(term) and _norm(t) not in _norm(desc)
                       and _dice(d, desc) < 0.55)
        # Contrasting pairs give plausible misconceptions even on a sparse page.
        pair = re.fullmatch(r"(Infinite|Zero) (input|output) (impedance|resistance)", term, re.I)
        if pair:
            others = tuple(s for a in ("Infinite", "Zero") for b in ("input", "output")
                           if (s := f"{a} {b} {pair[3]}").lower() != term.lower())
        shown = re.sub(re.escape(term), "____", desc, flags=re.I)
        if re.fullmatch(_PREDICATE, desc, re.I):
            prompt = f"Complete the statement from your notes.\n____ {shown}"
        elif CJK_RE.search(desc) or (CJK_RE.search(term) and not re.search("[A-Za-z]", term)):
            prompt = f"「{shown}」指的是什麼？"
        elif len(others) >= 3:
            if re.search(r"challenges?\b(?!.*strateg)", c.heading, re.I):
                prompt = f"{shown}\nWhich challenge does this illustrate?"
            elif len(desc.split()) >= 10:
                prompt = f"{shown}\nWhich idea from the reading does this illustrate?"
            else:
                prompt = f"Which term matches this description?\n“{shown}”"
        elif len(term.split()) > 4 or len(desc.split()) > 24:
            continue  # don't require a paragraph heading verbatim
        else:
            prompt = f"What term describes “{shown}”?"
        yield Exercise(prompt, term, f"{term} — {desc}", others)


def _complexities(c: Chunk) -> Iterator[Exercise]:
    """Preserve qualifiers like average vs worst case, even when both occur on one line."""
    for line in _bullets(c):
        for match in re.finditer(r"\bO\((?:[^()，。;；]|\([^()]{1,20}\)){1,36}\)", line):
            before, after = line[:match.start()], line[match.end():]
            if len(before.strip()) < 2 or not re.search(r"[A-Za-z㐀-鿿]", before):
                continue
            if re.search(r"\b(?:not|isn't)\s*$|不是\s*$", before, re.I):
                continue
            context = f"{before}____{after}"
            label = "填入 Big O 複雜度" if CJK_RE.search(line) else "Fill in the Big O bound"
            title = f" ({c.heading})" if c.heading else ""
            yield Exercise(f"{label}{title}\n{context}", match[0], line)


def _ratio_example(context: str, answer: str) -> Exercise | None:
    """Turn a simple ratio into a substitution problem. Never execute text from a PDF."""
    m = re.fullmatch(r"(1\+|-)?([a-zA-Z]\d?)/([a-zA-Z]\d?)", re.sub(r"\s", "", answer.replace("−", "-")))
    if not m or m[2].lower() == m[3].lower():
        return None
    numerator, denominator = m[2], m[3]
    a, b = (2, 8) if (numerator, denominator) == ("n", "m") else (8, 2)
    ratio = Fraction(a, b)
    values = {"": ratio, "-": -ratio, "1+": 1 + ratio}
    result = values[m[1] or ""]
    distractors = tuple(str(v) for v in [*values.values(), 1 / ratio] if v != result)
    given = f"{numerator} = {a}, {denominator} = {b}"
    question = f"已知 {given}，求下列數值。" if CJK_RE.search(context) else f"Use {given} to find the missing value."
    substitution = f"{m[1] or ''}{a}/{b}"
    return Exercise(f"{question}\n{context} = ?", str(result), f"{answer} = {substitution} = {result}", distractors)


def _formulas(c: Chunk) -> Iterator[Exercise]:
    title = _strip_paren(c.heading) or c.heading
    pairs = []
    for b in _bullets(c):
        b = re.sub(r"(?<![<>=!])\s*=\s*(?!=)", " = ", b).strip()
        for sep in (" = ", " ↔ "):
            if sep not in b:
                continue
            lhs, rhs = b.rsplit(sep, 1)
            answer = _formula_key(rhs)
            if not answer or not _formula_lhs_ok(lhs) or answer.endswith((",", "{", "+", "-", "/", "*")):
                continue
            if re.search(r"[,，]\s*\w+\(\w+\)$", lhs) or re.search(r"[:：=↔]", answer):
                continue
            if re.match(r"\d+\s*時", rhs):
                continue  # an input to a scenario, not the result
            if answer.count("(") != answer.count(")") or (re.fullmatch(r"\w", lhs) and re.fullmatch(r"\w", answer)):
                continue
            context = lhs if not title or title.lower() in lhs.lower() else f"{title} — {lhs}"
            pairs.append((context, sep, answer, b))
            break
    recall = []
    for context, sep, answer, evidence in pairs:
        if sep == " = " and (example := _ratio_example(context, answer)):
            yield example
            recall.append(Exercise(f"{context} = ?", answer, evidence))
            continue
        # A transform table supplies its own distractors. Don't mix unrelated equations.
        others = tuple(a for _, op, a, _ in pairs if sep == op == " ↔ " and _norm(a) != _norm(answer))
        yield Exercise(f"{context}{sep.rstrip()} ?", answer, evidence, others)
    yield from recall


def _page_text(parts: list[Chunk]) -> str:
    """Reassemble adjacent search windows, including sentences split across the boundary."""
    lines = parts[0].text.splitlines()
    for part in parts[1:]:
        more = body_lines(part.text, part.heading)
        if lines and more and lines[-1] == more[0]:
            more = more[1:]
        lines.extend(more)
    return "\n".join(lines)


def rule_questions(chunks: list[Chunk], concepts: list[Concept], per_page: int = 2) -> list[Question]:
    """Use complete, page-local examples. Overlapping chunks share one question budget."""
    page_concept = {p: c.concept_id for c in concepts for p in c.pages}
    by_page = defaultdict(list)
    for c in chunks:
        if is_quiz_page(c) and c.page in page_concept:
            by_page[c.page].append(c)
    out = []
    for page, parts in by_page.items():
        first = parts[0]
        c = Chunk(first.index, page, first.heading, _page_text(parts), first.lang, sum(p.n_tokens for p in parts))
        facts = list(dict.fromkeys(_definitions(c)))
        is_r = is_r_slide(c)
        exercises = list(r_exercises(c)) if is_r else []
        exercises.extend(_reading_exercises(c, facts))
        if not is_r:
            exercises.extend(_formulas(c))
            exercises.extend(_complexities(c))
        seen = set()
        for ex in exercises:
            if len(seen) == per_page:
                break
            others = list({_norm(a): a for a in ex.alternatives if _norm(a) != _norm(ex.answer)}.values())
            if gives_away(ex.prompt, ex.answer) or _norm(ex.prompt) in seen:
                continue
            options = []
            if len(others) >= 3:
                options = [ex.answer, *_rng(page, ex.answer).sample(others, 3)]
                _rng(page, ex.answer, "order").shuffle(options)
            seen.add(_norm(ex.prompt))
            prefix = f"第 {page} 頁" if _lang(c) == "zh" else f"Page {page}"
            out.append(Question(page, page_concept[page], "mcq" if options else "short", ex.prompt, options,
                                options.index(ex.answer) if options else None, ex.answer,
                                f"{prefix} · {ex.evidence}", _lang(c), "rules"))
    return out


# ------------------------------------------------------------------------------------------------ Claude
def _pages_block(chunks: list[Chunk]) -> str:
    return "\n\n".join(f'<page number="{c.page}">\n{c.text}\n</page>' for c in chunks)


def claude_concepts(client, cfg: LLMConfig, doc_title: str, chunks: list[Chunk], course: str,
                    existing: list[Concept] | None = None) -> list[Concept]:
    from pydantic import BaseModel

    class ConceptOut(BaseModel):
        slug: str
        name: str
        pages: list[int]

    class ConceptList(BaseModel):
        concepts: list[ConceptOut]

    known = "\n".join(f"- {c.concept_id.split(':', 1)[1]}: {c.name}" for c in existing or []) or "(none yet)"
    user = (f"Lecture: {doc_title}\n\nExisting concepts in this course (reuse a slug when it is the same concept):\n"
            f"{known}\n\nSlides:\n{_pages_block(chunks)}")
    out = parse(client, cfg, effort=cfg.quiz_effort, output_format=ConceptList, max_tokens=16000,
                system=prompt("quiz_concepts"), messages=[{"role": "user", "content": user}])
    pages_ok = {c.page for c in chunks}
    concepts: dict[str, Concept] = {}
    for c in out.concepts:
        pages = sorted({p for p in c.pages if p in pages_ok})
        if not pages or not c.name.strip():
            continue
        cid = concept_id(course, c.slug)
        if cid in concepts:
            concepts[cid].pages = sorted(set(concepts[cid].pages) | set(pages))
        else:
            concepts[cid] = Concept(cid, c.name.strip()[:200], pages)
    if not concepts:
        raise LLMUnavailable("Claude listed no usable concepts")
    return list(concepts.values())


def _page_groups(chunks: list[Chunk], max_pages: int = 6, max_tokens: int = 2500) -> list[list[Chunk]]:
    groups, cur, size = [], [], 0
    for c in chunks:
        if cur and (len({x.page for x in cur} | {c.page}) > max_pages or size + c.n_tokens > max_tokens):
            groups.append(cur)
            cur, size = [], 0
        cur.append(c)
        size += c.n_tokens
    return groups + ([cur] if cur else [])


def claude_questions(client, cfg: LLMConfig, doc_title: str, chunks: list[Chunk], concepts: list[Concept],
                     per_page: int) -> list[Question]:
    from pydantic import BaseModel, create_model

    pages = {chunk.page for chunk in chunks}
    concepts = [c for c in concepts if pages.intersection(c.pages)]
    if not concepts:
        return []
    ids = tuple(c.concept_id for c in concepts)
    question_model = create_model(
        "QuizQuestion", __base__=BaseModel, page=(int, ...), concept_id=(Literal[ids], ...),
        kind=(Literal["mcq", "short"], ...), question=(str, ...), options=(list[str], ...),
        answer_index=(int, ...), answer=(str, ...), explanation=(str, ...))
    batch_model = create_model("QuizQuestions", __base__=BaseModel, questions=(list[question_model], ...))
    concept_lines = "\n".join(f"- {c.concept_id}: {c.name} (pages {', '.join(map(str, c.pages))})" for c in concepts)
    user = (f"Lecture: {doc_title}\n\nConcepts:\n{concept_lines}\n\nWrite up to {per_page} question(s) per page for "
            f"these pages:\n\n{_pages_block(chunks)}")
    out = parse(client, cfg, effort=cfg.quiz_effort, output_format=batch_model, max_tokens=16000,
                system=prompt("quiz_questions"), messages=[{"role": "user", "content": user}])
    lang = {c.page: _lang(c) for c in chunks}
    return [Question(q.page, q.concept_id, q.kind, q.question.strip(), list(q.options),
                     q.answer_index if q.kind == "mcq" else None, q.answer.strip(), q.explanation.strip(),
                     lang[q.page], "claude") for q in out.questions if q.page in pages]


def _grounded_questions(questions: list[Question], chunks: list[Chunk], concepts: list[Concept],
                        per_page: int) -> tuple[list[Question], list[tuple[str, str]]]:
    """Reject cross-topic or unsupported model output even when the response schema is valid."""
    sources = defaultdict(str)
    for chunk in chunks:
        sources[chunk.page] += chunk.text + "\n"
    allowed = {c.concept_id: c.pages for c in concepts}
    valid, rejected = validate(questions, set(sources), set(allowed))
    kept, counts = [], defaultdict(int)
    for q in valid:
        source = sources[q.page]
        words = set(tokens(source))
        # A novel result (e.g. a calculation) needs a quoted premise from the page.
        quotes = re.findall(r'["“「]([^"”」]{4,160})["”」]', q.explanation)
        supported = gives_away(source, q.answer) or any(
            _norm(quote) in _norm(source) and set(tokens(quote)).intersection(tokens(q.question))
            for quote in quotes)
        if q.page not in allowed[q.concept_id]:
            reason = "concept not taught on cited page"
        elif counts[q.page] >= per_page:
            reason = "page question limit"
        elif not (words.intersection(tokens(q.question)) and supported and q.explanation.strip()):
            reason = "insufficient support on cited page"
        elif q.kind == "mcq" and gives_away(q.question, q.answer):
            reason = "the question gives the answer away"
        else:
            kept.append(q)
            counts[q.page] += 1
            continue
        rejected.append((reason, q.question))
    return kept, rejected


def build_quiz(doc_title: str, chunks: list[Chunk], course: str, per_page: int = 2, pages: set[int] | None = None,
               existing: list[Concept] | None = None, client=None, cfg: LLMConfig | None = None) -> QuizBuild:
    cfg = cfg or LLMConfig()
    quiz_chunks = [c for c in chunks if is_quiz_page(c) and (pages is None or c.page in pages)]
    pages_ok = {c.page for c in quiz_chunks}
    note = None
    rejected = []
    if client is not None and quiz_chunks:
        try:
            concepts = claude_concepts(client, cfg, doc_title, quiz_chunks, course, existing)
            questions: list[Question] = []
            groups = _page_groups(quiz_chunks)
            remaining = []
            for i, group in enumerate(groups):
                try:
                    questions += claude_questions(client, cfg, doc_title, group, concepts, per_page)
                except LLMUnavailable as exc:
                    if not questions:
                        raise
                    # Preserve completed batches and avoid further calls during an outage.
                    remaining = [c for batch in groups[i:] for c in batch]
                    note = f"used rules for remaining pages: {exc}"
                    break
            kept, rejected = _grounded_questions(questions, quiz_chunks, concepts, per_page)
            if kept and remaining:
                completed = {q.page for q in kept}
                remaining = [c for c in remaining if c.page not in completed]
                covered = {p for concept in concepts for p in concept.pages}
                missing = [c for c in remaining if c.page not in covered]
                by_id = {c.concept_id: c for c in concepts}
                for c in concepts_from_headings(missing, course, topic_slug(doc_title, chunks)):
                    if c.concept_id in by_id:
                        by_id[c.concept_id].pages.extend(c.pages)
                    else:
                        concepts.append(c)
                extra = rule_questions(remaining, concepts, per_page)
                kept, dropped = validate(kept + extra, pages_ok, {c.concept_id for c in concepts})
                mode = "hybrid" if any(q.source == "rules" for q in kept) else "claude"
                return QuizBuild(concepts, kept, rejected + dropped, mode, note)
            if kept:
                return QuizBuild(concepts, kept, rejected, "claude")
            note = f"all {len(questions)} of Claude's questions failed validation; using rule-made questions"
        except LLMUnavailable as exc:
            note = f"rule-made questions: {exc}"
    concepts = concepts_from_headings(quiz_chunks, course, topic_slug(doc_title, chunks))
    kept, dropped = validate(rule_questions(quiz_chunks, concepts, per_page), pages_ok,
                             {c.concept_id for c in concepts})
    return QuizBuild(concepts, kept, rejected + dropped, "rules", note)


# ---------------------------------------------------------------------------------------------- grading
@dataclass
class Grade:
    correct: bool
    feedback: str
    graded_by: str  # choice | rules | claude


def _variants(answer: str) -> list[str]:
    """Accepted forms of a reference answer: as written, without a trailing (note), only its English
    part, only its 中文 part ('Time shift 時間平移' accepts 'time shift' and '時間平移')."""
    out = [answer, _strip_paren(answer)]
    # Accept abbreviations only when the note explicitly supplies matching initials.
    if m := re.fullmatch(r"([A-Za-z -]+) \(([A-Z]{2,8})\)", answer):
        initials = "".join(w[0] for w in re.findall(r"[A-Za-z]+", m[1])).upper()
        if m[2] == initials:
            out += [m[1], m[2]]
    latin = CJK_RUN_RE.sub(" ", answer).strip()
    zh = "".join(CJK_RUN_RE.findall(answer))
    if latin and zh:
        out += [latin, zh]
    return [v for v in dict.fromkeys(out) if v.strip()]


def _dice(a: str, b: str) -> float:
    ta, tb = tokens(a) or list(_norm(a)), tokens(b) or list(_norm(b))
    if not ta or not tb:
        return 0.0
    inter = sum(min(ta.count(t), tb.count(t)) for t in set(ta))
    return 2 * inter / (len(ta) + len(tb))


_MATH_RE = re.compile(r"[=+\-−*/^()\[\]{}|∫Σ√∞↔<>0-9]")


def grade_rules(q: Question, given: str) -> Grade:
    """Exact match after normalising (spaces, case, − vs -), equal numbers (0.5 = 1/2), or, for worded
    answers only, matching terms in order. Formulas never get partial credit: 'R2/R1' is not '1 + R2/R1'."""
    g = _norm(given)
    if not g:
        return Grade(False, "", "rules")
    if re.fullmatch(r"[a-zA-Z][\w.]*\(\)", q.answer):
        return Grade(given.strip() in (q.answer, q.answer[:-2]), "", "rules")
    if q.question.startswith("What does R return for ") and " " in q.answer:
        # Keep vector boundaries: "1 23" and "12 3" are different outputs.
        return Grade(given.strip().replace(",", " ").lower().split() == q.answer.lower().split(), "", "rules")
    for v in _variants(q.answer):
        nv = _norm(v)
        if g == nv:
            return Grade(True, "", "rules")
        a, b = _num(nv), _num(g)
        if a is not None and b is not None and math.isfinite(b) and math.isclose(a, b, rel_tol=1e-4):
            return Grade(True, "", "rules")
        # Allow articles and inflections, but keep the order, modifiers and polarity of a term.
        if (len(nv) > 4 and not _MATH_RE.search(v + given) and not CJK_RE.search(v + given)
                and tokens(v) and tokens(v) == tokens(given)):
            return Grade(True, "", "rules")
    return Grade(False, "", "rules")


def grade_claude(client, cfg: LLMConfig, q: Question, given: str, page_text: str = "") -> Grade:
    from pydantic import BaseModel

    class GradeOut(BaseModel):
        correct: bool
        feedback: str

    user = (f"Question: {q.question}\nReference answer: {q.answer}\nWhy: {q.explanation}\n"
            + (f"Slide text:\n{page_text}\n" if page_text else "") + f"\nStudent's answer: {given}")
    out = parse(client, cfg, effort="low", output_format=GradeOut, max_tokens=4000,
                system=system_prompt(prompt("grade_short")), messages=[{"role": "user", "content": user}])
    return Grade(bool(out.correct), out.feedback.strip(), "claude")


def grade(q: Question, *, choice: int | None = None, answer: str | None = None, client=None,
          cfg: LLMConfig | None = None, page_text: str = "") -> Grade:
    if q.kind == "mcq":
        if choice is None and answer is not None:  # the option text instead of its index
            normed = [_norm(o) for o in q.options]
            choice = normed.index(_norm(answer)) if _norm(answer) in normed else -1
        return Grade(choice == q.answer_index, "", "choice")
    given = answer or ""
    exact = grade_rules(q, given)
    if exact.correct or client is None:
        return exact
    try:  # rules said "wrong": let Claude check for an equivalent answer the rules can't see
        return grade_claude(client, cfg or LLMConfig(), q, given, page_text)
    except LLMUnavailable:
        return exact
