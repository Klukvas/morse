"""Read a check worker's report. The accepted format is stated in report-format.md.

Two kinds of rejection exist. ValueError means the check failed or its evidence is missing.
Unreadable means the worker reported no failure but the text breaks the format, so there is
nothing to fix in the candidate and only this check has to run again.
"""

import re

DIMENSIONS = ("SYSTEM", "INTERACTION", "ACCESSIBILITY", "SLOP", "VISUAL")
FIELDS = (
    "VERDICT",
    "EVIDENCE",
    "UI",
    "BASELINE",
    "EXCEPTIONS",
    "COMPARISON",
    *DIMENSIONS,
)
MARKUP = " \t*_`"
BLOCKING = re.compile(r"\[(?:CRITICAL|HIGH|BLOCKER)\]", re.IGNORECASE)
# Quoted, listed and indented verdicts count against a PASS but never as one.
VERDICT_LINE = re.compile(
    r"^(?P<lead>[ \t>*_#`-]*)VERDICT[*_`]*[ \t]*:(?P<value>.*)$", re.IGNORECASE
)
PLAIN_VERDICT = re.compile(r"^VERDICT:[ \t]*(.*)$", re.MULTILINE | re.IGNORECASE)
BAD_VERDICT = re.compile(
    r"\b(?:FAIL(?:S|ED|ING|URE)?|NOT|CANNOT|BLOCKED|PARTIAL|INCOMPLETE|INCONCLUSIVE"
    r"|UNVERIFIED|UNCLEAR)\b",
    re.IGNORECASE,
)
NAMED_VERDICT = re.compile(r"\bverdict\b[^:\n]*:(?!\W*PASS\b)", re.IGNORECASE)
SHOUTED_FAIL = re.compile(r"\b(?:FAIL|FAILED|BLOCKED|UNVERIFIED)\b")
SPLIT_FAIL = re.compile(r"\b(?:VERDICT|RESULT)\b\W{0,8}FAIL", re.IGNORECASE)
FIELD_LINE = re.compile(r"^[ \t*_#`]*(?:" + "|".join(FIELDS) + r")[*_`]*[ \t]*:")
# Text below an empty label belongs to another section once one of these starts.
FINDINGS_LINE = re.compile(
    r"^[ \t*_#]*(?:findings|issues|nits|notes|gaps|remaining|summary|conclusion"
    r"|limitations|coverage|not verified|unverified)\b",
    re.IGNORECASE,
)
TITLE_LINE = re.compile(r"^[ \t]*(?:#|-{3,}|[*_]*[A-Za-z0-9]+(?: [A-Za-z0-9]+){0,2}[*_]*:)")
PLACEHOLDER = re.compile(
    r"(?:none|nil|n/?a|not applicable|tbd|todo|pending|see (?:above|below)|<(?!https?:)[^>]*>)?\W*",
    re.IGNORECASE,
)
SEE_BELOW = re.compile(r"see below\W*", re.IGNORECASE)
# Text below a label counts only if it names something concrete: a number, a path or a command.
CONCRETE = re.compile(r"\d|`[^`]+`|\w[./]\w")
NOT_DONE = re.compile(
    r"\bnot (?:run|reviewed|checked|tested|verified|compared|captured|available|possible|executed"
    r"|inspected|performed|done|covered)\b"
    r"|\b(?:could not|cannot|did not|unable|never|nothing(?! failed))\b|n't\b"
    r"|(?<!\d )\bskipped\b|(?<!\b0 )(?<!nothing )\bfailed\b"
    r"|\bno (?:evidence|tests?|checks?|commands?|comparison|review)\b",
    re.IGNORECASE,
)
OPENING = 80
LOCATION = re.compile(r"\w[./]\w|:\d")
SCREEN = r"(?:screen|page|view|route|template|form|modal|dialog|component)s?"
NO_EARLIER_SCREEN = re.compile(
    rf"\b{SCREEN}\b.{{0,120}}\b(?:did not|didn't) exist\b"
    rf"|\bno (?:earlier|previous|prior) (?:version|{SCREEN})(?: exist(?:s|ed))?[ ]*(?:[.,;)]|$)",
    re.IGNORECASE,
)
# Any of these may mean that an earlier screen exists and was only not captured.
EARLIER_SCREEN = re.compile(
    r"\b(?:already|existing|(?<!version )existed|not applicable|could not|cannot|unable|captured?"
    r"|screenshots?|images?|builds?|locally|available|servers?|fail\w*|start\w*)\b|couldn't",
    re.IGNORECASE,
)


class Unreadable(ValueError):
    """The worker reported no failure, but the report breaks the format."""


def lines_of(text):
    # splitlines would also split at characters such as a form feed and hide the rest.
    return text.replace("\r\n", "\n").split("\n")


def labelled(lines, label):
    """Yield the index and the remaining text of each line that starts with the label."""
    pattern = re.compile(rf"^[ \t*_#`]*{label}[*_`]*[ \t]*:(.*)$")
    for index, line in enumerate(lines):
        match = pattern.match(line)
        if match:
            yield index, match.group(1).strip(MARKUP)


def values(text, label):
    return [value for _, value in labelled(lines_of(text), label)]


