# Mastodon Media Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A static page that shows media posts from chosen Mastodon hashtags and accounts, one post per screen, with one-click excludes.

**Architecture:** One classic script (`app.js`) reads one Mastodon server's public API from the browser. Pure filter functions feed a small merging feed, which feeds a vertical scroll-snap viewer. Settings live in `localStorage`.

**Tech Stack:** Plain HTML, CSS and JavaScript. Tests: pytest and Playwright (Python), run through `uv`, driving Chromium against a fake server.

**Spec:** `docs/superpowers/specs/2026-12-15-mastodon-media-viewer-design.md`

## Global Constraints

- No framework, build step, backend or runtime dependency. Everything must work from `file://`, so `app.js` is a classic script (no `import`/`export`).
- Top-level functions in `app.js` are plain globals; tests call them with `page.evaluate`.
- Text from the API goes in through `textContent` or element properties, never as HTML.
- Default server `mastodon.social`; `limit=40`; at most 5 hashtags per request.
- Simplicity first. If a step seems to need more machinery than described, stop and ask.
- Commit messages end with the Claude co-author line.
- Test command, called **`TEST`** below: `uv run --no-project --with pytest --with playwright pytest -q`

## Review Focus

1. Typing `#Zürich`: servers store it as `zurich` (verified), so the exclude must still match. → Task 1
2. The connection drops mid-browse: keep the place and loaded posts, and let Retry continue from there. → Tasks 2, 3
3. Filters change while posts are loading: results of the old request never appear. → Task 4
4. Saved settings are damaged, or storage is blocked: start with defaults, don't crash. → Task 4
5. The server field gets a pasted URL, or a site that isn't Mastodon: clean up the first, explain the second. → Tasks 2, 4

## Files

| File | Responsibility |
|---|---|
| `index.html` | Static skeleton: header with filter panel and notice, `<main id="feed">` |
| `style.css` | All styling |
| `app.js` | In order: filter logic, API and feed, settings, viewer, filter panel, start-up |
| `tests/conftest.py` | Fake Mastodon server and `app` page fixture |
| `tests/test_filters.py`, `test_feed.py`, `test_viewer.py`, `test_panel.py` | One per task 1–4 |
| `README.md` | What it is, how to open it, how to run tests |

---

### Task 1: Filter logic and test harness

**Files:** Create `index.html` (loads `style.css` and `app.js`, has `<main id="feed">`), empty `style.css`, `app.js`, `tests/conftest.py`, `tests/test_filters.py`, `.gitignore` (`__pycache__/`, `.pytest_cache/`, `.superpowers/`).

**Interfaces (produces):**
- A filter is `{type: 'tag'|'account'|'text', value: string}`.
- `tagKey(name: string) -> string`: lower case, accents removed (NFD, strip `̀-ͯ`, NFC; also ß→ss, ø→o, æ→ae).
- `parseFilter(input: string, server: string) -> filter | null`
- `filterLabel(filter) -> string`: `#lichen`, `@ana@pixelfed.social`, `"giveaway"`
- `sameFilter(a, b) -> boolean`: tags compare by `tagKey`
- `fullAcct(account, server) -> string`: lower case; adds `@server` when `account.acct` has no domain
- `plainText(html: string) -> string`
- `stripTrailingTags(text: string) -> string`
- `isExcluded(post, excludes: filter[], server) -> boolean`
- Fixtures: `server` (`FakeServer`) and `app` (Playwright page with `index.html` open).
  - `server.add(tags=['lichen'], acct='ana@example.com', text='<p>hi</p>', media=1, kind='image', **overrides) -> dict` adds a post older than all earlier ones, with numeric string ids and Mastodon's field names.
  - `server.fail: dict[str, int | 'abort' | 'html']` makes any request whose URL contains the key fail that way.
  - `server.requests: list[str]` records API URLs. `server.hold(substring)` delays matching requests until `server.release()`.
  - It answers the tag, account lookup and account statuses endpoints, honouring `any[]`, `max_id` and `limit`. Unknown accounts get 404. Media URLs get a small SVG.
  - Chromium path: `shutil.which('chromium')`, otherwise Playwright's default.
  - `app` fails the test on any uncaught page error.

