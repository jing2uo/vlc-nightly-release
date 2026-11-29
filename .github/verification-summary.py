#!/usr/bin/env python3
"""Render the existing native verification report as a GitHub job summary."""
import argparse
from collections import Counter
import json
from pathlib import Path
import string
import sys

# Reuse the required check names for display only; never re-evaluate the report.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'verification'))
from pair import REQUIRED

STATUS = {
    'pass': '✅ PASS', 'fail': '❌ FAIL', 'waived': '⚠️ WAIVED',
    'skipped': '⏭️ SKIPPED', 'unavailable': '⚪ UNAVAILABLE',
    'untested': '⚪ UNTESTED', 'info': 'ℹ️ INFO',
}


def cell(value):
    # Keep report text literal, including Markdown, HTML, pipes and newlines.
    return ''.join(f'&#{ord(c)};' if c in string.punctuation else c
                   for c in ' '.join(value.splitlines()))


def render(path, arch):
    print(f'## Native verification — {arch}\n')
    try:
        report = json.loads(path.read_text(encoding='utf-8'))
        if report['schema'] != 2 or report['architecture'] != arch:
            raise ValueError('unexpected report schema or architecture')
        checks = report['checks']
        if not isinstance(checks, list) or any(
            not isinstance(c['name'], str) or not isinstance(c['status'], str)
            or not isinstance(c['detail'], str) or type(c['mandatory']) is not bool
            for c in checks
        ):
            raise ValueError('invalid check records')
        status = report['automated_status']
        reason = report['automated_decision']['reason']
        if not isinstance(status, str) or not isinstance(reason, str):
            raise ValueError('invalid automated decision')
    except FileNotFoundError:
        print('⚪ Verification report unavailable; verification may not have run or completed.')
        return
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f'⚠️ Unable to read verification report: {cell(str(exc))}')
        return

    print(f'**Automated verification:** {STATUS.get(status, cell(status.upper()))}\n')
    print(f'{cell(reason)}\n')
    counts = Counter(c['status'] for c in checks)
    other = len(checks) - counts['pass'] - counts['fail']
    print(f"**Recorded checks:** {len(checks)} — ✅ {counts['pass']} passed, "
          f"❌ {counts['fail']} failed, {other} other.\n")

    missing = REQUIRED - {c['name'] for c in checks}
    for mandatory, heading in ((True, 'Mandatory checks'), (False, 'Optional diagnostics')):
        print(f'### {heading}\n')
        print('| Test | Result | Detail |\n| --- | --- | --- |')
        for check in checks:
            if check['mandatory'] == mandatory:
                name, status, detail = (check[k] for k in ('name', 'status', 'detail'))
                print(f'| {cell(name)} | {STATUS.get(status, cell(status.upper()))} | {cell(detail)} |')
        if mandatory:
            for name in sorted(missing):
                print(f'| {cell(name)} | ⚪ NOT REPORTED | Missing mandatory check |')
        print()
    print('Optional diagnostics do not determine the automated verification outcome. '
          'See the verification and diagnostics artifacts for full evidence.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('arch', choices=('x86_64', 'aarch64'))
    args = parser.parse_args()
    render(args.report, args.arch)
