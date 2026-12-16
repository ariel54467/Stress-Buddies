"""Exercises from R reference tables and console transcripts. Never run uploaded code."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from stressbuddies.notes.chunking import Chunk


@dataclass
class Exercise:
    prompt: str
    answer: str
    evidence: str
    alternatives: tuple[str, ...] = ()


def is_r_slide(c: Chunk) -> bool:
    return bool(re.search(r"\bin R\b|(?m:^> |^\[1\] )|<-|\bR (?:functions|operators|programming)\b", c.text))


_OPERATOR = re.compile(r"(?:[+*/^%=-]|%%|%/%|[!=<>]=|[<>]|->>?|<<?-|\[\s*\]|\[\[\s*\]\]|\$)")
_FUNCTION = r"[a-zA-Z][\w.]*\(\)"
_RESULT = re.compile(r'(?:TRUE|FALSE|NA|NaN|-?Inf|-?\d+(?:\.\d+)?|"[^"]{1,30}")')
_EXPRESSION = re.compile(r"(?:(?:sqrt|round|sum|mean|length|nchar|class|typeof|c|rep|seq|abs)\b"
                         r'|"[^"]*"|[\d\s.,():+*/^%!=&|<>-]|TRUE|FALSE|NA)+')


def _operators(lines: list[str]) -> Iterator[Exercise]:
    """The table can have a code example between the symbol and the operation."""
    pairs = []
    for i, symbol in enumerate(lines[:-1]):
        if not _OPERATOR.fullmatch(symbol):
            continue
        label = lines[i + 1]
        if label.startswith("a ") and symbol in label and i + 2 < len(lines):
            label = lines[i + 2]
        if re.fullmatch(r"[A-Za-z][A-Za-z ()-]{2,75}", label):
            pairs.append((symbol, label.lower()))
    # Avoid ambiguous rows such as '=' and '<-' with identical descriptions.
    for symbol, label in pairs:
        if sum(name == label for _, name in pairs) != 1:
            continue
        others = tuple(s for s, _ in pairs if s != symbol)
        yield Exercise(f"Which R operator means “{label}”?", symbol, f"{symbol} means {label}.", others)


def _functions(lines: list[str]) -> Iterator[Exercise]:
    for line in lines:
        # Function glossaries appear in either order, e.g. "Substring: substr()".
        match = re.fullmatch(rf"([A-Za-z][\w -]{{2,45}}):\s*({_FUNCTION})\.?", line)
        if match:
            task, fn = match.groups()
            if task.lower().startswith(("get ", "set ", "create ", "convert ")):
                prompt = f"Which R function would you use to {task.lower()}?"
            else:
                prompt = f"Which R function is used for {task.lower()}?"
            yield Exercise(prompt, fn, line)
        match = re.fullmatch(rf"({_FUNCTION}):\s*([\w ,-]{{8,90}})\.?", line)
        if match:
            fn, task = match.groups()
            yield Exercise(f"Which R function is described as “{task}”?", fn, line)


def _outputs(lines: list[str]) -> Iterator[Exercise]:
    """Only use self-contained expressions with a printed result right next to them."""
    for i, line in enumerate(lines):
        expr, _, comment = line.partition("#")
        expr = expr.strip()
        if not expr or len(expr) > 90 or not _EXPRESSION.fullmatch(expr) or not re.search(r"[+*/^%!=&|<>()-]", expr):
            continue
        if expr.count("(") != expr.count(")") or "<-" in expr or "->" in expr:
            continue
        j = i + 1
        if j < len(lines) and lines[j].isdigit():  # slide's code line number
            j += 1
        result = comment.strip() if comment else (lines[j] if j < len(lines) else "")
        if not comment and not result.startswith(("#", "[1]")):
            continue
        if not comment and j + 1 < len(lines) and re.match(r"^(TRUE|FALSE|NA)\b", lines[j + 1]):
            continue  # wrapped output vector
        result = re.sub(r"^#+\s*(?:[\w ()|-]+:\s*)?", "", result).removeprefix("[1]").strip()
        values = result.split()
        if not 1 <= len(values) <= 6 or not all(_RESULT.fullmatch(v) for v in values):
            continue
        hint = " Give the values in order, separated by spaces." if len(values) > 1 else ""
        yield Exercise(f"What does R return for {expr}?{hint}", result, f"{expr} returns {result}.")


def r_exercises(c: Chunk) -> Iterator[Exercise]:
    lines = [re.sub(r"^(?:[•➤]\s*|>\s+|\d+\.\s+)", "", s).replace("ˆ", "^") for s in c.text.splitlines()]
    if "Operator" in lines and "Operation" in lines:
        yield from _operators(lines)
    yield from _functions(lines)
    yield from _outputs(lines)
