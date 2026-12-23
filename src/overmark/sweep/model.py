"""The share-safe sweep's rules, the ``sweep`` block of ``config.json``, and how a run reads.

Pure Python, no Qt and no Win32, so all of it is unit-tested. A rule either minimises every open
window of a program (its file name, ``*`` and ``?`` allowed) whose title fits a pattern, or hides
the desktop icons. The sweep runs its rules in order; each ends done, skipped or failed with a
reason, and a failed rule does not stop the ones after it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import PureWindowsPath
from typing import Any

from overmark.scenes.outcome import DONE, FAILED, FINAL, SKIPPED
from overmark.workspaces.model import ANY_TITLE

log = logging.getLogger(__name__)

MINIMIZE = "minimize"
HIDE_DESKTOP_ICONS = "hide_desktop_icons"
ACTIONS = (MINIMIZE, HIDE_DESKTOP_ICONS)
MAX_RULES = 20
MAX_TEXT_CHARS = 260  # a program or title pattern, not a free text


class SweepError(ValueError):
    """A rule list that is refused; the message is shown as it is."""


@dataclass(frozen=True)
class Rule:
    action: str
    program: str = ""  # MINIMIZE only
    title: str = ANY_TITLE  # MINIMIZE only


def default_rules() -> list[Rule]:
    """Mail and chat out of sight, and the desktop's files with them."""
    return [
        *(
            Rule(MINIMIZE, program)
            for program in ("outlook.exe", "olk.exe", "ms-teams.exe", "slack.exe")
        ),
        Rule(HIDE_DESKTOP_ICONS),
    ]


@dataclass
class SweepOptions:
    # Run the rules each time a recording starts, before its first frame.
    before_recording: bool = False
    rules: list[Rule] = field(default_factory=default_rules)


@dataclass(frozen=True)
class RuleOutcome:
    label: str
    status: str
    reason: str = ""


# ----- checks ------------------------------------------------------------------------------


def _text(raw: dict[str, Any], key: str, what: str, default: str | None) -> str:
    value = raw.get(key, default)
    if not isinstance(value, str) or not value.strip():
        raise SweepError(f"{what} needs {key}")
    if len(value.strip()) > MAX_TEXT_CHARS:
        raise SweepError(f"{what}: {key} has at most {MAX_TEXT_CHARS} characters")
    return value.strip()


def rule_from(raw: Any, number: int) -> Rule:
    what = f"Sweep rule {number}"
    if not isinstance(raw, dict):
        raise SweepError(f"{what} is not an object")
    action = raw.get("action")
    if action not in ACTIONS:
        raise SweepError(f"{what}: action must be one of {', '.join(ACTIONS)}")
    if action == HIDE_DESKTOP_ICONS:
        return Rule(action)
    program = _text(raw, "program", what, None)
    if PureWindowsPath(program).name != program:
        raise SweepError(f"{what}: give the program's file name (notepad.exe), not a path")
    return Rule(action, program, _text(raw, "title", what, ANY_TITLE))


def rules_from(raw: Any) -> list[Rule]:
    """The rules ``raw`` (the block's ``rules`` list) holds, or ``SweepError``."""
    if not isinstance(raw, list):
        raise SweepError("the sweep rules must be a list")
    if len(raw) > MAX_RULES:
        raise SweepError(f"At most {MAX_RULES} sweep rules")
    return [rule_from(item, n) for n, item in enumerate(raw, 1)]


def rule_to_dict(rule: Rule) -> dict[str, Any]:
    if rule.action == HIDE_DESKTOP_ICONS:
        return {"action": rule.action}
    return {"action": rule.action, "program": rule.program, "title": rule.title}


def options_from_dict(raw: Any) -> SweepOptions:
    """Build options from the parsed ``sweep`` block; a bad value is logged and takes its
    default, so a hand edit never stops the app from starting."""
    base = SweepOptions()
    if not isinstance(raw, dict):
        return base
    before = raw.get("before_recording", base.before_recording)
    if not isinstance(before, bool):
        log.warning("⚠️ config: sweep.before_recording=%r is not true or false; off", before)
        before = base.before_recording
    rules = base.rules
    if "rules" in raw:
        try:
            rules = rules_from(raw["rules"])
        except SweepError as exc:
            log.warning("⚠️ config: sweep.rules invalid (%s); using the default rules", exc)
    return SweepOptions(before_recording=before, rules=rules)


def options_to_dict(options: SweepOptions) -> dict[str, Any]:
    return {
        "before_recording": options.before_recording,
        "rules": [rule_to_dict(rule) for rule in options.rules],
    }


# ----- running -----------------------------------------------------------------------------


def rule_label(rule: Rule) -> str:
    """A rule as the page, the API and a notice name it."""
    if rule.action == HIDE_DESKTOP_ICONS:
        return "Hide the desktop icons"
    title = "" if rule.title == ANY_TITLE else f' ("{rule.title}")'
    return f"Minimise {rule.program}{title}"


def minimize_outcome(rule: Rule, minimised: int, problems: list[str]) -> RuleOutcome:
    """A minimise rule's outcome from how many windows went down and why others did not."""
    label = rule_label(rule)
    done = f"minimised {minimised} window{'s' if minimised != 1 else ''}" if minimised else ""
    if problems:
        return RuleOutcome(label, FAILED, "; ".join([*([done] if done else []), *problems]))
    if minimised:
        return RuleOutcome(label, DONE, done)
    return RuleOutcome(label, SKIPPED, f"no open window of {rule.program}")


def headline(outcomes: list[RuleOutcome]) -> str:
    """A run as one notice: the counts, then each failed rule and its reason."""
    if not outcomes:
        return "Share-safe sweep: there are no rules; add some in Settings."
    counts = {status: sum(o.status == status for o in outcomes) for status in FINAL}
    parts = [f"{counts[status]} {status}" for status in FINAL if counts[status]]
    failures = [f"{o.label}: {o.reason}" for o in outcomes if o.status == FAILED]
    return "Share-safe sweep: " + ", ".join(parts) + "".join(f". {f}" for f in failures) + "."


def outcomes_to_dict(outcomes: list[RuleOutcome]) -> list[dict[str, str]]:
    return [{"rule": o.label, "status": o.status, "reason": o.reason} for o in outcomes]


def overall(outcomes: list[RuleOutcome]) -> tuple[str, str]:
    """A run as a scene step sees it: failed when a rule failed, skipped when nothing was there
    to sweep, done otherwise; the reason names the failed rules or summarises the run."""
    if not outcomes:
        return SKIPPED, "the sweep has no rules"
    failed = [f"{o.label}: {o.reason}" for o in outcomes if o.status == FAILED]
    if failed:
        return FAILED, "; ".join(failed)
    done = sum(o.status == DONE for o in outcomes)
    if not done:
        return SKIPPED, "nothing to sweep"
    return DONE, f"{done} of {len(outcomes)} rule{'s' if len(outcomes) != 1 else ''} acted"
