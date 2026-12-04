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

"""List the conformance keyword sentences of an AMWA spec at a commit.

Usage: extract.py <spec repo path> <sha>

Prints one block per page in the order of docs/README.md, then any page it does
not link, in file-name order. Each line gives the section, its GitHub and site
anchors, the levels the sentence quotes, and the sentence with links reduced to
their text. Lines marked "item" are list items under a sentence that ends with
a colon; indentation shows nesting. Lines marked "row" are table rows, with
their cells joined by " … ", that quote a keyword or follow such a sentence.
Review the output: sentence splitting is approximate.

Ends with the sentences that use "must", "shall", "should", "required" or
"recommended" in lowercase and no keyword in capitals: all of them if there
are few, otherwise a count for each page and its first few.
"""

import re
import sys

from slugs import FENCE, HEADING, git_ls, git_show, github_anchors, headings, link_text, site_anchors

LEVELS = [
    ('REQUIRED', r'\b(MUST|REQUIRED|SHALL)\b'),
    ('RECOMMENDED', r'\b(SHOULD|RECOMMENDED)\b'),
    ('OPTIONAL', r'\b(MAY|OPTIONAL)\b'),
]
LOWERCASE = re.compile(r'\b(must|shall|should|required|recommended)\b')
LOWERCASE_ALL, LOWERCASE_PER_PAGE = 20, 3
INTERPRETATION = re.compile(r'RFC ?2119|RFC ?8174|BCP ?14|are to be interpreted', re.I)
LIST_ITEM = re.compile(r'^(\s*)([-*+]|\d+\.)\s+(.*)$')
TABLE_SEPARATOR = re.compile(r'^\s*\|?\s*:?-{3,}')
SENTENCE_END = re.compile(r'(?<=[.!?])(?<!\be\.g\.)(?<!\bi\.e\.)\s+(?=[A-Z\0\["(])')


def levels(text):
    return [name for name, pattern in LEVELS if re.search(pattern, text)]


def split_sentences(text):
    # Mask code spans so that a full stop inside one does not end the sentence.
    masked = re.sub(r'`[^`]*`', lambda m: '\0' * len(m.group(0)), text)
    result, start = [], 0
    for m in SENTENCE_END.finditer(masked):
        result.append(text[start:m.start()])
        start = m.end()
    result.append(text[start:])
    return [s.strip() for s in result if s.strip()]


def pages(repo, sha):
    names = git_ls(repo, sha, 'docs')
    readme = git_show(repo, sha, 'docs/README.md') if 'README.md' in names else ''
    order = []
    for target in re.findall(r'\]\(([^)#\s]+\.md)', readme):
        target = target.replace('%20', ' ')
        if target in names and target not in order:
            order.append(target)
    rest = sorted(n for n in names if n.endswith('.md') and n not in order and n != 'README.md')
    return order, rest


def blocks(source):
    """(heading index, indent, text) for each paragraph, list item and table body row.

    The indent is None for a paragraph and 'row' for a table row.
    """
    in_fence = False
    current, indent = [], None
    heading = -1
    lines = source.split('\n') + ['']
    for number, line in enumerate(lines):
        if FENCE.match(line):
            in_fence = not in_fence
            if current:
                yield heading, indent, ' '.join(current)
            current, indent = [], None
            continue
        if in_fence:
            continue
        m = HEADING.match(line)
        item = LIST_ITEM.match(line)
        if m or item or not line.strip() or line.lstrip().startswith(('|', '{:', '<')):
            if current:
                yield heading, indent, ' '.join(current)
            current, indent = [], None
            if m:
                heading += 1
            elif item:
                current, indent = [item.group(3).strip()], len(item.group(1))
            elif line.lstrip().startswith('|') and not TABLE_SEPARATOR.match(line) \
                    and not TABLE_SEPARATOR.match(lines[number + 1]):
                row = [c.strip() for c in line.strip().strip('|').split('|')]
                yield heading, 'row', ' … '.join(c for c in row if c)
            continue
        current.append(line.strip())


def main(repo, sha):
    order, rest = pages(repo, sha)
    if not order:
        print('# No pages linked from docs/README.md, so pages are in file-name order')
    elif rest:
        print(f'# Pages not linked from docs/README.md: {", ".join(rest)}')
    lowercase = {}
    for page in order + rest:
        source = git_show(repo, sha, f'docs/{page}')
        heads = [text for _, text in headings(source)]
        gh, site = github_anchors(source), site_anchors(source)
        print(f'\n## {page}')
        # Indent of the keyword sentence ending with a colon that introduces the current list,
        # -1 for a paragraph.
        intro = None
        for index, indent, text in blocks(source):
            section = heads[index] if index >= 0 else heads[0] if heads else ''
            anchor = (gh[index], site[index]) if index >= 0 else (gh[0], site[0]) if gh else ('', '')
            text = link_text(text)
            if indent == 'row':
                found = levels(text)
                if found or intro is not None:
                    print(f'{section} #{anchor[0]} (site #{anchor[1]}) | row | {",".join(found) or "-"} | {text}')
                continue
            level = -1 if indent is None else indent
            if intro is not None and level <= intro:
                intro = None
            for sentence in split_sentences(text):
                found = levels(sentence)
                if INTERPRETATION.search(sentence):
                    continue
                if not found and LOWERCASE.search(re.sub(r'`[^`]*`', '', sentence)):
                    lowercase.setdefault(page, []).append(f'{section} #{anchor[0]} (site #{anchor[1]}) | {sentence}')
                if found or intro is not None:
                    where = f'{section} #{anchor[0]} (site #{anchor[1]})'
                    kind = 'sentence' if found else f'{"  " * (level // 2)}item'
                    print(f'{where} | {kind} | {",".join(found) or "-"} | {sentence}')
            if text.endswith(':') and levels(text):
                intro = level
    total = sum(len(s) for s in lowercase.values())
    print(f'\n## Lowercase keywords: {total} sentences')
    for page, sentences in lowercase.items():
        shown = sentences if total <= LOWERCASE_ALL else sentences[:LOWERCASE_PER_PAGE]
        print(f'# {page}: {len(sentences)}')
        for sentence in shown:
            print(sentence)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(0 if sys.argv[1:] in (['-h'], ['--help']) else 2)
    main(sys.argv[1], sys.argv[2])
