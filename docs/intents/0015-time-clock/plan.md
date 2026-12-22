# Plan: a time clock that worker and employer can both prove

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `python/axl/clock.py` | new: `Clock`, `Mine`, `add_clock_tools`, `signed`, `verify_form`, `verify_series`, `verify_sheet`, `sheet_changes`, the command |
| `python/axl/__main__.py` | the command `axl clock` |
| `python/tests/test_clock.py` | new tests |
| `python/examples/scenarios.py` | scenario 39 |
| `docs/clock.md`, `klok.md`, `pointeuse.md`, the site, README, CHANGELOG, wiki source | text |

## Steps

1. The registration and its checks, the series, the clock, the tools, with tests.
2. The scenario and the measurements.
3. A review by someone who did not write it, repairs, and a second review of the repairs.
4. Take out the checks one at a time and see whether a test notices.
5. Guides, site, changelog. Run every command of CLAUDE.md.

## What the reviews found

The first review reproduced 24 faults in the first version, 6 of them high. The worst: the employer could
leave out a Tuesday, number the rest again and sign it, and the check passed, because the worker's
signature did not name the registration before it. Now it does. A manager now signs each decision with a
key of their own. A stale or misplaced entry no longer passes the recount of a sheet, and one worker can
no longer make the sheet or the list of requests fail for everyone.

The second review, of the repairs, found no way left to forge, change or take out a punch. It found seven
smaller points, two of them medium: too many flags for one message, and a yes to a request that was
already replaced. All are repaired with a test, or written down as a limit in the guide.

## Risks

- A phone that missed an answer cannot sign the next punch before it asked for it. The refusal says so.
- The hours of a person are personal data. The book holds staff numbers and keys, payroll sees minutes,
  and a book per year can be deleted when its term is over.
- A claim about the law. The guide gives the date on which the sources were read.

## Proof

- `python -m pytest -q tests/test_clock.py`: 116 passed. The whole suite: 1,312 passed, 35 skipped, none failed.
- 183 checks, or parts of one, were taken out one at a time. A test failed 179 times. Two of the other four
  are type checks whose case ends in the same refusal further on, and two are second locks: the clock
  checking its own form, and a caller without a key, which the host refuses earlier.
- 4,400 registrations load in about 2 seconds here (a measurement, no promise).
- `test_a_day_taken_out_of_the_middle_shows_without_the_workers_copy` and
  `test_a_late_yes_to_a_request_that_was_replaced_shows` fail when the check of `last` is taken out, and the
  second one also when only the rule about the day is.
- Not done: a real terminal, a phone, a real payroll program, the C core, a legal assessment.
