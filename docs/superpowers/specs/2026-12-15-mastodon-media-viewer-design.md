# Mastodon media viewer: design

Status: approved 2026-12-15.

Items marked **(call)** were proposed by Claude and not explicitly chosen by the user.

## Intent

A personal tool for relaxed browsing of photos on Mastodon. The user has a handful of hashtags and accounts they return to, some of them niche. They open the page, go from photo to photo, and read the post when one catches their eye. When something annoying appears, they exclude that hashtag or account on the spot, and it stays excluded.

Simplicity is the top priority. When two solutions work, take the simpler one, and push back on additions that complicate things.

## Goals

- Media fills the screen; the rest of the post stays visible beside it.
- Adding hashtags and accounts to show, and hashtags, accounts and text to exclude, is quick.
- Excluding from the post being viewed takes one click.
- Filters are remembered between visits.

## Non-goals

- Login, liking, replying, showing comments.
- Syncing between devices, history, archive, notifications.
- Searching Mastodon by text (the server returns nothing without a login).
- Boosts. Accounts show only the media posts they wrote themselves.
- Querying several servers, balancing sources.

## Anti-goals

- A timeline or grid. One post is on screen at a time.
- A backend, framework, build step or runtime dependency.
- Failures that look like an empty feed.

## Approaches considered

| Approach | Trade-off |
|---|---|
| **Static page (chosen)** | No upkeep, works on a phone once hosted. No syncing, background work or archive. |
| Page plus small server | Adds syncing and an archive, but needs hosting, updates and security. All users would share one rate limit. |
| Local app | Can keep an archive, but must be installed on each device and doesn't cover phones. |

The user chose the static page: they need neither syncing nor history.

Layouts were tried as mockups with live posts: grid, stream, and side by side. The user chose side by side, but as one post per screen instead of a timeline.

## What the user sees

### Viewer

- One post fills the screen. Wide screens: media on the left, post on the right. Narrow screens: media on top, post below.
- The post panel shows the account, the content warning if any, the text, the hashtags, the date, and a link to the original.
- The block of hashtags at the end of the text is removed, since they appear as chips below it. **(call)**
- Photos are shown whole, never cropped. Image descriptions are used as alt text.
- Video and GIFs play automatically while they're on screen. When they leave it (next photo or post, excluded, filters changed, or the browser tab hidden), they're paused and muted. Added by the user on 2026-12-15.
- They start with sound, as the user asked. If the browser refuses, which it does until the user has tapped or pressed a key, they play muted instead. The user's own pause holds while the video stays on screen. Muting any video also mutes all that follow, until the user turns sound on again; this choice lasts until the page is closed. A blurred video waits until it's revealed. **(call)**
- Video uses the browser's player. Clicking it doesn't navigate; in a post with several items, the counter ("2 of 4 ›") is the way on. Audio-only posts are skipped. **(call)**

### Moving around

| Input | Result |
|---|---|
| Tap/click the photo, → | Next photo in the post; after the last, the next post |
| Tap/click the left 30% of the photo, ← | The same, backwards |
| Swipe up, mouse wheel, ↓ | Next post |
| Swipe down, ↑ | Previous post |

- Taps and keys move instantly, with no animation. Swipes follow the finger, using the browser's own vertical scroll snapping.
- A post with several photos shows its position, such as "2 of 4".
- Long post text scrolls inside its panel first.
- Arrow keys type normally while a text field has focus, and belong to the video in fullscreen. Otherwise they always navigate, even after clicking a video. **(call)**
- More posts load before the user reaches the end.

### Excluding and adding from a post

