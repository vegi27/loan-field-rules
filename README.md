# loan-field-rules

Checks loan terms in a CSV file against a fixed set of field rules, and flags the rows that need review.

Every row is loaded, even if it breaks a rule. The output keeps your original columns and adds two:

| Column | Meaning |
| --- | --- |
| `flag` | `1` if the row breaks any rule, `0` if it breaks none |
| `reasons` | Each broken rule, with the rule number, field and problem. Blank when `flag` is `0` |

The checks are built with [Pydantic](https://docs.pydantic.dev/).

## Setup

Requires Python 3.10 or later (tested on 3.15).

```sh
git clone https://github.com/vegi27/loan-field-rules.git
cd loan-field-rules
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Windows, activate the environment with `.venv\Scripts\activate`.

## Usage

```sh
python loan_terms.py input.csv output.csv
```

Both arguments are optional:

| Argument | Default |
| --- | --- |
| Input file | `Hand-Checked Loan Terms Answer Key (20 Agreements).csv`, next to the script |
| Output file | `loan_terms_reviewed.csv`, next to the script |

The answer key is not included in this repository, so pass your own input file unless you have a copy. An existing output file is overwritten.

### Example

Given this `input.csv` (made-up data):

```csv
agreement_id,borrower_name,commitment_amount,maturity_date,margin_type,flat_margin_bps,pricing_grid,max_leverage_ratio,min_interest_coverage_ratio
EX-001,Example Foods Inc.,50000000,2027-06-30,flat,225,,3.50,3.00
EX-002,Example Freight LLC,80000000,2027-09-15,grid,,"[{""leverage_threshold"": 2.00, ""margin_bps"": 150}, {""leverage_threshold"": 99.00, ""margin_bps"": 175}]",,
EX-003,Example Energy LLC,0,06/30/2027,flat,,,4.00,2.50
```

the script prints:

```text
EX-001 0
EX-002 0
EX-003 1 Rule 2 - commitment_amount: Input should be greater than 0 (found '0'); Rule 3 - maturity_date: must be a date in yyyy-mm-dd format (found '06/30/2027'); Rule 5 - flat_margin_bps: cannot be null when margin_type is flat (found '')
Loaded 3 rows, flagged 1
Wrote output.csv
```

It also writes `output.csv`, with the same rows plus `flag` and `reasons`. Multiple reasons are separated by `; `.

## Input format

The input is a UTF-8 CSV file with a header row. An empty cell counts as null.

| Column | Type | Can be null? |
| --- | --- | --- |
| `borrower_name` | Text | No |
| `commitment_amount` | Number | No |
| `maturity_date` | Date, `yyyy-mm-dd` | No |
| `margin_type` | `flat` or `grid` | No |
| `flat_margin_bps` | Number | Only when `margin_type` is `grid` |
| `pricing_grid` | JSON list | Only when `margin_type` is `flat` |
| `max_leverage_ratio` | Number | Yes |
| `min_interest_coverage_ratio` | Number | Yes |

All eight columns must be present. If one is missing, every row is flagged.

Any other columns, such as `agreement_id`, `checked_by` and `checked_date`, are copied to the output without being checked. `agreement_id` is also used to label rows in the printed summary.

## Rules

| Rule | Field | Requirement |
| --- | --- | --- |
| 1 | `borrower_name` | At least 1 character after trimming spaces |
| 2 | `commitment_amount` | A number greater than 0 |
| 3 | `maturity_date` | A valid date in `yyyy-mm-dd` format |
| 4 | `margin_type` | Exactly `flat` or `grid`, in lowercase |
| 5 | `flat_margin_bps` | Greater than 0 when `margin_type` is `flat`; null when it is `grid` |
| 6 | `pricing_grid` | A valid pricing grid when `margin_type` is `grid`; null when it is `flat` |
| 7 | `max_leverage_ratio`, `min_interest_coverage_ratio` | A number or null |

If `margin_type` is itself invalid, the row is flagged under rule 4, and the checks in rules 5 and 6 that depend on it are skipped.

### Pricing grid

A pricing grid is a JSON list of at least two rows. Each row needs a `leverage_threshold` and a `margin_bps`, and the last row's `leverage_threshold` must be `99.00`:

```json
[
  {"leverage_threshold": 2.00, "margin_bps": 150},
  {"leverage_threshold": 3.00, "margin_bps": 175},
  {"leverage_threshold": 99.00, "margin_bps": 200}
]
```

### What is not checked

- Whether grid thresholds increase from row to row
- Whether grid margins or the two ratios are positive
- Whether `agreement_id` is present or unique
- Whether the maturity date is in the past

## Use from Python

```python
from pathlib import Path

from loan_terms import review_csv, write_review

rows = review_csv(Path("input.csv"))

for row in rows:
    if row.flag:
        print(row.source["agreement_id"], row.reasons)
    else:
        print(row.terms.borrower_name, row.terms.commitment_amount)

write_review(rows, Path("output.csv"))
```

Each `ReviewedRow` has:

| Attribute | Contents |
| --- | --- |
| `source` | The original CSV row, as text |
| `terms` | A `LoanTerms` object with typed values, or `None` if the row is flagged |
| `flag` | `1` or `0` |
| `reasons` | A list of messages, empty if the row passes |

To check a single record, pass a dictionary of text values to `review_row`.

## Files

| File | Purpose |
| --- | --- |
| `loan_terms.py` | The rules, the CSV reader and writer, and the command-line script |
| `requirements.txt` | Pinned dependencies |
| `main.py` | Placeholder from the initial project setup; not used |

## Data privacy

Loan files can contain confidential borrower information. Keep input and output CSV files out of version control, and check `git status` before committing.
