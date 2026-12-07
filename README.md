# retry-wait-check

Tell an agent whether one saved HTTP response says to wait, stop, or back off.

![Checks](https://github.com/bde-labs/retry-wait-check/actions/workflows/checks.yml/badge.svg) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen) ![MIT](https://img.shields.io/badge/license-MIT-blue)

## Quickstart

```sh
uvx --from git+https://github.com/bde-labs/retry-wait-check retry-wait-check samples/clean-wait.txt
pipx install git+https://github.com/bde-labs/retry-wait-check
python3 -B -m retry_wait_check samples/clean-wait.txt
```

The sample prints:

```text
verdict: wait
seconds: 120
note: none
meaning: unavailable
source: retry-after
strict: ok
lenient: ok
skew: none
stop-match: no
```

## What it checks

Save the received time on the first line, an empty line, then the HTTP status and headers. An optional body follows an empty line. Run `retry-wait-check FILE [--cap N] [--stop-code CODE]...`. The default cap is 3600 seconds; a larger wait is reported without recommending sleep. Stop codes match the JSON path `error.details.error_code` for status 429.

The 60-second clock-skew cutoff is this tool's rule, not an RFC 9110 rule: a gap of 60 seconds prints `skew: none`, while 61 seconds prints `skew: clock-skew`.

`--compare` uses a pinned instant and compares the strict reader with a standard library reimplementation of urllib3 2.0.7. The pinned compare numbers were measured on Python 3.12.3, and the same rows also matched on Python 3.9.25. The `# python X.Y.Z` line identifies the interpreter under test.

| index | value | strict | urllib3 |
| --- | --- | --- | --- |
| 1 | `120` | seconds:120 | seconds:120 |
| 2 | `0` | seconds:0 | seconds:0 |
| 3 | `0120` | seconds:120 | seconds:120 |
| 4 | SP `120` SP | seconds:120 | seconds:120 |
| 5 | `+120` | reason:delay-sign | unreadable |
| 6 | `-5` | reason:delay-sign | unreadable |
| 7 | `1.5` | reason:delay-fraction | unreadable |
| 8 | `1e3` | reason:delay-exponent | unreadable |
| 9 | empty | reason:delay-empty | unreadable |
| 10 | `120, 240` | reason:delay-list | unreadable |
| 11 | `1` + LF | reason:delay-newline | seconds:1 |
| 12 | twenty `9` | seconds:99999999999999999999 | seconds:99999999999999999999 |
| 13 | `3153600000` | seconds:3153600000 | seconds:3153600000 |
| 14 | `Sun, 31 Feb 2030 08:49:37 GMT` | reason:date-impossible | seconds:102242977 |
| 15 | `Mon, 06 Nov 1994 08:49:37 GMT` | reason:date-weekday | seconds:0 |
| 16 | `sun, 06 nov 1994 08:49:37 gmt` | reason:date-case | seconds:0 |
| 17 | `Sun, 06 Nov 1994 08:49:37 +0200` | reason:date-zone | seconds:0 |
| 18 | `Sun, 06 Nov 1994 08:49:37 UTC` | reason:date-zone | seconds:0 |
| 19 | `Sun Nov  6 08:49:37 1994` | seconds:0 | seconds:0 |
| 20 | `Sunday, 06-Nov-94 08:49:37 GMT` | seconds:0 | seconds:0 |
| 21 | `Fri, 31 Dec 1999 23:59:59 GMT` | seconds:0 | seconds:0 |
| 22 | `Tue, 31 Dec 2030 23:59:59 GMT` | seconds:128476799 | seconds:128476799 |
| 23 | `Fri, 31 Dec 2030 23:59:59 GMT` | reason:date-weekday | seconds:128476799 |
| 24 | `not a date` | reason:date-shape | unreadable |
| 25 | U+0661 U+0662 U+0660 | reason:delay-digit | unreadable |

## Scope and non-goals

This tool reads one saved response offline. It does not send HTTP, sleep, apply jitter or exponential backoff, or interpret RateLimit draft headers.

## Contributing

Issues, fixtures, and pull requests are welcome. Run `bash check` before contributing.

Report bugs or request checks at https://github.com/bde-labs/retry-wait-check/issues. Ask questions and share fixtures at https://github.com/bde-labs/retry-wait-check/discussions.
