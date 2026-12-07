import io
import sys
import unittest
from retry_wait_check.cli import main

BASE = b'received_at: 1999-12-31T22:59:59Z\n\nHTTP/1.1 503 Service Unavailable\n'
CLEAN = 'verdict: wait\nseconds: 120\nnote: none\nmeaning: unavailable\nsource: retry-after\nstrict: ok\nlenient: ok\nskew: none\nstop-match: no\n'
FAIL = 'verdict: unusable\nseconds: none\nnote: none\nmeaning: none\nsource: none\nstrict: delay-sign\nlenient: delay-sign\nskew: none\nstop-match: no\n'

class Tests(unittest.TestCase):
    def run_cli(self, args, data=None):
        out, err = io.StringIO(), io.StringIO()
        code = main(args, out, err, None if data is None else lambda path: data)
        return code, out.getvalue(), err.getvalue()

    def test_no_args_usage(self):
        self.assertEqual(self.run_cli([]), (2, '', 'usage\n'))

    def test_cap_bad_before_missing_file(self):
        def forbidden(path): raise AssertionError('opener called')
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual((main(['missing.txt', '--cap', 'bad'], out, err, forbidden), out.getvalue(), err.getvalue()), (2, '', 'cap\n'))

    def test_clean_wait(self):
        self.assertEqual(self.run_cli(['x'], BASE + b'Retry-After: 120\n'), (0, CLEAN, ''))

    def test_delay_sign(self):
        self.assertEqual(self.run_cli(['x'], BASE + b'Retry-After: +120\n'), (1, FAIL, ''))

    def test_sample_files(self):
        self.assertEqual(self.run_cli(['samples/clean-wait.txt']), (0, CLEAN, ''))
        self.assertEqual(self.run_cli(['samples/fail-sign.txt']), (1, FAIL, ''))

    def test_crlf_clean_wait(self):
        self.assertEqual(self.run_cli(['x'], (BASE + b'Retry-After: 120\n').replace(b'\n', b'\r\n')), (0, CLEAN, ''))

    def test_compare_25_rows(self):
        code, text, err = self.run_cli(['--compare'])
        expected = ['seconds:120\tseconds:120', 'seconds:0\tseconds:0', 'seconds:120\tseconds:120', 'seconds:120\tseconds:120', 'reason:delay-sign\tunreadable', 'reason:delay-sign\tunreadable', 'reason:delay-fraction\tunreadable', 'reason:delay-exponent\tunreadable', 'reason:delay-empty\tunreadable', 'reason:delay-list\tunreadable', 'reason:delay-newline\tseconds:1', 'seconds:99999999999999999999\tseconds:99999999999999999999', 'seconds:3153600000\tseconds:3153600000', 'reason:date-impossible\tseconds:102242977', 'reason:date-weekday\tseconds:0', 'reason:date-case\tseconds:0', 'reason:date-zone\tseconds:0', 'reason:date-zone\tseconds:0', 'seconds:0\tseconds:0', 'seconds:0\tseconds:0', 'seconds:0\tseconds:0', 'seconds:128476799\tseconds:128476799', 'reason:date-weekday\tseconds:128476799', 'reason:date-shape\tunreadable', 'reason:delay-digit\tunreadable']
        self.assertEqual((code, err), (0, ''))
        lines = text.splitlines()
        self.assertEqual(len(lines), 28)
        self.assertEqual(lines[:2], ['# retry-wait-check compare', '# pinned 2026-12-06T00:00:00Z'])
        self.assertEqual(lines[2], '# python ' + sys.version.split()[0])
        self.assertTrue(text.endswith('\n'))
        for i, row in enumerate(expected, 1):
            self.assertEqual(lines[i + 2], str(i) + '\t' + row, 'Python {} row {}'.format(sys.version.split()[0], i))

    def test_vendor_403_ten_digits(self):
        data = BASE.replace(b'503 Service Unavailable', b'403 Forbidden') + b'x-ratelimit-remaining: 0\nx-ratelimit-reset: 946681319\n'
        self.assertEqual(self.run_cli(['x'], data), (0, 'verdict: wait\nseconds: 120\nnote: none\nmeaning: none\nsource: vendor-reset\nstrict: absent\nlenient: absent\nskew: none\nstop-match: no\n', ''))

    def test_do_not_retry(self):
        data = BASE.replace(b'503 Service Unavailable', b'429 Too Many Requests') + b'\n{"error":{"details":{"error_code":"abc"}}}'
        self.assertEqual(self.run_cli(['x', '--stop-code', 'abc'], data), (0, 'verdict: do-not-retry\nseconds: none\nnote: none\nmeaning: rate-limit\nsource: stop-code\nstrict: absent\nlenient: absent\nskew: none\nstop-match: yes\n', ''))

    def test_body_deep_dup(self):
        data = BASE.replace(b'503 Service Unavailable', b'429 Too Many Requests') + b'Retry-After: 120\n\n{"b":{"c":{"d":{"e":{"f":{"g":{"x":1,"x":2}}}}}}}'
        self.assertEqual(self.run_cli(['x', '--stop-code', 'abc'], data), (1, 'verdict: unusable\nseconds: none\nnote: none\nmeaning: none\nsource: none\nstrict: body-deep\nlenient: ok\nskew: none\nstop-match: no\n', ''))

    def test_header_ctl_cr(self):
        self.assertEqual(self.run_cli(['x'], BASE + b'Retry-After: 12\r0\n'), (1, 'verdict: unusable\nseconds: none\nnote: none\nmeaning: none\nsource: none\nstrict: header-ctl\nlenient: absent\nskew: none\nstop-match: no\n', ''))
        self.assertEqual(self.run_cli(['x'], BASE + b'Retry-After: 120\r'), (1, self.unusable('header-ctl'), ''))

    def test_delay_list_fraction_pair(self):
        expected = FAIL.replace('delay-sign', 'delay-list')
        self.assertEqual(self.run_cli(['x'], BASE + b'Retry-After: 1.5, 2.5\n'), (1, expected, ''))

    def test_exponent_with_dot_is_date_shape(self):
        expected = FAIL.replace('delay-sign', 'date-shape')
        self.assertEqual(self.run_cli(['x'], BASE + b'Retry-After: 1.5e2\n'), (1, expected, ''))

    def test_present_no_meaning_200(self):
        data = BASE.replace(b'503 Service Unavailable', b'200 OK') + b'Retry-After: 120\n'
        expected = CLEAN.replace('wait\nseconds: 120', 'present-no-meaning\nseconds: none').replace('meaning: unavailable', 'meaning: none')
        self.assertEqual(self.run_cli(['x'], data), (0, expected, ''))

    def test_stop_body_not_json_bad_delay(self):
        data = BASE.replace(b'503 Service Unavailable', b'429 Too Many Requests') + b'Retry-After: +120\n\nnot json'
        self.assertEqual(self.run_cli(['x', '--stop-code', 'abc'], data), (1, FAIL, ''))

    def test_date_120(self):
        data = BASE + b'Retry-After: 120\nDate: 120\n'
        expected = FAIL.replace('delay-sign', 'ok').replace('skew: none', 'skew: date-header-bad')
        self.assertEqual(self.run_cli(['x'], data), (1, expected, ''))

    def test_clock_skew_61(self):
        data = BASE + b'Retry-After: 120\nDate: Fri, 31 Dec 1999 23:01:00 GMT\n'
        self.assertEqual(self.run_cli(['x'], data), (0, CLEAN.replace('skew: none', 'skew: clock-skew'), ''))

    def test_leap_second_note(self):
        data = b'received_at: 2000-01-01T00:00:00Z\n\nHTTP/1.1 503\nRetry-After: Fri, 31 Dec 1999 23:59:60 GMT\n'
        self.assertEqual(self.run_cli(['x'], data), (0, CLEAN.replace('seconds: 120', 'seconds: 0').replace('note: none', 'note: leap-second'), ''))

    def test_body_nul_ignored(self):
        self.assertEqual(self.run_cli(['x'], BASE + b'Retry-After: 120\n\n\0'), (0, CLEAN, ''))

    def assert_file(self, headers='', status=503, received='1999-12-31T22:59:59Z', body=None, args=(), expected=CLEAN, code=0):
        data = ('received_at: ' + received + '\n\nHTTP/1.1 ' + str(status) + '\n' + headers).encode('utf-8')
        if body is not None:
            data += b'\n' + (body.encode('utf-8') if isinstance(body, str) else body)
        self.assertEqual(self.run_cli(['x', *args], data), (code, expected, ''))

    def unusable(self, strict, lenient='absent', skew='none'):
        return FAIL.replace('strict: delay-sign', 'strict: ' + strict).replace('lenient: delay-sign', 'lenient: ' + lenient).replace('skew: none', 'skew: ' + skew)

    def wait_report(self, seconds=120, meaning='unavailable', source='retry-after', strict='ok', lenient='ok', note='none', skew='none', verdict='wait'):
        return (f'verdict: {verdict}\nseconds: {seconds}\nnote: {note}\nmeaning: {meaning}\nsource: {source}\nstrict: {strict}\nlenient: {lenient}\nskew: {skew}\nstop-match: no\n')

    def no_hint(self):
        return 'verdict: no-hint\nseconds: none\nnote: none\nmeaning: none\nsource: none\nstrict: absent\nlenient: absent\nskew: none\nstop-match: no\n'

    def test_unknown_flag_usage(self): self.assertEqual(self.run_cli(['--json']), (2, '', 'usage\n'))
    def test_compare_with_file_usage(self): self.assertEqual(self.run_cli(['--compare', 'x']), (2, '', 'usage\n'))
    def test_two_positionals_usage(self): self.assertEqual(self.run_cli(['x', 'y']), (2, '', 'usage\n'))
    def test_cap_twice_usage(self): self.assertEqual(self.run_cli(['x', '--cap', '1', '--cap', '2']), (2, '', 'usage\n'))
    def test_missing_flag_value_usage(self): self.assertEqual(self.run_cli(['--cap']), (2, '', 'usage\n'))
    def test_stop_code_bad_usage(self): self.assertEqual(self.run_cli(['x', '--stop-code', 'bad code']), (2, '', 'usage\n'))
    def test_cap_bad_word(self): self.assertEqual(self.run_cli(['--cap', 'bad']), (2, '', 'cap\n'))
    def test_cap_above_range(self): self.assertEqual(self.run_cli(['--cap', '604801']), (2, '', 'cap\n'))
    def test_cap_empty(self):
        self.assertEqual(self.run_cli(['--cap', '']), (2, '', 'usage\n'))
        self.assertEqual(self.run_cli(['--cap', '+1']), (2, '', 'cap\n'))
    def test_missing_file_unreadable(self):
        def fail(path): raise OSError()
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual((main(['x'], out, err, fail), out.getvalue(), err.getvalue()), (2, '', 'unreadable\n'))
    def test_opener_recursion_unreadable(self):
        def fail(path): raise RecursionError()
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual((main(['x'], out, err, fail), out.getvalue(), err.getvalue()), (2, '', 'unreadable\n'))
    def test_oversize(self): self.assertEqual(self.run_cli(['x'], b'x' * 65537), (2, '', 'oversize\n'))
    def test_preamble_key(self): self.assertEqual(self.run_cli(['x'], b'foo: bar\n'), (1, self.unusable('preamble'), ''))
    def test_received_at_bad(self): self.assert_file(received='2026-02-30T00:00:00Z', expected=self.unusable('received-at'), code=1)
    def test_line2_not_empty(self): self.assertEqual(self.run_cli(['x'], BASE.replace(b'\n\n', b'\n')), (1, self.unusable('preamble'), ''))
    def test_status_line(self): self.assertEqual(self.run_cli(['x'], BASE.replace(b'Service Unavailable', b'\x01')), (1, self.unusable('status-line'), ''))
    def test_header_line_space(self): self.assert_file('Retry-After : 120\n', expected=self.unusable('header-line'), code=1)
    def test_header_not_a_header(self): self.assert_file('NotAHeader\n', expected=self.unusable('header-line'), code=1)
    def test_header_fold(self): self.assert_file('X: y\n \n', expected=self.unusable('header-fold'), code=1)
    def test_header_repeat(self): self.assert_file('Retry-After: 1\nretry-after: 2\n', expected=self.unusable('header-repeat'), code=1)
    def test_header_ctl_ff(self): self.assertEqual(self.run_cli(['x'], BASE + b'Retry-After: \xff\n'), (1, self.unusable('header-ctl'), ''))
    def test_header_ctl_nul(self): self.assertEqual(self.run_cli(['x'], BASE + b'X: \0\n'), (1, self.unusable('header-ctl'), ''))
    def test_header_value_c0_and_del(self):
        self.assertEqual(self.run_cli(['x'], BASE + b'X-Test: \x01\nRetry-After: 120\n'), (1, self.unusable('header-ctl'), ''))
        self.assertEqual(self.run_cli(['x'], BASE + b'X-Test: \x7f\nRetry-After: 120\n'), (1, self.unusable('header-ctl'), ''))
        self.assertEqual(self.run_cli(['x'], BASE + b'Retry-After: \x01\n'), (1, self.unusable('header-ctl'), ''))
        self.assertEqual(self.run_cli(['x'], BASE + b'X-Test: a\tb\nRetry-After: 120\n'), (0, CLEAN, ''))
    def test_header_not_utf8(self): self.assertEqual(self.run_cli(['x'], BASE + b'\xff: x\n'), (1, self.unusable('header-ctl'), ''))
    def test_delay_empty(self): self.assert_file('Retry-After: \n', expected=self.unusable('delay-empty', 'delay-empty'), code=1)
    def test_delay_digits_21(self): self.assert_file('Retry-After: ' + '9'*21 + '\n', expected=self.unusable('delay-digits', 'delay-digits'), code=1)
    def test_delay_digit_arabic(self): self.assert_file('Retry-After: ١٢٠\n', expected=self.unusable('delay-digit', 'delay-digit'), code=1)
    def test_delay_fraction(self): self.assert_file('Retry-After: 1.5\n', expected=self.unusable('delay-fraction', 'delay-fraction'), code=1)
    def test_delay_exponent(self): self.assert_file('Retry-After: 1e3\n', expected=self.unusable('delay-exponent', 'delay-exponent'), code=1)
    def test_delay_list(self): self.assert_file('Retry-After: 120, 240\n', expected=self.unusable('delay-list', 'delay-list'), code=1)
    def test_delay_space(self): self.assert_file('Retry-After: 120 240\n', expected=self.unusable('delay-space', 'delay-space'), code=1)
    def test_not_a_date(self): self.assert_file('Retry-After: not a date\n', expected=self.unusable('date-shape', 'date-shape'), code=1)
    def test_leading_zeros(self): self.assert_file('Retry-After: 0120\n')
    def test_trim_spaces(self): self.assert_file('Retry-After:  120 \n')
    def test_twenty_nines_stop(self): self.assert_file('Retry-After: ' + '9'*20 + '\n', expected=self.wait_report('9'*20, verdict='stop-and-report'))
    def test_three_date_forms(self):
        for value in ('Sun, 06 Nov 1994 08:49:37 GMT', 'Sunday, 06-Nov-94 08:49:37 GMT', 'Sun Nov  6 08:49:37 1994'):
            with self.subTest(value=value): self.assert_file('Retry-After: '+value+'\n', received='1994-11-06T08:49:37Z', expected=self.wait_report(0))
    def test_date_case(self):
        # 1994-11-06 is Sunday. Strict mode stops at date-case.
        # Lenient mode folds case, then rejects the weekday.
        # A lowercase Sunday spelling is the lenient success.
        self.assert_file('Retry-After: mon, 06 nov 1994 08:49:37 gmt\n', expected=self.unusable('date-case', 'date-weekday'), code=1)
        self.assert_file('Retry-After: sun, 06 nov 1994 08:49:37 gmt\n', expected=self.unusable('date-case', 'ok'), code=1)
    def test_date_zone_offset(self): self.assert_file('Retry-After: Sun, 06 Nov 1994 08:49:37 +0200\n', expected=self.unusable('date-zone', 'ok'), code=1)
    def test_utc_lower_both_columns(self): self.assert_file('Retry-After: Sun, 06 Nov 1994 08:49:37 utc\n', expected=self.unusable('date-zone', 'date-zone'), code=1)
    def test_date_weekday(self): self.assert_file('Retry-After: Mon, 06 Nov 1994 08:49:37 GMT\n', expected=self.unusable('date-weekday', 'date-weekday'), code=1)
    def test_date_impossible_feb31(self): self.assert_file('Retry-After: Sun, 31 Feb 2030 08:49:37 GMT\n', expected=self.unusable('date-impossible', 'date-impossible'), code=1)
    def test_date_impossible_year_zero(self): self.assert_file('Retry-After: Sun, 06 Nov 0000 08:49:37 GMT\n', expected=self.unusable('date-impossible', 'date-impossible'), code=1)
    def test_date_weekday_9999(self): self.assert_file('Retry-After: Sun, 31 Dec 9999 23:59:60 GMT\n', expected=self.unusable('date-weekday', 'date-weekday'), code=1)
    def test_date_impossible_9999_fold(self): self.assert_file('Retry-After: Fri, 31 Dec 9999 23:59:60 GMT\n', expected=self.unusable('date-impossible', 'date-impossible'), code=1)
    def test_leap_past_wins(self): self.assert_file('Retry-After: Fri, 31 Dec 1999 23:59:60 GMT\n', received='2000-01-01T00:00:01Z', expected=self.wait_report(0, note='past'))
    def test_bad_leap_noon(self): self.assert_file('Retry-After: Fri, 31 Dec 1999 12:00:60 GMT\n', expected=self.unusable('date-impossible', 'date-impossible'), code=1)
    def test_asctime_one_space(self): self.assert_file('Retry-After: Sun Nov 6 08:49:37 1994\n', expected=self.unusable('date-shape', 'date-shape'), code=1)
    def test_rfc850_fifty_year(self):
        cases = [('Wednesday, 01-Jan-70 00:00:00 GMT', 1388534400), ('Wednesday, 01-Jan-76 00:00:00 GMT', 1577836800), ('Saturday, 01-Jan-77 00:00:00 GMT', 0), ('Friday, 01-Jan-77 00:00:00 GMT', None), ('Sunday, 06-Nov-94 08:49:37 GMT', 0)]
        for value, seconds in cases:
            with self.subTest(value=value):
                expected = self.unusable('date-weekday', 'date-weekday') if seconds is None else self.wait_report(seconds, note='past' if seconds == 0 else 'none', verdict='stop-and-report' if seconds else 'wait')
                self.assert_file('Retry-After: '+value+'\n', received='2026-01-01T00:00:00Z', expected=expected, code=1 if seconds is None else 0)
    def test_lenient_lower_offset(self): self.assert_file('Retry-After: sun, 06 nov 1994 08:49:37 +0200\n', expected=self.unusable('date-shape', 'ok'), code=1)
    def test_seconds_equal_cap(self): self.assert_file('Retry-After: 3600\n', expected=self.wait_report(3600))
    def test_cap_zero_waits_zero(self): self.assert_file('Retry-After: 0\n', args=['--cap','0'], expected=self.wait_report(0))
    def test_stop_above_cap(self): self.assert_file('Retry-After: 3601\n', expected=self.wait_report(3601, verdict='stop-and-report'))
    def test_past_wait(self): self.assert_file('Retry-After: Sun, 06 Nov 1994 08:49:37 GMT\n', expected=self.wait_report(0, note='past'))
    def test_equal_instant_note_none(self): self.assert_file('Retry-After: Fri, 31 Dec 1999 22:59:59 GMT\n', expected=self.wait_report(0))
    def test_present_no_meaning_past_date(self): self.assert_file('Retry-After: Sun, 06 Nov 1994 08:49:37 GMT\n', status=200, expected=CLEAN.replace('wait\nseconds: 120', 'present-no-meaning\nseconds: none').replace('meaning: unavailable','meaning: none'))
    def test_bad_on_200(self): self.assert_file('Retry-After: +120\n', status=200, expected=FAIL, code=1)
    def test_redirect_wait(self): self.assert_file('Retry-After: 120\n', status=302, expected=self.wait_report(meaning='redirect-wait'))
    def test_content_too_large(self): self.assert_file('Retry-After: 120\n', status=413, expected=self.wait_report(meaning='content-too-large'))
    def test_rate_limit_429(self): self.assert_file('Retry-After: 120\n', status=429, expected=self.wait_report(meaning='rate-limit'))
    def test_403_retry_after_no_meaning(self): self.assert_file('Retry-After: 120\n', status=403, expected=CLEAN.replace('wait\nseconds: 120','present-no-meaning\nseconds: none').replace('meaning: unavailable','meaning: none'))
    def test_no_hint(self): self.assert_file(expected=self.no_hint())
    def test_vendor_200_no_hint(self): self.assert_file('x-ratelimit-remaining: 0\nx-ratelimit-reset: 946681319\n', status=200, expected=self.no_hint())
    def test_vendor_503_no_hint(self): self.assert_file('x-ratelimit-remaining: 0\nx-ratelimit-reset: 946681319\n', expected=self.no_hint())
    def test_vendor_remaining_00(self): self.assert_file('x-ratelimit-remaining: 00\nx-ratelimit-reset: 946681319\n', status=429, expected=self.no_hint())
    def test_vendor_missing_reset(self): self.assert_file('x-ratelimit-remaining: 0\n', status=429, expected=self.no_hint())
    def test_reset_bad_sign(self): self.assert_file('x-ratelimit-remaining: 0\nx-ratelimit-reset: -5\n', status=429, expected=self.unusable('reset-bad'), code=1)
    def test_reset_bad_empty(self): self.assert_file('x-ratelimit-remaining: 0\nx-ratelimit-reset: \n', status=429, expected=self.unusable('reset-bad'), code=1)
    def test_reset_bad_11_digits(self): self.assert_file('x-ratelimit-remaining: 0\nx-ratelimit-reset: 12345678901\n', status=429, expected=self.unusable('reset-bad'), code=1)
    def test_reset_ignored_on_200(self): self.assert_file('x-ratelimit-reset: -5\n', status=200, expected=self.no_hint())
    def test_clock_skew_60(self): self.assert_file('Retry-After: 120\nDate: Fri, 31 Dec 1999 23:00:59 GMT\n')
    def test_date_not_a_date(self): self.assert_file('Retry-After: 120\nDate: not-a-date\n', expected=self.unusable('ok','ok','date-header-bad'), code=1)
    def test_stop_with_good_delay(self):
        expected = 'verdict: do-not-retry\nseconds: none\nnote: none\nmeaning: rate-limit\nsource: stop-code\nstrict: ok\nlenient: ok\nskew: none\nstop-match: yes\n'
        self.assert_file('Retry-After: 120\n', status=429, body='{"error":{"details":{"error_code":"abc"}}}', args=['--stop-code','abc'], expected=expected)
    def test_stop_body_not_json_good_delay(self): self.assert_file('Retry-After: 120\n', status=429, body='not json', args=['--stop-code','abc'], expected=self.unusable('body-not-json','ok'), code=1)
    def test_stop_zero_body_keeps_wait(self): self.assert_file('Retry-After: 120\n', status=429, body='', args=['--stop-code','abc'], expected=self.wait_report(meaning='rate-limit'))
    def test_stop_missing_step(self): self.assert_file('Retry-After: 120\n', status=429, body='{"error":"x"}', args=['--stop-code','abc'], expected=self.wait_report(meaning='rate-limit'))
    def test_stop_ignored_on_503(self): self.assert_file('Retry-After: 120\n', body='{"error":{"details":{"error_code":"abc"}}}', args=['--stop-code','abc'])
    def test_body_ignored_without_stop_code(self): self.assert_file('Retry-After: 120\n', status=429, body='not json', expected=self.wait_report(meaning='rate-limit'))
    def test_body_absent(self): self.assert_file('Retry-After: 120\n', status=429, args=['--stop-code','abc'], expected=self.wait_report(meaning='rate-limit'))
    def test_body_size(self): self.assert_file('Retry-After: 120\n', status=429, body='x'*8193, args=['--stop-code','abc'], expected=self.unusable('body-size','ok'), code=1)
    def test_body_deep_nan(self): self.assert_file('Retry-After: 120\n', status=429, body='{"a":{"b":{"c":{"d":{"e":{"f":{"n":NaN}}}}}}}', args=['--stop-code','abc'], expected=self.unusable('body-deep','ok'), code=1)
    def test_body_dup(self): self.assert_file('Retry-After: 120\n', status=429, body='{"a":{"b":{"c":{"d":{"e":{"x":1,"x":2}}}}}}', args=['--stop-code','abc'], expected=self.unusable('body-dup','ok'), code=1)
    def test_body_nan(self): self.assert_file('Retry-After: 120\n', status=429, body='{"n":NaN}', args=['--stop-code','abc'], expected=self.unusable('body-not-json','ok'), code=1)
    def test_error_code_bad(self): self.assert_file('Retry-After: 120\n', status=429, body='{"error":{"details":{"error_code":123}}}', args=['--stop-code','abc'], expected=self.unusable('error-code-bad','ok'), code=1)
    def test_error_code_case(self): self.assert_file('Retry-After: 120\n', status=429, body='{"error":{"details":{"error_code":"ab"}}}', args=['--stop-code','Ab'], expected=self.wait_report(meaning='rate-limit'))
    def test_compare_row_11(self): self.assertEqual(self.run_cli(['--compare'])[1].splitlines()[13], '11\treason:delay-newline\tseconds:1')
    def test_no_clock(self):
        import datetime
        clock = sys.modules['time']
        original_time, original_datetime = clock.time, datetime.datetime
        def fail(*args, **kwargs): raise AssertionError('clock called')
        class NoClock(original_datetime):
            now = classmethod(fail)
            utcnow = classmethod(fail)
        try:
            clock.time = fail
            datetime.datetime = NoClock
            self.assertEqual(self.run_cli(['x'], BASE + b'Retry-After: 120\n'), (0, CLEAN, ''))
        finally:
            clock.time, datetime.datetime = original_time, original_datetime
    def test_fuzz_short_values_do_not_raise(self):
        values = FUZZ_VALUES
        for value in values:
            with self.subTest(value=value):
                code, output, err = self.run_cli(['x'], BASE + b'Retry-After: ' + value.encode() + b'\n')
                self.assertIn(code, (0, 1))
                self.assertEqual(len(output.splitlines()), 9)
                self.assertEqual(err, '')

