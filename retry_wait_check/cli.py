from __future__ import annotations

import sys
import re
import json
import email.utils
import calendar
import datetime

DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
LONG_DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
EPOCH = datetime.datetime(1970, 1, 1)
PATTERNS = [
    r'([A-Za-z]{3}), ([0-9]{2}) ([A-Za-z]{3}) ([0-9]{4}) ([0-9]{2}):([0-9]{2}):([0-9]{2}) (\S+)',
    r'([A-Za-z]+), ([0-9]{2})-([A-Za-z]{3})-([0-9]{2}) ([0-9]{2}):([0-9]{2}):([0-9]{2}) (\S+)',
    r'([A-Za-z]{3}) ([A-Za-z]{3}) ( [0-9]|[0-9]{2}) ([0-9]{2}):([0-9]{2}):([0-9]{2}) ([0-9]{4})',
]

def stamp(dt: datetime.datetime) -> int:
    return (dt - EPOCH).days * 86400 + dt.hour * 3600 + dt.minute * 60 + dt.second

def http_date(value: str, received: datetime.datetime, lenient: bool = False) -> tuple[str, object, bool]:
    for index, pattern in enumerate(PATTERNS):
        match = re.fullmatch(pattern, value)
        if not match:
            continue
        g = match.groups()
        if index == 2:
            dayname, month, day, hour, minute, second, year = g
            zone = 'GMT'
        else:
            dayname, day, month, year, hour, minute, second, zone = g
        names = LONG_DAYS if index == 1 else DAYS
        day_lookup = {x.lower(): x for x in names}
        month_lookup = {x.lower(): x for x in MONTHS}
        if dayname.lower() not in day_lookup or month.lower() not in month_lookup:
            continue
        exact = dayname == day_lookup[dayname.lower()] and month == month_lookup[month.lower()]
        gmt = zone.lower() == 'gmt'
        if not lenient:
            if not exact and gmt:
                return 'date-case', None, False
            if not exact:
                continue
            if zone != 'GMT':
                if gmt:
                    return 'date-case', None, False
                return 'date-zone', None, False
        else:
            if not (gmt or zone == 'UTC' or re.fullmatch(r'[+-](?:[01][0-9]|2[0-3])[0-5][0-9]', zone)):
                return 'date-zone', None, False
        y, m, d = int(year), MONTHS.index(month_lookup[month.lower()]) + 1, int(day)
        h, mi, s = int(hour), int(minute), int(second)
        if index == 1:
            y += 2000
        if h > 23 or mi > 59 or s > 60 or (s == 60 and (h != 23 or mi != 59)):
            return 'date-impossible', None, False
        try:
            dt = datetime.datetime(y, m, d, h, mi, min(s, 59))
            if index == 1:
                cutoff_year = received.year + 50
                if cutoff_year <= 9999:
                    cutoff = received.replace(year=cutoff_year, day=min(received.day, calendar.monthrange(cutoff_year, received.month)[1]))
                    if dt > cutoff:
                        dt = dt.replace(year=y - 100)
            if names[dt.weekday()].lower() != dayname.lower():
                return 'date-weekday', None, False
            if s == 60:
                dt += datetime.timedelta(seconds=1)
            result = stamp(dt)
            if zone.startswith(('+', '-')):
                offset = (int(zone[1:3]) * 60 + int(zone[3:])) * 60
                result += -offset if zone[0] == '+' else offset
            return 'ok', result, s == 60
        except (ValueError, OverflowError):
            return 'date-impossible', None, False
    return 'date-shape', None, False

def value_parse(value: str, received: datetime.datetime, lenient: bool = False) -> tuple[str, object, bool]:
    if '\n' in value or '\r' in value:
        return 'delay-newline', None, False
    if '\0' in value:
        return 'header-ctl', None, False
    value = value.strip(' \t')
    if not value:
        return 'delay-empty', None, False
    if re.fullmatch(r'[0-9]+', value):
        if len(value) > 20:
            return 'delay-digits', None, False
        return 'ok', int(value), False
    if any(c.isdecimal() and not c.isascii() for c in value):
        return 'delay-digit', None, False
    if value[0] in '+-':
        return 'delay-sign', None, False
    if re.fullmatch(r'[0-9]+\.[0-9]+', value):
        return 'delay-fraction', None, False
    if re.fullmatch(r'[0-9]+[eE][+-]?[0-9]+', value):
        return 'delay-exponent', None, False
    if re.search(r'[A-Za-z]', value):
        token, instant, leap = http_date(value, received, lenient)
        return token, (instant - stamp(received) if instant is not None else None), leap
    if ',' in value:
        return 'delay-list', None, False
    if ' ' in value or '\t' in value:
        return 'delay-space', None, False
    return 'date-shape', None, False

def header_value_ok(value: str) -> bool:
    for char in value:
        code = ord(char)
        if code == 9 or 32 <= code <= 126 or code >= 128:
            continue
        return False
    return True

