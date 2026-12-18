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

"""Heading anchors as GitHub and specs.amwa.tv make them, conformance keyword levels, and spec source helpers."""

import re
import subprocess
import unicodedata
from urllib.parse import unquote

HEADING = re.compile(r'^(#{1,6})\s+(.*?)\s*#*\s*$')
FENCE = re.compile(r'^\s*(```|~~~)')
LEVELS = [
    ('REQUIRED', r'\b(MUST|REQUIRED|SHALL)\b'),
    ('RECOMMENDED', r'\b(SHOULD|RECOMMENDED)\b'),
    ('OPTIONAL', r'\b(MAY|OPTIONAL)\b'),
]


def levels(text):
    return [name for name, pattern in LEVELS if re.search(pattern, text)]


def git_show(repo, sha, path):
    return subprocess.run(['git', '-C', repo, 'show', f'{sha}:{path}'],
                          capture_output=True, text=True, check=True).stdout


def git_ls(repo, sha, path):
    out = subprocess.run(['git', '-C', repo, 'ls-tree', '-z', '--name-only', f'{sha}:{path}'],
                         capture_output=True, text=True, check=True).stdout
    return [name for name in out.split('\0') if name]


def link_text(text):
    """Replace markdown links with their text, as the coverage file quotes them."""
    text = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'\[([^\]]*)\]\[[^\]]*\]', r'\1', text)
    return text


def normalize(text):
    """Spec source with links reduced to their text, escapes removed and whitespace collapsed."""
    text = link_text(text)
    text = re.sub(r'\\([\\`*_{}\[\]()#+\-.!|])', r'\1', text)
    return re.sub(r'\s+', ' ', text)


def heading_text(raw):
    text = link_text(raw)
    text = re.sub(r'<[^>]+>', '', text)
    return re.sub(r'\{:[^}]*\}', '', text).strip()


def github_slug(text):
    text = heading_text(text).replace('`', '').lower()
    text = re.sub(r'[^\w\- ]', '', text)
    return text.replace(' ', '-')


def site_slug(text):
    text = unicodedata.normalize('NFKD', heading_text(text).replace('`', ''))
    text = text.encode('ascii', 'ignore').decode('ascii')
    text = re.sub(r'[^\w\s-]', '', text).strip().lower()
    return re.sub(r'[-\s]+', '-', text)


def headings(source):
    """(level, text) for each heading outside code fences."""
    result = []
    in_fence = False
    for line in source.split('\n'):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            m = HEADING.match(line)
            if m:
                result.append((len(m.group(1)), m.group(2)))
    return result


def anchors(source, slug, separator):
    """Anchor for each heading, numbering repeats as GitHub (-1) or the site (_1) does."""
    seen = {}
    result = []
    for _, text in headings(source):
        base = slug(text)
        if base in seen:
            seen[base] += 1
            result.append(f'{base}{separator}{seen[base]}')
        else:
            seen[base] = 0
            result.append(base)
    return result


def github_anchors(source):
    return anchors(source, github_slug, '-')


def site_anchors(source):
    return anchors(source, site_slug, '_')


def gh_pages_symlink(repo, path):
    """Whether path on the spec repository's gh-pages branch is a symlink, such as latest."""
    out = subprocess.run(['git', '-C', repo, 'ls-tree', 'origin/gh-pages', path],
                         capture_output=True, text=True, check=True).stdout
    return out.startswith('120000 ')


def deployed_ids(repo, version, page):
    """id attributes of a page as deployed to the spec repository's gh-pages branch."""
    html = git_show(repo, 'origin/gh-pages', f'{version}/{unquote(page)}/index.html')
    return set(re.findall(r'id="([^"]+)"', html))
