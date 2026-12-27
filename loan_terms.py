"""Check loan terms against the field rules and flag rows that need review.

Every row is loaded. flag is 1 if the row breaks any rule and 0 if it breaks
none; reasons lists each broken rule.

Usage: python loan_terms.py [input.csv] [output.csv]
"""

import csv
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    Field,
    FiniteFloat,
    StringConstraints,
    ValidationError,
    ValidationInfo,
    computed_field,
    field_validator,
)

ANSWER_KEY = Path(__file__).with_name(
    "Hand-Checked Loan Terms Answer Key (20 Agreements).csv"
)
REVIEW_OUTPUT = Path(__file__).with_name("loan_terms_reviewed.csv")
FINAL_LEVERAGE_THRESHOLD = 99.00

# Rule numbers as listed in the field rules.
RULE_NUMBERS = {
    "borrower_name": 1,
    "commitment_amount": 2,
    "maturity_date": 3,
    "margin_type": 4,
    "flat_margin_bps": 5,
    "pricing_grid": 6,
    "max_leverage_ratio": 7,
    "min_interest_coverage_ratio": 7,
}

PositiveFloat = Annotated[FiniteFloat, Field(gt=0)]


def blank_to_none(value: Any) -> Any:
    """CSV has no null, so an empty cell means null."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


def check_null_for_margin_type(
    value: Any, info: ValidationInfo, required_when: str
) -> None:
    """Require a value for one margin_type and null for the other."""
    margin_type = info.data.get("margin_type")
    if margin_type is None:
        return  # margin_type is itself invalid and is reported under rule 4
    if margin_type == required_when and value is None:
        raise ValueError(f"cannot be null when margin_type is {margin_type}")
    if margin_type != required_when and value is not None:
        raise ValueError(f"must be null when margin_type is {margin_type}")


class PricingGridRow(BaseModel):
    leverage_threshold: FiniteFloat
    margin_bps: FiniteFloat


class LoanTerms(BaseModel):
    # Nullable fields have no default: the value may be null, but the field
    # itself must be present, so a missing or renamed column is an error.
    # margin_type must stay above flat_margin_bps and pricing_grid, because
    # their validators read it.
    borrower_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1)
    ]
    commitment_amount: PositiveFloat
    maturity_date: date
    margin_type: Literal["flat", "grid"]
    flat_margin_bps: PositiveFloat | None
    pricing_grid: Annotated[list[PricingGridRow], Field(min_length=2)] | None
    max_leverage_ratio: FiniteFloat | None
    min_interest_coverage_ratio: FiniteFloat | None

    @field_validator(
        "max_leverage_ratio", "min_interest_coverage_ratio", mode="before"
    )
    @classmethod
    def prepare_ratio(cls, value: Any) -> Any:
        return blank_to_none(value)

    @field_validator("flat_margin_bps", mode="before")
    @classmethod
    def prepare_flat_margin(cls, value: Any, info: ValidationInfo) -> Any:
        value = blank_to_none(value)
        check_null_for_margin_type(value, info, required_when="flat")
        return value

    @field_validator("maturity_date", mode="before")
    @classmethod
    def require_iso_format(cls, value: Any) -> Any:
        """Pydantic alone would also accept timestamps and datetimes."""
        if type(value) is date:
            return value
        if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            return value
        raise ValueError("must be a date in yyyy-mm-dd format")

    @field_validator("pricing_grid", mode="before")
    @classmethod
    def prepare_grid(cls, value: Any, info: ValidationInfo) -> Any:
        value = blank_to_none(value)
        check_null_for_margin_type(value, info, required_when="grid")
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError as exc:
                raise ValueError(f"must be valid JSON: {exc}") from exc
            check_null_for_margin_type(value, info, required_when="grid")
        return value

    @field_validator("pricing_grid")
    @classmethod
    def check_last_threshold(
        cls, grid: list[PricingGridRow] | None
    ) -> list[PricingGridRow] | None:
        if grid and grid[-1].leverage_threshold != FINAL_LEVERAGE_THRESHOLD:
            raise ValueError("last row must have leverage_threshold 99.00")
        return grid


class ReviewedRow(BaseModel):
    source: dict[str, str | None]  # the row exactly as it appears in the CSV
    terms: LoanTerms | None  # the typed values, or None if any rule is broken
    reasons: list[str]

    @computed_field
    @property
    def flag(self) -> Literal[0, 1]:
        return 1 if self.reasons else 0


def describe_errors(exc: ValidationError) -> list[str]:
    reasons = []
    for error in exc.errors():
        field, *inner = error["loc"]
        where = str(field)
        for part in inner:
            where += f" row {part + 1}" if isinstance(part, int) else f" {part}"
        message = error["msg"].removeprefix("Value error, ")
        reason = f"Rule {RULE_NUMBERS[field]} - {where}: {message}"
        if error["type"] != "missing" and not isinstance(error["input"], (dict, list)):
            reason += f" (found {error['input']!r})"
        reasons.append(reason)
    return reasons


def review_row(row: dict[str, str | None]) -> ReviewedRow:
    try:
        return ReviewedRow(source=row, terms=LoanTerms.model_validate(row), reasons=[])
    except ValidationError as exc:
        return ReviewedRow(source=row, terms=None, reasons=describe_errors(exc))


def review_csv(path: Path = ANSWER_KEY) -> list[ReviewedRow]:
    """Load and check every row. Rule violations are flagged, never raised."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [review_row(row) for row in csv.DictReader(f)]


def write_review(rows: list[ReviewedRow], path: Path = REVIEW_OUTPUT) -> None:
    """Write the original columns plus flag and reasons."""
    columns = [*rows[0].source, "flag", "reasons"] if rows else ["flag", "reasons"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {**row.source, "flag": row.flag, "reasons": "; ".join(row.reasons)}
            )


if __name__ == "__main__":
    input_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ANSWER_KEY
    output_path = Path(sys.argv[2]) if len(sys.argv) > 2 else REVIEW_OUTPUT
    rows = review_csv(input_path)
    write_review(rows, output_path)
    for row in rows:
        print(row.source.get("agreement_id"), row.flag, "; ".join(row.reasons))
    print(f"Loaded {len(rows)} rows, flagged {sum(r.flag for r in rows)}")
    print(f"Wrote {output_path}")