def text_below(lines, is_strict):
    block = []
    for line in lines:
        if FIELD_LINE.match(line) or FINDINGS_LINE.match(line):
            break
        if is_strict and TITLE_LINE.match(line):
            break
        block.append(line.strip(MARKUP + "-"))
    return " ".join(line for line in block if line)


def has_content(text, label, minimum, is_strict=False):
    """True if a label has real text on its line or, when that is empty, right below it."""
    lines = lines_of(text)
    for index, value in labelled(lines, label):
        content = value
        if not value or SEE_BELOW.fullmatch(value):
            content = text_below(lines[index + 1 :], is_strict)
            if NOT_DONE.search(content[:OPENING]):
                continue
            if not value and not CONCRETE.search(content):
                continue
            if is_strict and not LOCATION.search(content):
                continue
        if len(content) >= minimum and not PLACEHOLDER.fullmatch(content):
            return True
    return False


def verdicts(text):
    """Return (value, is_quoted) for every verdict line. An empty one takes the next line."""
    lines = lines_of(text)
    found = []
    for index, line in enumerate(lines):
        match = VERDICT_LINE.match(line)
        if not match:
            continue
        value = match["value"].strip(MARKUP + ".")
        if not value:
            below = (item for item in lines[index + 1 : index + 5] if item.strip())
            value = next(below, "").strip(MARKUP + ".")
        found.append((value.upper(), bool(re.search(r"[>-]|\t| {4}", match["lead"]))))
    return found


def has_other_outcome(text):
    """True if any line besides VERDICT: PASS states or hints at a failure."""
    for line in lines_of(text):
        match = VERDICT_LINE.match(line)
        value = match["value"].strip(MARKUP + ".").upper() if match else None
        if value == "" or (value and value.startswith("PASS") and not BAD_VERDICT.search(value)):
            continue
        is_about_verdict = re.search(r"\bverdict\b", line, re.IGNORECASE)
        if "VERDICT" in line or (
            is_about_verdict and (BAD_VERDICT.search(line) or NAMED_VERDICT.search(line))
        ):
            return True
    return bool(SPLIT_FAIL.search(text) or SHOUTED_FAIL.search(text))


def require_pass(text):
    if BLOCKING.search(text):
        raise ValueError("unresolved blocking finding")
    found = verdicts(text)
    words = {word for word, _ in found}
    if any(word.startswith("FAIL") for word in words):
        raise ValueError("failing or conflicting verdict")
    # One plain PASS may mention an older result in passing. Any other layout may not.
    plain = [value.strip().upper() for value in PLAIN_VERDICT.findall(text)]
    is_plain = plain == ["PASS"] and len(found) == 1
    if not is_plain and has_other_outcome(text):
        raise ValueError("failing or conflicting verdict")
    if any(word and not word.startswith("PASS") for word in words):
        raise ValueError("verdict is neither PASS nor FAIL")
    if words != {"PASS"} or all(is_quoted for _, is_quoted in found):
        raise Unreadable("no clear line VERDICT: PASS or VERDICT: FAIL")


def require_evidence(text):
    if not has_content(text, "EVIDENCE", 2):
        raise Unreadable("no text on or below the EVIDENCE: line")


def is_new_screen(text):
    """Only NEW, optionally followed by a sentence that says no earlier screen existed."""
    found = values(text, "BASELINE")
    for value in found:
        word, _, reason = value.partition(".")
        if word.strip(MARKUP) != "NEW":
            return False
        if reason.strip() and (
            not NO_EARLIER_SCREEN.search(reason) or EARLIER_SCREEN.search(reason)
        ):
            return False
    return bool(found)


def require_no_failed_dimension(text):
    lines = lines_of(text)
    # As with the verdict, only one plain line per dimension may stand beside another FAIL.
    is_plain = all(lines.count(label + ": PASS") == 1 for label in DIMENSIONS)
    if not is_plain and SHOUTED_FAIL.search(text):
        raise ValueError("failing or unclear design dimensions")
    for label in DIMENSIONS:
        name = re.compile(rf"\b{label}\b")
        # A title in any case, as in "- Visual: FAILED" or "| Visual | FAIL |".
        title = re.compile(
            rf"\b(?i:{label})\b[^A-Za-z]{{1,12}}(?:FAIL|FAILED|NOT|BLOCKED|UNVERIFIED)\b"
        )
        split = re.compile(rf"\b{label}\b[*_`]*[ \t]*:[\s*_`]*FAIL")
        if (
            any(name.search(line) and SHOUTED_FAIL.search(line) for line in lines)
            or any(title.search(line) for line in lines)
            or split.search(text)
        ):
            raise ValueError("failing design dimension: " + label)


def require_design_text(text, is_flagged):
    for label in DIMENSIONS:
        if set(values(text, label)) != {"PASS"}:
            raise Unreadable(f"no line that is exactly {label}: PASS or {label}: FAIL")
    if is_flagged and not has_content(text, "EXCEPTIONS", 11, is_strict=True):
        raise Unreadable(
            "scanner findings without a reason on or below the EXCEPTIONS: line"
        )
    if not has_content(text, "COMPARISON", 9):
        raise Unreadable("no text on or below the COMPARISON: line")