- [ ] **Step 1: Write the fixtures and failing tests**

```python
P = "mastodon.social"

@pytest.mark.parametrize("raw,want", [
    ("#Lichen", {"type": "tag", "value": "lichen"}),
    (" #Zürich ", {"type": "tag", "value": "zürich"}),
    ("@Ana@Pixelfed.social", {"type": "account", "value": "ana@pixelfed.social"}),
    ("@ana", {"type": "account", "value": "ana@mastodon.social"}),
    ("Give  away", {"type": "text", "value": "give away"}),
    ("", None), ("#", None), ("#two words", None), ("@", None), ("@a@b@c", None),
])
def test_parse_filter(app, raw, want):
    assert app.evaluate("([r, s]) => parseFilter(r, s)", [raw, P]) == want

# kind, value, post overrides, expected
@pytest.mark.parametrize("kind,value,post,want", [
    ("tag", "lichen", dict(tags=["Lichen"]), True),
    ("tag", "lichen", dict(tags=["lichens"]), False),
    ("tag", "zürich", dict(tags=["zurich"]), True),
    ("account", "ana@mastodon.social", dict(acct="Ana"), True),
    ("account", "ana@mastodon.social", dict(acct="ana@other.example"), False),
    ("text", "cat", dict(text="<p>On vacation</p>"), False),
    ("text", "cat", dict(text="<p>My CAT.</p>"), True),
    ("text", "give away", dict(text="<p>give<br>away</p>"), True),
    ("text", "über", dict(text="<p>darüber</p>"), False),
    ("text", "über", dict(text="<p>Über uns</p>"), True),
    ("text", "c++", dict(text="<p>I like c++ a lot</p>"), True),
    ("text", "spider", dict(spoiler_text="Spider!"), True),
    ("text", "spider", dict(description="a spider on moss"), True),
])
def test_is_excluded(app, server, kind, value, post, want): ...

def test_plain_text_keeps_breaks_and_drops_markup(app):
    html = '<p>One<br>two &amp; <a href="x">three</a></p><p>Four</p><script>bad()</script>'
    assert app.evaluate("h => plainText(h)", html) == "One\ntwo & three\n\nFour"

def test_strip_trailing_tags(app):
    f = lambda t: app.evaluate("t => stripTrailingTags(t)", t)
    assert f("Nice #moss today\n\n#a #Über_b\n#c") == "Nice #moss today"
    assert f("#only #tags") == ""
```

`description` sets the image description.

- [ ] **Step 2:** Run `TEST tests/test_filters.py`. Expected: failures saying `parseFilter is not defined`.
- [ ] **Step 3:** Implement the functions in `app.js`. `plainText` uses `DOMParser`. Text matching uses the Unicode lookarounds `(?<![\p{L}\p{N}_])…(?![\p{L}\p{N}_])` around the escaped value, with all whitespace collapsed to single spaces.
- [ ] **Step 4:** Run `TEST tests/test_filters.py`. Expected: all pass.
- [ ] **Step 5:** Commit "Add filter logic and test harness".

---

### Task 2: API access and merged feed

**Files:** Modify `app.js`. Test: `tests/test_feed.py`.

**Interfaces:**
- Consumes: `isExcluded`, filters.
- Produces:
  - `class ApiError extends Error` with `kind: 'login'|'limit'|'network'|'notfound'|'http'` and `resetAt: Date|null`
  - `api(server: string, path: string) -> Promise<any>`: 20-second timeout. 401/403/422 → `login`; 429 → `limit` with `X-RateLimit-Reset`; 404 → `notfound`; failed request or non-JSON answer → `network`; anything else → `http`.
  - `createFeed(server, show: filter[], isAllowed: post => boolean) -> {loadMore(), retry()}`. `loadMore() -> Promise<{posts, status, error, failed}>`:
    - `posts`: new posts in order, **including excluded ones**, so that undo works without reloading
    - `status`: `'more'`, `'paused'` (bound reached with no allowed post), `'end'` or `'error'`
    - `error`: the `ApiError` when status is `'error'`
    - `failed`: `[{label, error}]` for sources that were dropped
    - `retry()` clears failures, then behaves like `loadMore()`

