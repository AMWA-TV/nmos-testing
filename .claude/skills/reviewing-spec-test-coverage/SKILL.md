---
name: reviewing-spec-test-coverage
description: Maps every conformance keyword statement (MUST, SHOULD, MAY and so on) in an AMWA NMOS specification to the nmos-testing test cases that report a result for it, and writes a coverage file with permalinks, reasons for untested statements, and a summary table. Use when the user asks for a conformance or coverage review of one or more nmos-testing suites against an AMWA specification.
disable-model-invocation: true
---

# Reviewing nmos-testing Coverage of an AMWA Specification

The output is a markdown file with one table per spec page and a summary of the counts. Each row quotes one statement and names the test and the line that reports a result for it, or says why it is not tested:

| Spec requirement | Applies to | Suite | Test | Assertion | Notes |
|---|---|---|---|---|---|
| [Content Types](https://specs.amwa.tv/is-05/v1.1.x/APIs/#content-types): "All APIs MUST provide a JSON representation signalled via `Content-Type: application/json` headers." | API | IS-05-01 | automatic tests | [L369-371](https://github.com/AMWA-TV/nmos-testing/blob/f9081dd11e5cd9cee45b780fe3b55275248017df/nmostesting/GenericTest.py#L369-L371) | As in other suites. |

The workflow reads both repositories at pinned commits, so the result does not depend on what is checked out. A separate report to the user lists problems found on the way. The scripts are in this skill's `scripts/` directory.

## Inputs

Ask the user for any input that is missing:

1. **Spec**, in one of two forms. The form decides the spec links (see Links).
   - A GitHub repository and commit, for example `AMWA-TV/is-05@<sha>`.
   - A specs.amwa.tv URL, for example `https://specs.amwa.tv/is-05/v1.1.x/`.
2. **Test suites**: the repository and commit, for example `AMWA-TV/nmos-testing@<sha>`, and one or more suite files, for example `nmostesting/suites/IS0502Test.py`.
3. **Discussion** (optional): a pull request whose comments explain why some statements are untested. It is a source of reasons, so that the coverage file does not need them added by hand afterwards. It is not something to review.
4. **Output path** for the coverage file.

Read [nmos-testing.md](nmos-testing.md) before mapping tests. Use [template.md](template.md) for the output.

The workflow writes only the coverage file and scratch files beside it. The commands are `git show`, `git log`, `git grep`, `git ls-tree`, `git branch -r`, `gh api` GET requests and the bundled scripts, which run `git show` and `git ls-tree`. They change nothing and need no elevated permissions. The exception is `git fetch`, used only when a commit is not in the local clone (step 1): it adds objects and remote-tracking branches to the clone, and may need network access that a sandbox does not allow.

## Definitions

**Statement.** A sentence in the spec's `docs/` that contains a conformance keyword, or one item of a list that a keyword introduces. Each statement gets a row. Skip the sentence that says how to interpret the keywords, which every spec has.
- Split rows whenever outcomes differ, even at the same level. Split a sentence by level, for example a tested MUST and an untested MAY in one sentence, and split adjacent sentences, for example a tested MUST on version strings and an untested MUST on version parsing.
- When a keyword introduces a list of separate requirements, for example "the Controller MUST allow the User to: set the `label`, …", give each item its own row, quoting the keyword with `…`. A row that quotes part of a sentence, for one of two MUSTs or one item of a list, marks each omitted part with `…`.
- Treat a table that a keyword sentence introduces in the same way as a list, with one row for each table row, and quote the cells joined by `…`. A table row that contains a keyword is a statement in itself.
- An item that permits rather than requires, in a list that a MUST introduces, counts at the list's level. Give it a reason as for a MAY (the fourth kind in Reason).
- A nested list that qualifies one statement, for example "MUST support … each with:" followed by the properties each one has, stays in that statement's row.
- A requirement repeated on another page is a separate statement on each page. Report the repetition in step 8, especially when the copies differ.
- A statement that requires conformance to another page or section, for example "Controllers MUST adhere to the Client Side Implementation Notes", is a statement too. Its coverage follows the rows for that page, so name them in the note.
- `docs/README.md` is the index, and gets no section.

**Applies to.** The party a statement requires something of. "API" is the implementation that provides an API, such as a Node, Device or Registry. "Client" is a client or Controller. Split a statement that requires something of both into a row for each.

**Level.** REQUIRED covers MUST, MUST NOT, REQUIRED, SHALL and SHALL NOT. RECOMMENDED covers SHOULD, SHOULD NOT and RECOMMENDED. OPTIONAL covers MAY and OPTIONAL. A row counts once for each level it quotes, so a row with two MUSTs counts once. Keywords count only in capitals. A sentence that states a requirement with a lowercase "must", "should" or "may", as older specs sometimes do, is a statement without a keyword if a test reports a result for it, and the result convention applies at the level of its lowercase keyword.

**Result convention.** A non-conforming implementation gets **Fail** for a REQUIRED-level statement, and **Warning** or **Not Implemented** for a RECOMMENDED-level or OPTIONAL-level statement. The coverage file marks each exception, even when another statement justifies it, and names that statement in the note. A test that reports anything but **Pass** for behaviour the spec permits is not an exception but a test that looks wrong: explain it in the note and report it in step 8.

**Covered.** A test reports a result for the statement.
- A MAY is covered only when a test checks the permitted behaviour. Either a test would otherwise reject the behaviour, or a test checks the form the behaviour takes. Examples of the first are a completeness check that would fail on any missing resource but exempts the types the MAY lets an API leave out, and a check that accepts any of several matching entries where a stricter check would require exactly one. An example of the second is a check that a permitted rejection uses the required status code. A test that rejects the permitted behaviour also covers the MAY, but it looks wrong (see Result convention).
- **Partially covered** means the test checks only part of the statement: only some items of a nested list, or only some of the resource types or cases that the statement covers, for example one resource type for "for each resource of a supported type". A suite that samples resources but checks every type is not partial. Nor is a test that picks one of the cases at random on each run, so that repeated runs check them all; say so in the note.

**Reason.** Why a statement is untested or only partly tested, or why its test belongs elsewhere. There are four kinds:
1. The discussion or a comment in the test code gives it, such as a limitation of the test tool.
2. The spec version makes the statement untestable, such as version parsing when only one version of the API exists, or values the spec gives only as examples.
3. The statement is a general NMOS requirement on every API, client or Controller, and no suite tests it, so the test belongs in the shared test code (`GenericTest`, the mocks or `ControllerTest`). Check the shared code and the other suites at the pinned commit before saying so, and name what you checked.
4. The statement is a MAY that permits behaviour no check would reject, for example "Other HTTP resources MAY be presented on the same port", or "`debug` MAY be `null`" when the error schema allows `null`. Name the check that accepts the behaviour, or say that no request reaches it.

When more than one kind applies, give each. A note that only says a level is not tested, such as "SHOULD statements are not tested", is not a reason. Neither is a description of the test setup for a requirement specific to this spec.

**Statement without a keyword.** A sentence with no keyword that a test reports a result for, on any page and about any party. Include it only if the test would fail when the sentence is false, not every sentence a test touches.

## Workflow

Copy this checklist and track progress:

```
- [ ] 1. Pin the sources
- [ ] 2. Extract the statements
- [ ] 3. Map statements to assertions
- [ ] 4. Collect reasons
- [ ] 5. Write the coverage file
- [ ] 6. Count and summarize
- [ ] 7. Verify
- [ ] 8. Report findings
```

**1. Pin the sources.** Read files at the given commits with `git show <sha>:<path>`. Fetch only when a commit is not in the local clone. Do not read the working tree or a rendered page. Use full SHAs in links, and take every line number from the test commit. After any new commit, recompute line numbers from the file rather than mapping old ones.

For a specs.amwa.tv URL, find the commit the site was built from: `git log -1 --format=%s origin/gh-pages -- <version>/` gives a message of the form `Deployed <short sha> to <branch>`. An alias such as `latest` is a symlink on `gh-pages`, so `git log` finds nothing for it: `git show origin/gh-pages:latest` names the version directory to use instead. Pin the spec to that commit, and record the commit's own date (`git log -1 --format=%cs <sha>`), not the date of the deploy.

**2. Extract the statements.** Run `python3 scripts/extract.py <spec repo> <sha>`. It lists each keyword sentence, and the items and table rows that a keyword introduces, with section, anchors and levels. Pages come in the order that `docs/README.md` links them, then any page it does not link, in file-name order; use that order in the coverage file, and report the unlinked pages in step 8. It ends with the sentences that use "must", "shall", "should", "required" or "recommended" only in lowercase; note those that read as requirements for step 8. It leaves out lowercase "may" and "optional", which are common in ordinary prose, so find the sentences that use those as requirements by reading the page. Its sentence splitting is approximate, so read each page alongside it, and apply the row rules in Definitions. Quote each statement as in the source, shortening with `…`. Keep code spans in backticks, and replace each markdown link with its text, because the spec's relative links break in the coverage file. Note the statements without a keyword for the last section of the file.

**3. Map statements to assertions.** For each statement, find the test IDs and the line that produces the result: the `test.FAIL(...)`, `test.WARNING(...)` or similar, returned or raised. These are often in a shared helper, so follow the call chain to it, including the requirement level the caller passes.
- Include the automatic tests described in nmos-testing.md, and the tests a suite inherits from another suite class, under the IDs that class defines.
- Map client statements, including those on the shared APIs pages, to the Controller suite, not to the automatic tests. When the spec has no Controller suite, its own client statements are not tested, with no reason given, unless a reason of one of the four kinds applies. The general NMOS requirements in nmos-testing.md keep the third kind of reason.
- When tests in more than one suite report a result for a statement, list every suite in the Suite cell, separated by commas, and name each test's suite in the Test cell, for example `test_02 (IS-08-01), test_01 (IS-08-02)`.
- Record which result a non-conforming implementation gets, and note each exception to the result convention.

**4. Collect reasons** of the four kinds in Definitions. Find them in the test code, and in the discussion if there is one:
- Read the pull request's issue comments and reviews (`gh api repos/<owner>/<repo>/issues/<n>/comments` and `.../pulls/<n>/reviews`). Read the inline review comments (`.../pulls/<n>/comments`) only for reasons about specific lines.
- Before reading comment bodies, list each comment's ID, author and first line. Skip any comment that is a coverage table, for example one headed "… Conformance Coverage" or containing a table with a Spec requirement column, and any review that goes through the keywords in prose. Read those only for reasons, and do not take their mapping of statements to tests or their counts.
- Use a reason only if it still holds at the pinned commits. A comment can name a gap that a later commit has closed. Quote only the parts that hold.

**5. Write the coverage file** from template.md, with one table per spec page in page order, each in `<details>` under the page heading. For a page with no statements, keep the heading and say so in one sentence.
- **Untested:** write "—" in the Suite, Test and Assertion cells. Start the note "No reason given." when there is no reason, and keep any note that is not a reason after it.
- **Manual:** for a test whose result is **Manual**, fill in the suite, the test ID and its line. When another test checks part of the statement automatically, the row is partially covered.
- **Partially covered:** start the note "Partially covered." and give the reason. Without a reason, say what is checked and what is not, naming any nested-list items that are not checked.
- **Exception to the result convention:** mark it in the Assertion cell, for example "(**Fail**)" on a SHOULD or "(**Warning**)" on a MUST. Do not mark rows that follow the convention.

**6. Count and summarize.** Fill in each section's `<summary>` line and the Summary table, counting each statement under its Applies to party, at each level it quotes, in one column: Covered, with partial coverage in brackets ("35 (6 partially)"); Not tested, with a reason, which includes tests whose result is **Manual**; or Not tested, for rows that start "No reason given." Write "—" for a zero count. Statements without a keyword have their own row and count as covered.

**7. Verify.** Run `python3 scripts/verify.py --help` for its arguments, then run it on the file. Give `--suite` once for each file that defines a suite's tests, including the class it inherits tests from. It checks the code links, test IDs, spec anchors, reference links, quotes, and the counts in the Summary table and each `<summary>` line, and looks for unfilled placeholders. It prints the first and last line of each distinct code range. Read those lines to confirm each range is the intended one, because a script cannot judge intent. Fix each problem it reports and run it again.

**8. Report findings** to the user separately from the file:
- Mismatches between the spec and the suite, for example a statement the spec now makes a MUST that the suite still tests as a SHOULD.
- Requirements the spec repeats on more than one page, and any differences between the copies.
- Sentences that read as requirements but use a keyword only in lowercase, and the result any test gives them. When there are more than about ten, give the count for each page and a few examples.
- Results stricter or weaker than the convention, and tests that look wrong, such as severities that are the wrong way round.
- Statements untested with no reason given, API statements first. Summarize client statements untested because the spec has no Controller suite in one line.
- Discussion comments whose reasons no longer hold at the pinned commits, one line each, and any coverage table that was skipped. Do not review the rest of the discussion.
- Broken links within the spec, and pages that `docs/README.md` does not link.

Do not change the suites or the discussion to resolve these unless the user asks. Pushing, opening a pull request, and posting or editing a comment each need the user's explicit OK.

## Links

- **Spec given as a GitHub commit**: link pages as `https://github.com/<owner>/<repo>/blob/<sha>/docs/<Page>.md#<anchor>`, and the spec as a whole as `https://github.com/<owner>/<repo>/tree/<sha>/docs`. Encode spaces in page names as `%20`. Anchors follow GitHub's rules.
- **Spec given as a specs.amwa.tv URL**: link pages as `<base>/<Page>/#<anchor>`, encoding spaces as `%20`. Anchors are the deployed `id`s, which differ from GitHub's, for example `#error-codes-responses` rather than `#error-codes--responses`. `extract.py` gives both.
- For a statement before the page's first section heading, link the page title's anchor.
- **Test code**: `https://github.com/<owner>/<repo>/blob/<sha>/<path>#L<a>-L<b>`. If `git branch -r --contains <sha>` shows no branch on that repository, tell the user that the links resolve only once the commit is pushed.

## Writing

- Write for readers of the coverage file, who may not have seen the discussion. Quote reasons with links rather than paraphrasing them.
- State what each test does at the pinned commit. Do not narrate the commit history in the introduction.
- Name results as the nmos-testing web UI and Usage page show them, in bold: **Pass**, **Fail**, **Warning**, **Not Implemented**, **Not Applicable**, **Manual**, **Could Not Test**, **Test Disabled**. Keep `test.FAIL(...)` and similar for code only. Conformance keywords stay in capitals and are not bold.
