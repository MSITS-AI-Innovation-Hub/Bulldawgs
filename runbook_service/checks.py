"""Shared text checks: quote matching, register and force of wording."""
import re

# First- and second-person words not allowed in a runbook.
INFORMAL = re.compile(r"\b(you|your|yours|yourself|i|me|my|mine|we|us|our|ours)\b", re.I)
NUMBERED = re.compile(r"\b(title|part|section|chapter|article|appendix|attachment|exhibit|schedule|volume|phase|level|tier|tab|form|step|grade|class|type|category)\s*$", re.I)
MUST = re.compile(r"\b(must|shall|required|requires|mandatory)\b", re.I)
MUST_IN_QUOTE = re.compile(r"\b(must|shall|required|requires?|mandatory|may not|is to|are to|necessary)\b", re.I)


def words(text):
    """Lowercase words and numbers joined by single spaces, padded so substring tests respect word edges."""
    return " " + " ".join(re.findall(r"[a-z0-9]+", (text or "").lower())) + " "


def quote_in(quote, text):
    """Whether a quote appears in a text, comparing words only."""
    q = words(quote)
    return q.strip() != "" and q in words(text)


def quote_window(text, quote, pad=500):
    """The source text around a quote, for a grounding check."""
    found = list(re.finditer(r"[a-z0-9]+", text.lower()))
    want = re.findall(r"[a-z0-9]+", quote.lower())
    seq = [m.group(0) for m in found]
    for i in range(len(seq) - len(want) + 1):
        if want and seq[i:i + len(want)] == want:
            start, end = found[i].start(), found[i + len(want) - 1].end()
            return text[max(0, start - pad):end + pad]
    return quote


def informal(text):
    """First and second person words in a text."""
    hits = []
    for m in INFORMAL.finditer(text or ""):
        word = m.group(0)
        if word == "US":
            continue
        if word == "I" and NUMBERED.search((text or "")[:m.start()]):
            continue
        word = word.lower()
        if word not in hits:
            hits.append(word)
    return hits


def overstates_force(text, quote):
    """Whether a text says must/shall/required where its quote does not."""
    return bool(MUST.search(text or "")) and not MUST_IN_QUOTE.search(quote or "")


STOP = {"the", "a", "an", "of", "and", "for", "to", "or"}


def _stem(word):
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def role_in(role, text):
    """Whether every word of a role title appears in a text, ignoring plurals, order and small words."""
    want = {_stem(w) for w in words(role).split() if w not in STOP}
    have = {_stem(w) for w in words(text).split()}
    return bool(want) and want <= have


def padded(value, quote, minimum=0.6):
    """Whether a value says much more than its quote: too few of its longer words appear in the quote."""
    want = [w for w in words(value).split() if len(w) > 3]
    have = set(words(quote).split())
    return bool(want) and sum(w in have for w in want) / len(want) < minimum


def new_numbers(value, text):
    """Numbers in a value that do not appear in a text."""
    have = set(re.findall(r"\d+", text or ""))
    return [n for n in re.findall(r"\d+", value or "") if n not in have]


# Subsection markers such as (a), (1), (ii), (A).
MARKER = re.compile(r"(?m)^\s*\*?\s*((?:\((?:\d{1,3}|[a-zA-Z]|[ivxl]{2,4}|[IVXL]{2,4})\))+)")
GROUP = re.compile(r"\(([^)]+)\)")


def _level(token, stack):
    """Outline level of one marker: (a) 0, (1) 1, (i) 2, (A) 3, (I) 4."""
    if token.isdigit():
        return 1
    if len(token) > 1:
        return 2 if token.islower() else 4
    if token.islower():
        return 2 if token in "ivxl" and stack and stack[-1][0] >= 1 else 0
    return 3


def pinpoint_for(text, quote):
    """The subsection path of the paragraph holding a quote, parents included."""
    found = list(re.finditer(r"[a-z0-9]+", text.lower()))
    want = re.findall(r"[a-z0-9]+", quote.lower())
    seq = [m.group(0) for m in found]
    start = next((found[i].start() for i in range(len(seq) - len(want) + 1) if want and seq[i:i + len(want)] == want), None)
    if start is None:
        return ""
    stack = []
    for m in MARKER.finditer(text):
        if m.start() > start:
            break
        for token in GROUP.findall(m.group(1)):
            level = _level(token, stack)
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, token))
    return "".join(f"({t})" for _, t in stack)