FUZZ_VALUES = ['0950\tE7.2+\te93.-+6.. 3\t7', '587 50\t-+3..+553-650', '.EEe98e4-5.-', '0-+e+0 .793+879+\t', '4eE', ' \t1', '+3,.E4e 1E.E,2490 \t49 ', 'e20.\t E373-3', ' . +e50e.e\t2+082.', ' +7E8935477,69.7', '\tE881.816 ', '6E-+5 \t\t166e1 ', '43,54.0 32+\t0320E1', '-EE5e\t7+578\t0425137+', '61 ,07100 85+.8E', '.-5.-13 ,,5\t.,e1', '8-7192+207341e39E06, E6520', '5\t0.71807', '-.3e,e70004. 11+ EE6 2981E9', '7\t.4 1E', '0eE7.0E,EE3', '8e\tE\t2e', '9E29,905.968\t.30.018-e61', ' 37', '\t,E.452E', '14.4 24256925.Ee-6+ ,', '198\t-0', '9\t+7,8, 8,928286E3827e8', '0+0\t 9+7-5,41', '9ee 74856431126 8.,', 'e04', '.2e, e,E6E 0\te', 'e9  176 0.-.72e E', '6\t87.9662776-+', '45e 2 07.34\t51E.,.,E20', '9275+E6203\t2+0E94+911.', 'E2+,', 'EE', '-198e.-68-+0.+', '5,e+7197-1e426\t2E33+e']
