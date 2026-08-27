"""Frozen self-test for the sdamgia client.

Fetch a small set of known-good problems and assert the invariants. Run
before any big crawl; a future sdamgia HTML change breaks this loudly
instead of corrupting a bank silently.

    python -m sdamgia_client.selftest
"""

from __future__ import annotations

import sys

from .client import SdamgiaClient, SdamgiaError
from .models import ExamType, Subject

# (pid, expected_topic, must_share_scenario_with, topic_hint)
SELF_TEST_CASES = [
    ("408182", "1", None, ""),        # applied scenario, task 1
    ("408186", "2", "408182", ""),    # same scenario family as 408182
    ("408188", "3", "408182", ""),
    ("408193", "5", "408182", ""),    # task 5 of same family; contains a table
    ("348397", "6", None, ""),
    ("366578", "2", None, ""),
    ("137272", "2", None, "2"),       # MC; no "Тип N" marker — topic inherited
    ("314802", "19", None, ""),
]


def self_test(subject: Subject = Subject.MATH, exam_type: ExamType = ExamType.OGE) -> int:
    client = SdamgiaClient(rps=2.5)
    seen: dict[str, object] = {}
    failures = 0
    try:
        for pid, expected_topic, family_of, topic_hint in SELF_TEST_CASES:
            try:
                p = client.get_problem(pid, subject, exam_type, topic_hint=topic_hint)
            except SdamgiaError as e:
                failures += 1
                print(f"FAIL {pid}: {e}")
                continue
            checks: list[str] = []
            if p.topic != expected_topic:
                checks.append(f"topic={p.topic!r} (want {expected_topic!r})")
            if not p.condition:
                checks.append("condition empty")
            if not p.answer:
                checks.append("answer empty")
            if family_of:
                fam = seen.get(family_of)
                if fam is not None and fam.scenario != p.scenario:
                    checks.append("scenario NOT byte-identical to family member")
            if pid == "408193":  # table problem: must render structured rows
                if "|" not in p.condition:
                    checks.append("table not rendered (no '|')")
                if "Молоко" not in p.condition:
                    checks.append("table content missing")
            if p.condition_html and "get_file" in p.condition_html and not any(
                im.kind == "figure" for im in p.images
            ):
                checks.append("figure present in HTML but not captured")
            seen[pid] = p
            kinds = ",".join(im.kind for im in p.images[:4])
            if checks:
                failures += 1
                print(f"FAIL {pid}: {'; '.join(checks)}")
            else:
                print(f"ok   {pid}: topic={p.topic} ans={p.answer!r} "
                      f"cond={len(p.condition)}c imgs={len(p.images)}[{kinds}]")
    finally:
        client.close()
    passed = len(SELF_TEST_CASES) - failures
    print(f"\n{passed}/{len(SELF_TEST_CASES)} passed "
          f"({subject.value}-{exam_type.value})")
    return 1 if failures else 0


def main() -> int:
    return self_test()


if __name__ == "__main__":
    sys.exit(main())