- Every account and hashtag is a chip. × excludes it. Clicking its name adds it to Show. **(call)** "Open profile" next to the account opens its page in a new tab. Added by the user on 2026-12-16.
- Excluding from a post hides all other matching posts immediately, but that post stays until the user moves on, so several of its hashtags can be excluded. Excluded chips turn red, and their × takes the exclude back. Changed by the user on 2026-12-15.
- Excluding from the filter panel hides matching posts immediately, including the current one, and moves to the next allowed post.
- Adding to or removing from Show keeps the current post and the ones before it, and loads what comes after with the new filters. Newer posts from an added source appear after a reload. If the current post's own source is removed, it moves to the next post. On the first post, the feed starts from the newest post instead. Past the last one, it starts with the newest post that hasn't been seen. Changed by the user on 2026-12-15.
- After either action, a message in the top bar offers Undo for 3 seconds. Messages never cover the media.

### Tabs

Added by the user on 2026-12-16. Each tab is a saved search, on the same line as Filters:

```
[#lichen, #moss ×] [#zürich] [@ana] [+]      ▸ Filters: 2 shown, 3 excluded
```

- Each tab has its own Show and Exclude lists. The user chose separate excludes over shared ones, so that something can be hidden in one tab and kept in another. The checkboxes and the server are shared.
- A tab is named after what it shows. There are no custom names, no reordering and no per-tab settings.
- + adds an empty tab and opens the filter panel. × on the open tab closes it, with Undo. The last tab can't be closed.
- Switching keeps the place in each tab until the page is closed, and requests nothing again. A tab loads when it's first opened. After a reload, the tab that was open last is shown.
- Seen posts are kept per tab. If they were shared, posts excluded in one tab would count as seen and go missing from another. So a post that two tabs show can appear once in each. **(call)**
- On narrow screens the tabs scroll sideways and the Filters line leaves out the numbers. **(call)**

Approaches: keeping each tab's loaded posts in memory (chosen) or loading the feed again at every switch, which is a little less code but loses the place and uses up the request allowance.

### Filter panel

Folded into one line at the top by default:

```
▾ Filters: 3 shown, 3 excluded
  [ #hashtag, @user@server or a word ]  [Show] [Exclude]
  Show      #lichen ×   #swissalps ×   @ana@pixelfed.social ×
  Exclude   #ai ×   @spam@example.com ×   "giveaway" ×
  ☑ Photos   ☑ Videos and GIFs   ☑ Blur sensitive media
  ☑ Skip posts I've seen   [Reset seen posts]   Server [ mastodon.social ]
```

- One input: `#` means hashtag, `@` means account, anything else is text.
- Several hashtags, or an account and hashtags, separated by spaces, form one filter that only matches posts with all of them: `#lichen #macro`, `@ana@pixelfed.social #moss`. Separate filters in a list still mean either. Works in Show and Exclude. At most one account per filter. Added by the user on 2026-12-15.
- Clicking a filter in the panel puts it in the text box to be changed. Save replaces it in the same list and place; Cancel or Esc leaves it. Added by the user on 2026-12-15.
- Text can only be excluded. Trying to show it explains why.
- An account that can't be found gives a message and isn't added.
- With nothing in Show, the panel is open and invites the user to add a hashtag. **(call)**

### Photos and videos

"Photos" and "Videos and GIFs" are both on by default. Turning one off removes that kind of media, and posts left without any. Posts with both keep the rest. This only hides what's already loaded: nothing is requested again, and the current post stays, or the next one that's left is shown. Added by the user on 2026-12-15.

### Seen posts

Added by the user on 2026-12-15. "Skip posts I've seen", on by default, skips posts that were on screen during an earlier visit, without requesting them again. "Reset seen posts" forgets them all, in every tab, with Undo.

- For each server, tab, hashtag and account, the page saves ranges of post ids that were seen. When loading reaches a range, the next request starts after its end.
- A newly added source has no range, so its older posts still appear, except those already seen through another source.
- Hashtags only share a request if their ranges are the same.
- Posts seen during the current visit aren't skipped, so adding a filter doesn't hide what was just on screen. They are skipped after reaching the end and adding a source, or after turning the checkbox on again. **(call)**
- Posts inside a range that were hidden by filters count as seen. Turning the checkbox off shows them. A source that failed to load isn't recorded.
- A post that reaches the server late can fall inside a range and be missed.

