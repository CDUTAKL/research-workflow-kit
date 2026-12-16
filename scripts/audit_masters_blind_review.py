"""Validate the structure and evidence traceability of a local mock master's review scorecard."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


CRITERIA = {
    "BR-01": ("Topic significance and problem definition", 5),
    "BR-02": ("Research questions, scope, and title alignment", 5),
    "BR-03": ("Literature review and gap positioning", 5),
    "BR-04": ("Foundation and professional knowledge", 5),
    "BR-05": ("Research method and design suitability", 10),
    "BR-06": ("Reproducibility and methodological rigor", 5),
    "BR-07": ("Workload and problem-solving capability", 10),
    "BR-08": ("Results and evidence sufficiency", 10),
    "BR-09": ("Statistical interpretation, limitations, and conclusion boundaries", 10),
    "BR-10": ("Contribution and innovation", 10),
    "BR-11": ("Professional/practical value", 5),
    "BR-12": ("Structure, communication, and scholarly norms", 10),
}
PLACEHOLDERS = {"", "tbd", "n/a", "na", "not assessed", "not available"}


def markdown_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def parse_score_table(text: str) -> tuple[dict[str, dict[str, str]], list[str]]:
    lines = text.splitlines()
    header_index = next(
        (i for i, line in enumerate(lines) if "Criterion ID" in line and "Evidence anchor reviewed" in line),
        None,
    )
    if header_index is None:
        return {}, ["score table header is missing"]
    headers = markdown_cells(lines[header_index])
    required = [
        "Criterion ID", "Criterion", "Maximum", "Score", "Manuscript location",
        "Evidence anchor reviewed", "Rationale for score",
    ]
    if headers != required:
        return {}, ["score table headers do not match the required schema"]
    rows: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    for line in lines[header_index + 1 :]:
        if not line.lstrip().startswith("|"):
            if rows:
                break
            continue
        cells = markdown_cells(line)
        if len(cells) != len(required) or not re.fullmatch(r"BR-\d{2}", cells[0]):
            if cells and cells[0].lower().startswith("criterion id"):
                continue
            if len(cells) == len(required) and all(set(c) <= {"-", ":"} for c in cells):
                continue
            continue
        criterion_id = cells[0]
        if criterion_id in rows:
            errors.append(f"{criterion_id}: duplicate criterion row")
            continue
        rows[criterion_id] = dict(zip(required, cells))
    return rows, errors


def validate_scorecard(path: Path, template_check: bool = False) -> tuple[list[str], list[str], float | None]:
    text = path.read_text(encoding="utf-8-sig")
    errors: list[str] = []
    warnings: list[str] = []
    if "Unofficial simulation only" not in text or "does not convert its simulated score" not in text:
        errors.append("official/non-official boundary disclaimer is missing")
    rows, table_errors = parse_score_table(text)
    errors.extend(table_errors)
    if set(rows) != set(CRITERIA):
        missing = sorted(set(CRITERIA) - set(rows))
        extra = sorted(set(rows) - set(CRITERIA))
        if missing:
            errors.append("missing criterion rows: " + ", ".join(missing))
        if extra:
            errors.append("unknown criterion rows: " + ", ".join(extra))

    total = 0.0
    incomplete: list[str] = []
    for criterion_id, (expected_name, maximum) in CRITERIA.items():
        row = rows.get(criterion_id)
        if row is None:
            continue
        if row["Criterion"] != expected_name:
            errors.append(f"{criterion_id}: criterion label does not match rubric")
        try:
            declared_max = int(row["Maximum"])
        except ValueError:
            errors.append(f"{criterion_id}: maximum is not an integer")
            continue
        if declared_max != maximum:
            errors.append(f"{criterion_id}: maximum must be {maximum}")
        if template_check:
            continue
        score_text = row["Score"].strip()
        try:
            score = float(score_text)
        except ValueError:
            incomplete.append(f"{criterion_id}: score is not assigned")
            continue
        if score < 0 or score > maximum:
            errors.append(f"{criterion_id}: score must be between 0 and {maximum}")
        total += score
        for field in ("Manuscript location", "Evidence anchor reviewed", "Rationale for score"):
            if row[field].strip().lower() in PLACEHOLDERS:
                incomplete.append(f"{criterion_id}: missing {field.lower()}")

    if template_check:
        return errors, warnings, None
    if incomplete:
        warnings.extend(incomplete)
        warnings.append("overall score withheld until every criterion has a score, locator, evidence anchor, and rationale")
        return errors, warnings, None
    return errors, warnings, round(total, 2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scorecard", type=Path, help="Path to blind-review-scorecard.md")
    parser.add_argument("--template-check", action="store_true", help="Check template structure without requiring scores")
    args = parser.parse_args()
    if not args.scorecard.is_file():
        print(f"ERROR: scorecard not found: {args.scorecard}", file=sys.stderr)
        return 2
    errors, warnings, total = validate_scorecard(args.scorecard, args.template_check)
    for error in errors:
        print(f"ERROR: {error}")
    for warning in warnings:
        print(f"INCOMPLETE: {warning}")
    if total is not None:
        print(f"Unofficial simulated score: {total:.2f}/100")
    if args.template_check and not errors:
        print("Scorecard template: PASS (100-point rubric and disclaimer verified)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
