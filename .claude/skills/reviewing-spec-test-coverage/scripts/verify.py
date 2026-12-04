# Copyright (C) 2026 Advanced Media Workflow Association
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Check a coverage file against the pinned spec and test commits.

Usage:
  verify.py <coverage file>
    --spec-repo <path> --spec-sha <sha> --spec-url <prefix>
    --tests-repo <path> --tests-sha <sha> --tests-url <prefix>
    --suite <SUITE-ID>=<path> [--suite ...]

--spec-url is the prefix of spec page links: either
https://github.com/<owner>/<repo>/blob/<sha>/docs/ or a specs.amwa.tv base such as
https://specs.amwa.tv/<spec>/<version>/. For the site, anchors are read from the
gh-pages branch of --spec-repo, which must have origin/gh-pages. A version that
is a symlink there, such as latest, is read from its target.
--tests-url is https://github.com/<owner>/<repo>/blob/<sha>/.
Give --suite once for each file that defines a suite's tests, for example again
with the same ID for the class a suite inherits tests from.

Prints the first and last line of each distinct code range for review, and
reports problems: broken code links, test IDs, spec anchors and quotes, an
Applies to cell other than API or Client, undefined or unused reference
links, keywords in the list of statements without a keyword, Summary table
and per-section <summary> counts that differ from the rows, and any
angle-bracketed placeholder left outside code. Exits
with status 1 if any check fails.
"""

import argparse
import re
import sys
from collections import Counter
from urllib.parse import unquote

from slugs import deployed_ids, gh_pages_symlink, git_show, github_anchors, normalize

LEVELS = [
    ('REQUIRED', r'\b(MUST|REQUIRED|SHALL)\b'),
    ('RECOMMENDED', r'\b(SHOULD|RECOMMENDED)\b'),
    ('OPTIONAL', r'\b(MAY|OPTIONAL)\b'),
]
PARTIES = ['API', 'Client']
SUMMARY_ROWS = [(party, level) for party in PARTIES for level, _ in LEVELS + [('Total', None)]] + \
    [('—', 'No keyword'), ('—', 'Total')]
COUNT_KEYS = ['statements', 'covered', 'partially', 'reason', 'not']
DISCLOSURE_TAGS = {'<details>', '</details>', '<summary>', '</summary>'}
CELL_SPLIT = re.compile(r'(?<!\\)\|')
TEST_RANGE = re.compile(r'test_(\d+)\s*[–-]\s*test_(\d+)')

problems = 0


def problem(message):
    global problems
    problems += 1
    print(f'  PROBLEM: {message}')


def cells(row):
    return [c.strip() for c in CELL_SPLIT.split(row.strip().strip('|'))]


def test_ids(text):
    ids = set()
    for a, b in TEST_RANGE.findall(text):
        width = len(a)
        ids |= {f'test_{i:0{width}d}' for i in range(int(a), int(b) + 1)}
    return ids | set(re.findall(r'test_\w+', text))


class Spec:
    def __init__(self, repo, sha, url):
        self.repo, self.sha, self.url = repo, sha, url
        self.site = 'specs.amwa.tv' in url
        self.version = url.rstrip('/').rsplit('/', 1)[1] if self.site else None
        if self.site and gh_pages_symlink(repo, self.version):
            self.version = git_show(repo, 'origin/gh-pages', self.version).strip()
        self.link = re.compile(re.escape(url) + r'([^#)\s]+?)(?:\.md)?/?(?:#([^)\s]+))?(?=\))')
        self.sources, self.anchors = {}, {}

    def source(self, page):
        if page not in self.sources:
            self.sources[page] = git_show(self.repo, self.sha, f'docs/{page}.md')
        return self.sources[page]

    def page_anchors(self, page):
        if page not in self.anchors:
            if self.site:
                self.anchors[page] = deployed_ids(self.repo, self.version, page)
            else:
                self.anchors[page] = set(github_anchors(self.source(page)))
        return self.anchors[page]


def check_code_links(doc, args):
    print('== Code links')
    owner_repo = re.match(r'https://github\.com/([^/]+/[^/]+)/blob/', args.tests_url).group(1)
    for m in re.finditer(r'https://github\.com/' + re.escape(owner_repo) + r'/blob/([0-9a-f]+)/', doc):
        if m.group(1) != args.tests_sha:
            problem(f'code link to another commit: {m.group(1)}')
    files = {}
    count = 0
    pattern = re.escape(args.tests_url) + r'([^#)\s]+)#L(\d+)(?:-L(\d+))?'
    ranges = Counter((m.group(1), int(m.group(2)), int(m.group(3) or m.group(2))) for m in re.finditer(pattern, doc))
    for path, a, b in sorted(ranges):
        if path not in files:
            try:
                files[path] = git_show(args.tests_repo, args.tests_sha, path).split('\n')
            except Exception:
                problem(f'{path} does not exist at the test commit')
                files[path] = None
        lines = files[path]
        if lines is None:
            continue
        count += 1
        if a > b or b > len(lines):
            problem(f'{path}#L{a}-L{b} is out of range ({len(lines)} lines)')
            continue
        first, last = lines[a - 1], lines[b - 1]
        flag = '  <-- starts or ends on a blank line' if not first.strip() or not last.strip() else ''
        cited = f' (cited {ranges[(path, a, b)]} times)' if ranges[(path, a, b)] > 1 else ''
        print(f'  {path.rsplit("/", 1)[-1]} L{a}-L{b}{cited}: {first.strip()[:70]!r} .. {last.strip()[:70]!r}{flag}')
        if flag:
            problem(f'{path}#L{a}-L{b} starts or ends on a blank line')
    print(f'  {count} distinct ranges')


def check_references(doc):
    print('== Reference links')
    defined = set(re.findall(r'^\[([^\]]+)\]:\s', doc, re.M))
    used = set(re.findall(r'\]\[([^\]]+)\]', doc))
    for ref in sorted(used - defined):
        problem(f'reference [{ref}] is not defined')
    for ref in sorted(defined - used):
        problem(f'reference [{ref}] is defined but not used')
    print(f'  {len(used)} references checked')


def check_test_ids(rows, notes, args):
    print('== Test IDs')
    defined = {}
    for suite, path in args.suite:
        source = git_show(args.tests_repo, args.tests_sha, path)
        defined.setdefault(suite, set()).update(re.findall(r'def (test_\w+)\(', source))
    pairs = [(row[2], row[3]) for row in rows if row[2] != '—']
    pairs += notes
    for suite_cell, tests in pairs:
        suites = [s.strip() for s in suite_cell.split(',')]
        unknown = [s for s in suites if s not in defined]
        if unknown:
            problem(f'unknown suite {", ".join(unknown)}')
            continue
        for test in test_ids(tests):
            if not any(test in defined[s] for s in suites):
                problem(f'{test} is not defined in {suite_cell}')
    print(f'  {len(pairs)} cells checked')


def check_anchors(doc, spec):
    print('== Spec anchors')
    count = 0
    for m in spec.link.finditer(doc):
        page, anchor = unquote(m.group(1)), m.group(2)
        try:
            known = spec.page_anchors(page)
        except Exception:
            problem(f'page {page!r} not found')
            continue
        count += 1
        if anchor and unquote(anchor) not in known:
            problem(f'#{anchor} is not an anchor on {page!r}')
    print(f'  {count} links checked')


def check_quotes(quotes, spec):
    print('== Quotes')
    for page, quote in quotes:
        source = normalize(spec.source(page))
        for fragment in (f.strip(' ,;') for f in quote.split('…')):
            if fragment and normalize(fragment) not in source:
                problem(f'not found on {page!r}: {fragment!r}')
    print(f'  {len(quotes)} quotes checked')


def check_placeholders(doc):
    print('== Placeholders')
    in_fence = False
    for number, line in enumerate(doc.split('\n'), 1):
        if line.lstrip().startswith(('```', '~~~')):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for placeholder in re.findall(r'<[^<>\s`][^<>`]*>', re.sub(r'`[^`]*`', '', line)):
            if placeholder not in DISCLOSURE_TAGS:
                problem(f'line {number}: unfilled placeholder or HTML tag {placeholder}')


def page_summary(count):
    def number(n, noun):
        return f'{n} {noun}' if n == 1 else f'{n} {noun}s'
    parts = []
    if count['covered']:
        partially = f' ({count["partially"]} partially)' if count['partially'] else ''
        parts.append(f'{count["covered"]} covered{partially}')
    if count['reason']:
        parts.append(f'{count["reason"]} not tested with a reason')
    if count['not']:
        parts.append(f'{count["not"]} not tested')
    return f'{number(count["statements"], "statement")}: {", ".join(parts)}'


def summary_numbers(text):
    if text == '—':
        return 0, 0
    m = re.match(r'(\d+)(?: \((\d+) partially\))?$', text)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2) or 0)


def check_counts(doc, rows, no_keyword, sections, summaries):
    print('== Counts')
    counted = Counter()
    pages = {}
    for row, section in zip(rows, sections):
        quote_match = re.search(r'"(.*)"', row[0])
        quote = quote_match.group(1) if quote_match else ''
        party, suite, assertion, note = row[1], row[2], row[4], row[5]
        if party not in PARTIES:
            problem(f'Applies to is {party!r}, not {" or ".join(PARTIES)}: {quote[:60]!r}')
        manual = ('**Manual**' in assertion or '**Manual**' in note) and not note.startswith('Partially covered.')
        if suite != '—' and not manual:
            kind = 'covered'
            if note.startswith('No reason given.'):
                problem(f'covered row starts "No reason given.": {quote[:60]!r}')
        elif note.startswith('No reason given.'):
            kind = 'not'
        elif note:
            kind = 'reason'
        else:
            problem(f'untested row has no note: {quote[:60]!r}')
            kind = 'not'
        found = [name for name, pattern in LEVELS if re.search(pattern, quote)]
        if not found:
            problem(f'row quotes no keyword: {quote[:60]!r}')
        keys = ['statements', kind]
        if kind == 'covered' and note.startswith('Partially covered.'):
            keys.append('partially')
        page = pages.setdefault(section, Counter())
        for level in found:
            for key in keys:
                counted[(party, level, key)] += 1
                page[key] += 1
    for section, n in no_keyword.items():
        pages[section] = Counter(statements=n, covered=n)
    no_keyword = sum(no_keyword.values())
    counted[('—', 'No keyword', 'statements')] = counted[('—', 'No keyword', 'covered')] = no_keyword
    for section, count in pages.items():
        expected = page_summary(count)
        if section not in summaries:
            problem(f'{section!r} has no <summary> line; expected "{expected}"')
        elif summaries[section] != expected:
            problem(f'{section!r} <summary> says "{summaries[section]}", rows give "{expected}"')
    for key in COUNT_KEYS:
        for party in PARTIES:
            counted[(party, 'Total', key)] = sum(counted[(party, level, key)] for level, _ in LEVELS)
        counted[('—', 'Total', key)] = sum(counted[(party, 'Total', key)] for party in PARTIES) + \
            counted[('—', 'No keyword', key)]

    table = {}
    for line in doc.split('\n'):
        row = cells(line) if line.startswith('|') else []
        if len(row) == 6:
            for party, level in SUMMARY_ROWS:
                if row[0] == party and row[1].startswith(level):
                    table[(party, level)] = row[2:]
    for party, level in SUMMARY_ROWS:
        name = f'{party} {level}' if party != '—' else level
        expected = tuple(counted[(party, level, key)] for key in COUNT_KEYS)
        print(f'  {name}: statements {expected[0]}, covered {expected[1]} ({expected[2]} partially), '
              f'with a reason {expected[3]}, not tested {expected[4]}')
        if (party, level) not in table:
            problem(f'Summary table has no {name} row')
            continue
        statements, covered, reason, not_tested = (summary_numbers(c) for c in table[(party, level)])
        if None in (statements, covered, reason, not_tested):
            problem(f'cannot read the Summary {name} row')
            continue
        actual = (statements[0], covered[0], covered[1], reason[0], not_tested[0])
        if actual != expected:
            problem(f'Summary {name} row says {actual}, rows give {expected}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('coverage')
    for name in ['spec-repo', 'spec-sha', 'spec-url', 'tests-repo', 'tests-sha', 'tests-url']:
        parser.add_argument(f'--{name}', required=True)
    parser.add_argument('--suite', action='append', required=True, type=lambda s: tuple(s.split('=', 1)))
    args = parser.parse_args()
    doc = open(args.coverage, encoding='utf-8').read()
    spec = Spec(args.spec_repo, args.spec_sha, args.spec_url)

    rows, sections, quotes, notes = [], [], [], []
    no_keyword, summaries = Counter(), {}
    section = None
    for line in doc.split('\n'):
        if line.startswith('## '):
            section = line[3:].strip()
        elif line.startswith('<summary>'):
            summaries[section] = re.sub(r'</?summary>', '', line).strip()
        elif line.startswith('| ['):
            row = cells(line)
            if len(row) != 6:
                problem(f'row does not have 6 cells: {line[:60]!r}')
                continue
            rows.append(row)
            sections.append(section)
            link = spec.link.search(row[0])
            quote = re.search(r'"(.*)"', row[0])
            if link and quote:
                quotes.append((unquote(link.group(1)), quote.group(1)))
            else:
                problem(f'cannot read the spec link and quote: {line[:60]!r}')
        elif line.startswith('- ['):
            link = spec.link.search(line)
            quote = re.search(r'"(.*)"', line)
            if link and quote:
                quotes.append((unquote(link.group(1)), quote.group(1)))
                no_keyword[section] += 1
                if any(re.search(pattern, quote.group(1)) for _, pattern in LEVELS):
                    problem(f'statement listed as without a keyword quotes one: {quote.group(1)[:60]!r}')
        else:
            m = re.match(r'\s+(\S+(?:, \S+)*) checks this in (.*?) at \[', line)
            if m:
                notes.append((m.group(1), m.group(2)))

    check_code_links(doc, args)
    check_test_ids(rows, notes, args)
    check_anchors(doc, spec)
    check_references(doc)
    check_quotes(quotes, spec)
    check_counts(doc, rows, no_keyword, sections, summaries)
    check_placeholders(doc)
    print(f'== {problems} problems')
    sys.exit(1 if problems else 0)


if __name__ == '__main__':
    main()
