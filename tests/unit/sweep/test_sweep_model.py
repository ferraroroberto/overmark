"""The sweep's rule checks, the ``sweep`` block, and how a run reads."""

import pytest

from overmark.scenes.outcome import DONE, FAILED, SKIPPED
from overmark.sweep.model import (
    HIDE_DESKTOP_ICONS,
    MAX_RULES,
    MINIMIZE,
    Rule,
    RuleOutcome,
    SweepError,
    SweepOptions,
    default_rules,
    headline,
    minimize_outcome,
    options_from_dict,
    options_to_dict,
    overall,
    rule_label,
    rules_from,
)

MAIL = Rule(MINIMIZE, "mail.exe")


def test_the_block_round_trips() -> None:
    options = SweepOptions(True, [MAIL, Rule(MINIMIZE, "chat*.exe", "*private*")])
    assert options_from_dict(options_to_dict(options)) == options
    assert options_from_dict(None).rules == default_rules()


def test_a_hand_edited_bad_rule_list_keeps_the_app_starting_on_the_defaults() -> None:
    options = options_from_dict({"before_recording": "yes", "rules": [{"action": "close"}]})
    assert options == SweepOptions()


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ([{"action": "close"}], "action must be one of"),
        ([{"action": MINIMIZE}], "Sweep rule 1 needs program"),
        ([{"action": MINIMIZE, "program": r"C:\Apps\mail.exe"}], "file name"),
        ([{"action": MINIMIZE, "program": "mail.exe", "title": ""}], "needs title"),
        ([{"action": HIDE_DESKTOP_ICONS}] * (MAX_RULES + 1), "At most"),
        ("mail.exe", "must be a list"),
    ],
)
def test_a_bad_rule_is_refused_with_its_number(raw, message: str) -> None:
    with pytest.raises(SweepError, match=message):
        rules_from(raw)


def test_a_hide_rule_drops_the_fields_it_does_not_use() -> None:
    rules = rules_from([{"action": HIDE_DESKTOP_ICONS, "program": "x.exe"}])
    assert rules == [Rule(HIDE_DESKTOP_ICONS)]
    assert options_to_dict(SweepOptions(rules=rules))["rules"] == [{"action": HIDE_DESKTOP_ICONS}]


def test_rules_are_named_as_a_person_reads_them() -> None:
    assert rule_label(MAIL) == "Minimise mail.exe"
    assert rule_label(Rule(MINIMIZE, "chat.exe", "*private*")) == 'Minimise chat.exe ("*private*")'
    assert rule_label(Rule(HIDE_DESKTOP_ICONS)) == "Hide the desktop icons"


def test_a_minimise_outcome_counts_and_names_what_it_could_not_reach() -> None:
    assert minimize_outcome(MAIL, 2, []) == RuleOutcome(
        "Minimise mail.exe", DONE, "minimised 2 windows"
    )
    assert minimize_outcome(MAIL, 0, []).status == SKIPPED
    outcome = minimize_outcome(MAIL, 1, ['"Inbox" (mail.exe) is not responding'])
    assert outcome.status == FAILED
    assert outcome.reason == 'minimised 1 window; "Inbox" (mail.exe) is not responding'


def test_a_run_reads_as_counts_then_each_failure() -> None:
    outcomes = [
        RuleOutcome("Minimise mail.exe", DONE, "minimised 1 window"),
        RuleOutcome("Minimise chat.exe", FAILED, "it runs as administrator"),
        RuleOutcome("Hide the desktop icons", SKIPPED, "already hidden"),
    ]
    assert headline(outcomes) == (
        "Share-safe sweep: 1 done, 1 skipped, 1 failed. "
        "Minimise chat.exe: it runs as administrator."
    )
    assert overall(outcomes) == (FAILED, "Minimise chat.exe: it runs as administrator")
    assert headline([]) == "Share-safe sweep: there are no rules; add some in Settings."
    assert overall(outcomes[2:]) == (SKIPPED, "nothing to sweep")
