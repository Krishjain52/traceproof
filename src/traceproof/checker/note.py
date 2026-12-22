"""Remove any sentence whose numbers or accounts are not backed by a supported claim."""

import re

from traceproof.checker.check import Verdict

# Real ids start with the bank number, which tells them apart from words like SUM_OUT.
ACCOUNT = re.compile(r"\b\d+_[0-9A-Za-z]+\b")
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?\b")
NUMBER = re.compile(r"(?<![A-Za-z\d])-?\d[\d,]*(?:\.\d+)?")
WORDS = dict(
    zip(
        [
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
        ],
        range(2, 13),
        strict=True,
    )
)
WORD = re.compile(r"\b(" + "|".join(WORDS) + r")\b", re.IGNORECASE)


def _facts(verdict: Verdict) -> tuple[set[str], set[float], set[str]]:
    data = verdict.claim.model_dump()
    accounts = {data["account"]} | ({data["target"]} if "target" in data else set())
    numbers = {float(i) for i in data.get("txn_ids", [])}
    if "value" in data:
        numbers |= {float(data["value"]), float(round(data["value"]))}
    dates = set()
    for key in ("start", "end"):
        if key in data:
            t = data[key]
            dates |= {f"{t:%Y-%m-%d}", f"{t:%Y-%m-%d %H:%M}", f"{t:%Y-%m-%d %H:%M:%S}"}
    return accounts, numbers, dates


def filter_text(text: str, verdicts: list[Verdict]) -> tuple[str, list[str]]:
    """Return (kept text, removed sentences). Numbers in a sentence that names accounts must
    come from claims about those accounts, so a true figure cannot be moved to someone else."""
    facts = [_facts(v) for v in verdicts if v.status == "supported"]
    kept, removed = [], []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text.strip()):
        if not sentence:
            continue
        named = set(ACCOUNT.findall(sentence))
        rest = ACCOUNT.sub(" ", sentence)
        dates = {d.replace("T", " ") for d in DATE.findall(rest)}
        rest = DATE.sub(" ", rest)
        numbers = {float(n.replace(",", "")) for n in NUMBER.findall(rest)}
        numbers |= {float(WORDS[w.lower()]) for w in WORD.findall(rest)}
        usable = [f for f in facts if not named or f[0] & named]
        ok = (
            named <= set().union(*(f[0] for f in usable))
            and numbers <= set().union(*(f[1] for f in usable))
            and dates <= set().union(*(f[2] for f in usable))
        )
        (kept if ok else removed).append(sentence)
    return " ".join(kept), removed