**Merging rules:**
- Sources are hashtag groups of five and single accounts. Each has its own buffer and `max_id`. A source is finished when the server returns an empty page. Account ids are looked up on first use and not stored.
- Each round fetches a page, in parallel, for every unfinished source with an empty buffer. Then the post with the highest id (compare as `BigInt`) is taken repeatedly, until an unfinished source's buffer is empty.
- Drop duplicates by `uri`. Keep only `image`, `gifv` and `video` attachments, and drop posts left with none.
- Stop after a round that brings the total to 10 or more allowed posts, or after 5 rounds.
- `network` and `limit` errors stop loading with status `'error'`, keeping all buffers. Other errors drop only that source, unless every source has failed, which is status `'error'`.

- [ ] **Step 1: Write the failing tests**

| Test | Asserts |
|---|---|
| `test_seven_tags_use_two_requests` | Two tag requests, the first with four `any[]`, the second with one |
| `test_merges_newest_first_without_duplicates` | 60 posts alternating tags `t1` and `t6` (separate groups) and one account, some in several sources: repeated `loadMore` until `'end'` gives every uri once, ids descending |
| `test_sparse_source_is_not_skipped_past` | Group A has 100 newer posts, group B one post older than A's 50th: B's post comes 51st |
| `test_drops_audio_only_posts` | An `audio` post never appears |
| `test_excluded_posts_returned_but_not_counted` | 100 posts, only the last 10 allowed: the first `loadMore` makes 3 requests and returns all 100 |
| `test_pauses_after_five_rounds` | 400 disallowed posts: 5 requests, status `'paused'`; the next `loadMore` continues without repeats |
| `test_network_error_then_retry_continues` | Page 2 aborts: status `'error'`, kind `network`; after clearing, `retry()` returns the missing posts with no gap or repeat |
| `test_one_failing_source_is_dropped` | Unknown account plus a tag: the tag's posts arrive, `failed[0].label == '@gone@example.com'`, kind `notfound` |
| `test_error_kinds` | 401, 403, 422 → `login`; 429 → `limit` with `resetAt`; `html` → `network`; 500 → `http` |

- [ ] **Step 2:** Run `TEST tests/test_feed.py`. Expected: failures saying `createFeed is not defined`.
- [ ] **Step 3:** Implement `ApiError`, `api` and `createFeed` in `app.js`.
- [ ] **Step 4:** Run `TEST`. Expected: all pass.
- [ ] **Step 5:** Commit "Add API access and merged feed".

---

### Task 3: Viewer

**Files:** Modify `app.js`, `index.html`, `style.css`. Test: `tests/test_viewer.py`.

