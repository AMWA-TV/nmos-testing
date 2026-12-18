# Coverage File Template

Replace the angle-bracketed parts. Keep one table per spec page, in the spec's page order.

```markdown
# <SPEC-ID> Conformance Coverage

<Spec given as a specs.amwa.tv URL:>
This maps each conformance keyword sentence in [<SPEC-ID> <version>](<spec link>) (built from <owner>/<repo> `<short spec sha>`, committed on <date>) to the <list of suite IDs> test cases that report a result for it, with permalinks to `<short test sha>`.

<Spec given as a GitHub commit:>
This maps each conformance keyword sentence in [<SPEC-ID> at `<short spec sha>`](<spec link>) (<branch or pull request, if any>) to the <list of suite IDs> test cases that report a result for it, with permalinks to `<short test sha>`.

<One or two sentences on how to read repeated test IDs, if a suite runs the same checks per resource type.>

Following NMOS Testing [Usage - Understanding the Results](https://specs.amwa.tv/nmos-testing/latest/2.0.%20Usage/#understanding-the-results), a non-conforming implementation gets **Fail** for a MUST, MUST NOT or REQUIRED statement, and **Warning** or **Not Implemented** for a SHOULD, SHOULD NOT, RECOMMENDED, MAY or OPTIONAL statement, unless the Assertion column says otherwise. <With a discussion: "Notes link to the earlier discussion in <owner>/<repo>#<n>." Without one, leave this sentence out.>

## Summary

| Applies to | Level | Statements | Covered | Not tested, with a reason | Not tested |
|---|---|---|---|---|---|
| API | REQUIRED (MUST, MUST NOT) | <n> | <n> (<n> partially) | <n> | <n> |
| API | RECOMMENDED (SHOULD, SHOULD NOT) | <n> | <n> (<n> partially) | <n> | <n> |
| API | OPTIONAL (MAY) | <n> | <n> (<n> partially) | <n> | <n> |
| API | Total | <n> | <n> (<n> partially) | <n> | <n> |
| Client | REQUIRED (MUST, MUST NOT) | <n> | <n> (<n> partially) | <n> | <n> |
| Client | RECOMMENDED (SHOULD, SHOULD NOT) | <n> | <n> (<n> partially) | <n> | <n> |
| Client | OPTIONAL (MAY) | <n> | <n> (<n> partially) | <n> | <n> |
| Client | Total | <n> | <n> (<n> partially) | <n> | <n> |
| — | No keyword | <n> | <n> | — | — |
| — | Total | <n> | <n> (<n> partially) | <n> | <n> |

API statements are about the implementation that provides an API, such as a Node, Device or Registry, and Client statements are about clients and Controllers. A row counts once for each level it quotes. A statement counts as not tested with a reason when the discussion or the test code explains why, when this version of the spec makes it untestable, when it is a general NMOS requirement that no suite tests, so the test belongs in the shared test code, or when it is a MAY that permits behaviour no check would reject. A note that only says a statement is not tested doesn't count as a reason, and that row starts "No reason given." <Any other counting decision a reader needs, such as tests whose result is **Manual**.>

## [<Page title>](<page link>)

<details>
<summary><n> statements: <n> covered (<n> partially), <n> not tested with a reason, <n> not tested</summary>

| Spec requirement | Applies to | Suite | Test | Assertion | Notes |
|---|---|---|---|---|---|
| [<Section>](<page link>#<anchor>): "<quoted sentence>" | API | <SUITE-ID> | test_<nn>, test_<nn>–test_<nn> | [L<a>-<b>](<code permalink>#L<a>-L<b>) | |
| [<Section>](<page link>#<anchor>): "<quoted sentence>" | Client | — | — | — | [PR comment][<ref>]: "<quoted reason>" |

</details>

## [<Page title with no statements>](<page link>)

This page has no conformance keyword statements.

## Tested Statements Without a Keyword

<details>
<summary><n> statements: <n> covered</summary>

- [<Page: Section>](<page link>#<anchor>): "<quoted sentence>"
  <SUITE-ID> checks this in test_<nn> at [L<a>-<b>](<code permalink>#L<a>-L<b>).

</details>

[<ref>]: https://github.com/<owner>/<repo>/pull/<n>#issuecomment-<id>
```

## Cell Conventions

- **Disclosure**: each section with rows puts them in `<details>`, so that the file reads as a list of pages and their counts until a reader opens one. The `<summary>` line counts that section's rows in the same way as the Summary table, and leaves out any part that is zero, including "(0 partially)". `verify.py` prints the expected line for each section. Keep the blank lines after `<summary>` and before `</details>`, which GitHub needs to render the table.

- **Spec requirement**: the section link, a colon, and the quoted statement in straight double quotes. `verify.py` reads these.
- **Applies to**: "API" or "Client", for the party the statement requires something of (see the Summary). A statement that requires something of both is split into a row for each.
- **Suite**: the suite ID, or "—" when untested. Use the IDs given to `verify.py --suite`.
- **Test**: list every test ID that reaches the assertion, using `test_<a>–test_<b>` for a range. Use "automatic tests" for the `GenericTest` tests.
- **Assertion**: the line range that produces the result, with a few words where the range alone is unclear, for example "(the `PATCH` URLs have no trailing slash)". Add "(**Fail**)", "(**Warning**)" or another result only when it differs from the convention for the statement's level.
- **Notes**: start with "Partially covered." when only part of the statement is checked, and with "No reason given." for an untested statement without a reason. Quote reasons from the discussion or the code, and link discussion comments with reference-style links defined at the end of the file. For a general NMOS requirement, say that it applies to every API, client or Controller and that no suite tests it.
