# nmos-testing and AMWA Specification Details

## Results

`TestStates` in `nmostesting/TestResult.py` has these display names:

| Call | Shown as |
|---|---|
| `test.PASS` | **Pass** |
| `test.WARNING` | **Warning** |
| `test.FAIL` | **Fail** |
| `test.MANUAL` | **Manual** |
| `test.NA` | **Not Applicable** |
| `test.OPTIONAL` | **Not Implemented** |
| `test.DISABLED` | **Test Disabled** |
| `test.UNCLEAR` | **Could Not Test** |

Tests raise `NMOSTestException(test.X(...))` from helpers, or return `test.X(...)`. Cite the raise or return line. A `test.X(...)` call that is neither returned nor raised, nor passed on, reports nothing, so the statement it is meant to check is not tested. Report it in step 8 as a test that looks wrong.

A suite can inherit tests by subclassing another suite class, for example `IS1401Test` subclasses `MS0501Test` and runs its `test_ms05_*` tests.

The nmos-testing docs define the results in `docs/2.0. Usage.md`, under Understanding the Results (`https://specs.amwa.tv/nmos-testing/latest/2.0.%20Usage/#understanding-the-results`):
- **Fail**: a required feature is implemented incorrectly.
- **Warning**: the API responds or is configured in a way that is not recommended.
- **Not Implemented**: a recommended or optional feature is not implemented.

A suite helper can report a `(valid, message)` pair, where valid with a non-empty message means a lesser problem. Check that the caller maps the two cases to the right severities.

## Automatic Tests

Each suite subclasses `GenericTest` (`nmostesting/GenericTest.py`). For every API that has RAML, `GenericTest.basics()` adds automatic tests named `auto_<api>_N`. A suite constructed with `disable_auto=True` runs none of them. The flag comes from the suite's `"disable_auto": True` entry in `TEST_DEFINITIONS` in `nmostesting/NMOSTesting.py`, not from its class, so subclassing `ControllerTest` does not set it. Controller suites and a few others, for example IS-09-02, have that entry. Check with `git grep -n disable_auto <sha> -- nmostesting/NMOSTesting.py`. Cite their lines in `GenericTest.py` at the test commit.

- **Base paths.** `do_test_base_path` requests `/x-nmos` and `/x-nmos/<api>`, and checks for a JSON array containing the next path segment. The base URL before `/x-nmos` is not checked, so other resources there are allowed.
- **Read resources.** These are every `get`, `head` and `options` resource in the RAML (`Specification.get_reads`), checked by `check_api_resource`:
  - the response code;
  - CORS headers (`check_CORS`);
  - a pre-flight `OPTIONS` request for each resource with `options` in the RAML;
  - for responses with a body, `check_response`: Content-Type `application/json` and the RAML schema.
- **Requests** from `TestHelper.do_request` send no `Accept` header. So the Content-Type check also covers "the default content type in the absence of any requested alternative".
- **Error body.** `do_test_404_path` requests an invalid path, and `check_error_response` checks the error schema. A `code` that does not match the HTTP status reports **Fail**.
- **CORS.** `check_CORS` requires `Access-Control-Allow-Origin` on every response. On pre-flight responses it also requires `Access-Control-Allow-Methods`, listing the RAML methods, and `Access-Control-Allow-Headers`, including `Content-Type`. It does not check header values.

The shared API pages (APIs, APIs: Server Side Implementation Notes, APIs: Client Side Implementation Notes) mostly map to these automatic tests. Say "As in other suites" in the note.

No suite tests these general NMOS requirements. Each is a general-requirement reason (the third kind in SKILL.md Definitions), not a gap in the suite under review. Check each one at the pinned commit against `GenericTest`, the mocks, `ControllerTest` and the Controller suites, for example IS-04-04 and IS-05-03.
- Trailing slashes in a client's request URLs. `ControllerTest` checks only the URLs of IS-05 `PATCH /staged` requests, so for any other API this remains a general requirement that no suite tests.
- Redirects (`301`, trailing-slash variants), for servers and for Controllers. `do_request` follows redirects, so a check never sees a `301` and cannot test whether one is sent or handled. The mock Node never sends one.
- A Controller's handling of ranges of response codes, and its explicit handling of particular codes. The mocks send only the error codes particular tests need.
- A Controller supporting multiple versions of the NMOS APIs at the same time.
- The IS-04 Common Keys requirements for Controllers, such as tolerating URNs that have not yet been defined.
- Persistent TCP connections.
- A Controller preferring a Query API WebSocket subscription. IS-04-04 accepts either the REST Query API or a subscription.
- The CORS headers that the spec gives as examples, beyond those `check_CORS` requires.

## Controller Suites

Controller suites are the suites that subclass `ControllerTest` (`nmostesting/ControllerTest.py`), for example `IS0503Test.py`. Find them with `git grep -l ControllerTest <sha> -- nmostesting/suites`. The file name does not tell you: IS-04-02 and IS-05-02, for example, are not Controller suites. Controller suites use the Testing Façade. The test asks the user, through the façade, to act in the Controller. Mock services in `nmostesting/mocks/` (`Node.py`, `Registry.py`) record the Controller's requests, and the test asserts on those. A statement is untested when the mock never creates the condition. For example, the mock Node's routes use `strict_slashes=False`, so it never sends a `301`. Cite the mock's lines as well as the suite's.

## Spec Repositories

- AMWA specs are at `AMWA-TV/<spec>`, for example `AMWA-TV/is-05`. Pages are in `docs/`, named like `APIs - Server Side Implementation.md`, and `docs/README.md` lists them in order. Page names contain spaces, so list them with `git ls-tree -z --name-only <sha> docs/` and split on NUL; splitting on whitespace silently drops pages. RAML and schemas are in `APIs/`.
- specs.amwa.tv builds each branch and tag from the spec repository's `gh-pages` branch: `https://specs.amwa.tv/<spec>/<branch-or-tag>/<Page>/`, for example `https://specs.amwa.tv/is-05/v1.1.x/APIs%20-%20Server%20Side%20Implementation/`. Each deploy commit's message names the source commit.
- The legacy `.../branches/<branch>/docs/*.html` and `.../releases/<tag>/docs/*.html` URLs are redirect pages. Follow the link they show.
- Suites link to the spec with `self.spec_link(...)` or similar helpers. Those links can use the legacy form.