**Interfaces:**
- Consumes: `createFeed`, `isExcluded`, `plainText`, `stripTrailingTags`, `fullAcct`, `filterLabel`.
- Produces:
  - `settings = {show: filter[], exclude: filter[], blur: true, server: 'mastodon.social'}` (global, changed only through Task 4's `change`)
  - `start()`: empties the viewer, makes a new feed and loads
  - `render()`: reapplies excludes to loaded posts. Keeps the current post, or moves to the next allowed one; if none follows, loads more.
  - `goTo(index: number)`, `step(direction: 1|-1)`
  - `chip(filter, onName: fn|null, onRemove: fn) -> HTMLElement`: `<span class="chip">` with a name button (or plain text) and a × button whose label is `Exclude #x` or `Remove #x`
  - In-post chips call `showFilter(filter)` and `excludeFilter(filter)`, defined in Task 4; until then they are empty functions.

**Decisions:**
- Each post gets one `<article class="post">`, kept in a `Map` by `uri`, so photo position survives a `render()`. `#feed` holds the allowed posts' articles plus a final `<section id="end">` panel.
- `#feed` uses `scroll-snap-type: y mandatory` and `overscroll-behavior: contain`; `.post` and `#end` are full height with `scroll-snap-stop: always`. `goTo` uses `scrollIntoView({block: 'start', behavior: 'instant'})`. After a swipe, the current index is worked out 100 ms after the last `scroll` event.
- A panel holds all its media, with all but the current one `hidden`. Images are lazy; the current panel and the next two switch to `loading="eager"`.
- More posts load when fewer than 8 remain ahead, only one load at a time, and never automatically after `'paused'` or `'error'`.
- Blur is CSS only: `body.blur .post.sensitive:not(.revealed)`. Revealing adds `revealed`.
- Original links are set only for `http:` and `https:` URLs, with `target="_blank"` and `rel="noopener"`.
- Wide layout: media beside a 340px post panel. Up to 760px: post panel below, at most 34dvh high.
- `#end` copy:

| State | Text | Button |
|---|---|---|
| Loading | Loading… | |
| `'end'` | No more posts. | |
| `'end'`, all excluded | No posts left. Remove an exclude to see more. | |
| `'paused'` | Nothing new in the last few pages because of your excludes. | Keep looking |
| `login` | {server} needs a login to read this. Choose another server in Filters. | Retry |
| `limit` | {server} is limiting requests until {local time}. | Retry |
| `network` | Couldn't reach {server}, or it isn't a Mastodon server. | Retry |
| `http`, `notfound` | {server} couldn't answer this request. | Retry |

- Dropped sources appear in `#notice` (`role="status"`) as `Couldn't load #a, @b.`

- [ ] **Step 1: Write the failing tests** (set `settings.show` with `evaluate`, then call `start()`)

| Test | Asserts |
|---|---|
| `test_tap_goes_through_photos_then_posts` | A 3-photo post shows "1 of 3", "2 of 3", "3 of 3", then the second post; a tap at 10% width returns to "3 of 3" |
| `test_arrow_keys` | → steps photos; ↓ and ↑ skip whole posts; ↑ on the first post stays there |
| `test_arrows_ignored_in_text_field` | With an `<input>` focused, ← doesn't navigate |
| `test_swipe_updates_current` | A mouse wheel over the feed moves one post, and → then works from there |
| `test_loads_more_before_the_end` | 100 posts: pressing ↓ 99 times reaches the last one, then `No more posts.` |
| `test_render_after_exclude` | Excluding the current post moves to the next allowed one; excluding another keeps the current post and its photo position |
| `test_exclude_everything` | `No posts left. Remove an exclude to see more.` |
| `test_connection_drop_keeps_place` | Page 2 aborts: posts remain, `#end` shows the network text; Retry loads the rest without moving |
| `test_blur` | Sensitive post: the first tap reveals and shows no new photo, the second navigates; the warning text is visible; with `blur` false there is no blur |
| `test_video_click_does_not_navigate` | Clicking a `<video>` keeps the post; it has `controls` and no `autoplay` |
| `test_unsafe_content` | `text='<img src=x onerror="window.hacked=1">'` and `url='javascript:alert(1)'`: `window.hacked` is undefined, and the link has no `href` |
| `test_narrow_layout` | At 390×800 the post panel sits below the media, and the page doesn't scroll sideways |

- [ ] **Step 2:** Run `TEST tests/test_viewer.py`. Expected: failures saying `start is not defined`.
- [ ] **Step 3:** Implement the viewer. Start from the mockup's dark look.
- [ ] **Step 4:** Run `TEST`. Expected: all pass.
- [ ] **Step 5:** Commit "Add one-post-per-screen viewer".

---

### Task 4: Filter panel, saved settings and undo

**Files:** Modify `app.js`, `index.html`, `style.css`. Test: `tests/test_panel.py`.

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `loadSettings() -> settings`, `saveSettings()`: `localStorage` key `mastodon-media-viewer`. Missing or invalid parts fall back to defaults, and storage errors are ignored.
  - `change(next: settings, message: string)`: the only way settings change. Saves, redraws the panel and puts `message` with an Undo button in `#notice`. Calls `start()` if `show` or `server` changed, otherwise `render()`. Undo does the same with the previous settings.
  - `showFilter(filter)`, `excludeFilter(filter)`, `removeFilter(list: 'show'|'exclude', filter)`
  - `cleanServer(input: string) -> string | null`: accepts `https://Mas.to/explore`, returns `mas.to`

**Decisions:**
- Adding to Show also removes the same filter from Exclude, as adding would otherwise do nothing visible. Excluding leaves Show alone, since excludes win.
- The panel is a `<details id="filters">`, with the summary `Filters: 3 shown, 3 excluded`. It opens by itself when Show is empty; `#end` then says `Add a hashtag or account above to start.`
- The add form has one input and the buttons Show and Exclude. Enter means Show. The input is cleared only on success.
- Showing an account first calls `accounts/lookup`. Hashtags and excludes are added without a request.
- Messages in `#notice`:
  - Text with Show: `Text can only be excluded. Mastodon can't search text without a login.`
  - Unreadable input: `Use #hashtag, @user@server or a word.`
  - Already there: `{label} is already in the list.`
  - Unknown account: `{server} doesn't know {label}.`
  - Bad server: `That doesn't look like a server name.`
- `start()` gives each run its own feed object. A load that finishes after the feed was replaced is ignored.

- [ ] **Step 1: Write the failing tests**

| Test | Asserts |
|---|---|
| `test_first_visit` | Panel open, the start text shown, no API requests made |
| `test_add_hashtag_and_reload` | Typing `#lichen` and Enter shows posts; after a page reload they load again |
| `test_exclude_from_post_and_undo` | × on an in-post hashtag hides its posts, updates the summary and survives a reload; Undo brings the posts back, staying on the current one |
| `test_add_from_post` | Clicking a hashtag's name in a post adds it to Show and goes to the newest post |
| `test_exclude_wins_over_show` | `#moss` in both lists: a post tagged `lichen` and `moss` is hidden |
| `test_show_removes_matching_exclude` | `#zurich` excluded, then `#Zürich` shown: Exclude is empty |
| `test_messages` | Each of the five messages above, and the input keeps its text |
| `test_unknown_account_not_added` | Show is unchanged |
| `test_server_change` | `https://Mas.to/explore` is saved as `mas.to`, and the next requests go there |
| `test_not_a_mastodon_server` | `fail = {'mas.to': 'html'}`: `#end` shows the network text |
| `test_blur_checkbox` | Unticking removes the blur without moving, and survives a reload |
| `test_filters_changed_while_loading` | Hold the `#slow` request, switch Show to `#lichen`, release: only lichen posts appear |
| `test_damaged_settings` | For `'{'`, `'null'`, `'{"show": 5}'` and `'{"show": [{"type": "x"}]}'`, the page starts with an empty Show and no error |
| `test_blocked_storage` | With `localStorage` access throwing, adding a hashtag still works |

- [ ] **Step 2:** Run `TEST tests/test_panel.py`. Expected: failures saying `loadSettings is not defined`.
- [ ] **Step 3:** Implement. Keep the page usable by keyboard: real buttons, labelled inputs, visible focus.
- [ ] **Step 4:** Run `TEST`. Expected: all pass.
- [ ] **Step 5:** Commit "Add filter panel, saved settings and undo".

---

### Task 5: Check against the real thing and finish

**Files:** Create `README.md`. Delete `mockups/` (never committed).

- [ ] **Step 1:** Open `index.html` in Chromium against the real mastodon.social. Add `#lichen`, `#zürich` and a real `@user@server`, browse 50 posts, exclude an account, a hashtag and a word, then reload. Expected: no page errors, no repeated posts, newest first, filters kept.
- [ ] **Step 2:** Take screenshots at 1400×900 and 390×844 with the panel open and closed, plus a blurred post and a long text. Look at each one, and fix overlaps, clipped controls, unreadable text, or photos that aren't the dominant element.
- [ ] **Step 3:** Write `README.md`: what it does, opening `index.html`, the test command, and the known limits from the spec (small-hashtag gaps, server login risk). At most 40 lines.
- [ ] **Step 4:** Delete `mockups/` and remove the spec's closing paragraph about it.
- [ ] **Step 5:** Run `TEST`. Expected: all pass. Commit "Add README and finish first version".