### Sensitive posts

"Blur sensitive media" is on by default. Posts marked sensitive are then blurred with the author's warning on top; the first tap reveals, later taps navigate. When off, they show like any other post.

## Filter rules

- The feed is everything matching any source in Show, newest first, without duplicates.
- Excludes always win, including over Show.
- Hashtags and accounts match exactly, ignoring upper and lower case.
- Text matches whole words or phrases, ignoring case, in the post text, content warning and image descriptions. "cat" doesn't hide "vacation". Must work with accented letters.
- All excluding happens in the page, not on the server.

## How it works

Three files: `index.html`, `style.css`, `app.js`. Plain JavaScript that also works when the file is opened from disk. Settings (tabs with their sources and excludes, checkboxes, server, seen ranges) are stored in the browser's `localStorage`.

Everything is read from one server's public API, `mastodon.social` by default. Servers hold copies of each other's posts, so one is enough to start with.

| Need | Request |
|---|---|
| Hashtags | `GET /api/v1/timelines/tag/{first}?any[]={others}&only_media=true&limit=40` |
| Several hashtags together | `GET /api/v1/timelines/tag/{first}?all[]={others}`, at most five; the page checks the rest |
| An account's posts with a hashtag | `GET /api/v1/accounts/{id}/statuses?tagged={tag}`, one hashtag; the page checks the rest |
| Find an account | `GET /api/v1/accounts/lookup?acct={user@server}` |
| Account posts | `GET /api/v1/accounts/{id}/statuses?only_media=true&limit=40` |
| Older posts | `max_id={oldest id received}` |

Measured on 2026-12-15 against mastodon.social:

- No login needed, and any web page may read the answers. Opening a page from disk works.
- One request covers five hashtags at most (one in the path, four in `any[]`). Extra ones are silently ignored, so hashtags go in groups of five.
- `limit` is capped at 40.
- `only_media=true` already leaves out boosts, so nothing extra is needed to hide them.
- 300 requests are allowed per window, per address. The window is longer than five minutes; assume 15.
- Account ids belong to one server, so they must be looked up again if the server setting changes.

### Merging sources

Each hashtag group and each account is paged separately. A post may only be shown once every source that still has older posts has been loaded at least that far back; otherwise an older post could appear before a newer one.

Excludes can leave few usable posts in a page, so loading continues until there's something to show or all sources are exhausted. It must stop after a bounded number of requests and offer to continue, so that a broad exclude can't use up the request allowance.

### Safety

Post text arrives as HTML written by strangers and is never inserted as HTML. It's shown as plain text, with links and mentions rebuilt from their address if that is `http` or `https`. Links open in a new tab.

## Errors

| Situation | What the user sees |
|---|---|
| Server requires a login (401, 403, 422) | This server needs a login to read hashtags; choose another in Filters |
| Too many requests (429) | The limit was reached, and when it resets |
| Server unreachable | The server couldn't be reached, with a retry button |
| One source fails, others work | The feed continues, and the message names the failed source |
| Everything is excluded | No posts left; change your filters |
| End of all sources | No more posts |

## Known limits

- Small hashtags can have gaps. Out of 12 tested, mastodon.social had at least 97% of known posts for nine, but 90% of #tidepool, 76% of #largeformat and 60% of #swissalps. Adding mas.to closed nearly all of that. This would be the first extension: send the same requests to a second server and drop duplicates by `uri`.
- mastodon.social could start requiring a login for hashtags. The way out is the server setting.
- A busy hashtag buries small ones in the mixed feed. The user accepted this.

## Left to the builder

- Colours, type and spacing. The mockup's dark look is a starting point, not a decision.
- Code structure within the three files, and how to test. Filter matching, input parsing and merging hold the real logic and need automated tests.
- Hosting isn't part of this work. The files should run unchanged on GitHub Pages.