def file_parse(data: bytes) -> tuple[object, object]:
    lines = data.split(b'\n')
    block = []
    body = b''
    for i, raw in enumerate(lines):
        line = raw[:-1] if raw.endswith(b'\r') and i < len(lines) - 1 else raw
        if b'\r' in line or b'\0' in line:
            return 'header-ctl', None
        block.append(line)
        if i >= 3 and line == b'':
            body = b'\n'.join(lines[i + 1:])
            break
    try:
        lines = [line.decode('utf-8') for line in block]
    except UnicodeDecodeError:
        return 'header-ctl', None
    if not lines or not lines[0].startswith('received_at:'):
        return 'preamble', None
    if len(lines) < 2 or lines[1] != '':
        return 'preamble', None
    m = re.fullmatch(r'received_at: ([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z', lines[0])
    try:
        if not m:
            raise ValueError()
        received = datetime.datetime(*[int(x) for x in m.groups()])
    except ValueError:
        return 'received-at', None
    if len(lines) < 3:
        return 'status-line', None
    m = re.fullmatch(r'HTTP/1\.[01] ([0-9]{3})(?: [\t\x20-\x7e]*)?', lines[2])
    if not m:
        return 'status-line', None
    status = int(m.group(1))
    headers: dict[str, str] = {}
    for line in lines[3:]:
        if not line:
            break
        if line[0] in ' \t':
            return 'header-fold', None
        m = re.fullmatch(r"([!#$%&'*+.^_`|~0-9A-Za-z-]+):(.*)", line)
        if not m:
            return 'header-line', None
        if not header_value_ok(m.group(2)):
            return 'header-ctl', None
        name, val = m.group(1).lower(), m.group(2).strip(' \t')
        if name in ('retry-after', 'date', 'x-ratelimit-remaining', 'x-ratelimit-reset'):
            if name in headers:
                return 'header-repeat', None
            headers[name] = val
    return None, (received, status, headers, body)

def body_parse(body: bytes, codes: list[str]) -> tuple[object, bool]:
    if not body:
        return None, False
    if len(body) > 8192:
        return 'body-size', False
    try:
        text = body.decode('utf-8')
    except UnicodeDecodeError:
        return 'body-not-json', False
    depth = 0
    quoted = False
    escaped = False
    for c in text:
        if quoted:
            if escaped:
                escaped = False
            elif c == '\\':
                escaped = True
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
        elif c in '[{':
            depth += 1
            if depth > 6:
                return 'body-deep', False
        elif c in ']}':
            depth -= 1
    duplicates: list[str] = []
    def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in items:
            if key in result:
                duplicates.append(key)
            result[key] = value
        return result
    def invalid(value: str) -> object:
        raise ValueError(value)
    try:
        obj = json.loads(text, object_pairs_hook=pairs, parse_constant=invalid)
    except (ValueError, RecursionError):
        return 'body-not-json', False
    if not isinstance(obj, dict):
        return 'body-not-json', False
    if duplicates:
        return 'body-dup', False
    for key in ('error', 'details', 'error_code'):
        if not isinstance(obj, dict) or key not in obj:
            return None, False
        obj = obj[key]
    if not isinstance(obj, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', obj):
        return 'error-code-bad', False
    return None, obj in codes

def report(out: object, verdict: str = 'unusable', seconds: object = 'none', note: str = 'none', meaning: str = 'none', source: str = 'none', strict: str = 'absent', lenient: str = 'absent', skew: str = 'none', stop: str = 'no') -> int:
    for key, value in [('verdict', verdict), ('seconds', seconds), ('note', note), ('meaning', meaning), ('source', source), ('strict', strict), ('lenient', lenient), ('skew', skew), ('stop-match', stop)]:
        out.write('{}: {}\n'.format(key, value))
    return 1 if verdict == 'unusable' else 0

def run_file(data: bytes, cap: int, codes: list[str], out: object) -> int:
    error, parsed = file_parse(data)
    if error:
        return report(out, strict=error)
    received, status, headers, body = parsed
    strict = lenient = 'absent'
    delta: int | None = None
    leap = False
    if 'retry-after' in headers:
        strict, delta, leap = value_parse(headers['retry-after'], received)
        lenient = value_parse(headers['retry-after'], received, True)[0]
    skew = 'none'
    if 'date' in headers:
        dt, instant, unused = http_date(headers['date'], received)
        if dt != 'ok':
            skew = 'date-header-bad'
        elif abs(instant - stamp(received)) > 60:
            skew = 'clock-skew'
    body_error, matched = (None, False)
    if status == 429 and codes:
        body_error, matched = body_parse(body, codes)
    stop = 'yes' if matched else 'no'
    if body_error and strict in ('ok', 'absent'):
        return report(out, strict=body_error, lenient=lenient, skew=skew)
    if strict not in ('ok', 'absent'):
        return report(out, strict=strict, lenient=lenient, skew=skew, stop=stop)
    if skew == 'date-header-bad':
        return report(out, strict=strict, lenient=lenient, skew=skew, stop=stop)
    meaning = 'redirect-wait' if 300 <= status <= 399 else {413: 'content-too-large', 429: 'rate-limit', 503: 'unavailable'}.get(status, 'none')
    if matched:
        return report(out, verdict='do-not-retry', meaning=meaning, source='stop-code', strict=strict, lenient=lenient, skew=skew, stop=stop)
    source = 'retry-after'
    if strict == 'ok' and meaning == 'none':
        return report(out, verdict='present-no-meaning', source=source, strict=strict, lenient=lenient, skew=skew)
    if strict == 'absent':
        if status in (403, 429) and headers.get('x-ratelimit-remaining') == '0' and 'x-ratelimit-reset' in headers:
            reset = headers['x-ratelimit-reset']
            if not re.fullmatch(r'[0-9]{1,10}', reset):
                return report(out, strict='reset-bad', skew=skew)
            delta = int(reset) - stamp(received)
            source = 'vendor-reset'
        else:
            return report(out, verdict='no-hint', skew=skew)
    seconds = max(0, delta)
    note = 'past' if delta < 0 else ('leap-second' if leap else 'none')
    return report(out, verdict='stop-and-report' if seconds > cap else 'wait', seconds=seconds, note=note, meaning=meaning, source=source, strict=strict, lenient=lenient, skew=skew)

COMPARE_VALUES = ['120', '0', '0120', ' 120 ', '+120', '-5', '1.5', '1e3', '', '120, 240', '1\n', '9' * 20, '3153600000', 'Sun, 31 Feb 2030 08:49:37 GMT', 'Mon, 06 Nov 1994 08:49:37 GMT', 'sun, 06 nov 1994 08:49:37 gmt', 'Sun, 06 Nov 1994 08:49:37 +0200', 'Sun, 06 Nov 1994 08:49:37 UTC', 'Sun Nov  6 08:49:37 1994', 'Sunday, 06-Nov-94 08:49:37 GMT', 'Fri, 31 Dec 1999 23:59:59 GMT', 'Tue, 31 Dec 2030 23:59:59 GMT', 'Fri, 31 Dec 2030 23:59:59 GMT', 'not a date', '\u0661\u0662\u0660']

def compare(out: object) -> int:
    out.write('# retry-wait-check compare\n# pinned 2026-12-06T00:00:00Z\n# python {}\n'.format(sys.version.split()[0]))
    received = datetime.datetime(2026, 12, 6)
    for i, value in enumerate(COMPARE_VALUES, 1):
        token, seconds, unused = value_parse(value, received)
        strict = 'seconds:{}'.format(max(0, seconds)) if token == 'ok' else 'reason:' + token
        other = 'unreadable'
        if re.match(r'^\s*[0-9]+\s*$', value):
            other = 'seconds:{}'.format(int(value))
        else:
            try:
                parsed = email.utils.parsedate_tz(value)
                if parsed is not None:
                    if parsed[9] is None:
                        parsed = parsed[:9] + (0,)
                    other = 'seconds:{}'.format(max(0, email.utils.mktime_tz(parsed) - 1796515200))
            except (ValueError, TypeError, OverflowError, OSError):
                pass
        out.write('{}\t{}\t{}\n'.format(i, strict, other))
    return 0

def read_file(path: str) -> bytes:
    with open(path, 'rb') as f:
        return f.read(65537)

def main(argv: object = None, stdout: object = None, stderr: object = None, opener: object = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    opener = read_file if opener is None else opener
    def fail(message: str) -> int:
        err.write(message + '\n')
        return 2
    if args == ['--compare']:
        return compare(out)
    if not args or '--compare' in args:
        return fail('usage')
    path: str | None = None
    cap_text: str | None = None
    codes: list[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ('--cap', '--stop-code'):
            if i + 1 >= len(args) or not args[i + 1] or args[i + 1].startswith('--'):
                return fail('usage')
            val = args[i + 1]
            if arg == '--cap':
                if cap_text is not None:
                    return fail('usage')
                cap_text = val
            elif not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', val):
                return fail('usage')
            else:
                codes.append(val)
            i += 2
        elif arg.startswith('-') or path is not None:
            return fail('usage')
        else:
            path = arg
            i += 1
    if cap_text is not None and (not re.fullmatch(r'[0-9]+', cap_text) or len(cap_text.lstrip('0')) > 6 or int(cap_text.lstrip('0') or '0') > 604800):
        return fail('cap')
    cap = int(cap_text.lstrip('0') or '0') if cap_text is not None else 3600
    if path is None:
        return fail('usage')
    try:
        data = opener(path)
    except (OSError, RecursionError):
        return fail('unreadable')
    if len(data) > 65536:
        return fail('oversize')
    return run_file(data, cap, codes, out)
