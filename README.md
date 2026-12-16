# Mastodon media viewer

> Disclaimer: Unreviewed, written by Claude Fable

Browse photos and videos from the Mastodon hashtags and accounts you choose, one post per screen. Exclude any hashtag, account or word with one click.

It's a plain web page with no backend, login or dependencies. Open `index.html` in a browser, or put the files on any static host such as GitHub Pages.

## Using it

- **Filters:** add `#hashtag` or `@user@server` to Show or Exclude, or any word to Exclude. Excludes always win.
- **Tabs:** each tab is a saved search with its own Show and Exclude lists. + adds one, × closes the open one. Switching keeps your place in each. The checkboxes and the server apply to all tabs.
- **Combining:** `#lichen #macro` in one filter needs both hashtags, and `@user@server #moss` shows only that account's #moss posts. Separate filters mean either.
- **Changing a filter:** click it in the list, edit it and save.
- **Photos, videos and GIFs:** turn off either kind with its checkbox.
- **In a post:** × excludes an account or hashtag; clicking its name adds it to Show. "Open profile" opens the account's page.
- **Next photo, then next post:** tap the photo or press →. The left side or ← goes back.
- **Next post:** swipe up, scroll or press ↓. Swipe down or ↑ goes back.
- **Video** plays by itself with sound while it's on screen. Browsers only allow sound after your first tap or key press, so a video right at the start plays muted. Mute one and the following ones stay muted too, until you turn sound back on.
- **Coming back:** posts you saw on an earlier visit are skipped, separately for each tab. Turn that off, or reset it, under Filters.

Filters and seen posts are saved in your browser only.

## Good to know

- Everything is read from one server, `mastodon.social` by default. Servers copy posts from each other, but small hashtags can have gaps. Try another server under Filters.
- Many servers need a login to read hashtags and won't work here. mastodon.social could change this too.
- Accounts show the media posts they wrote, not their boosts.

## Tests

Needs [uv](https://docs.astral.sh/uv/) and Chromium. The tests use a fake server, not the real one.

```bash
uv run --no-project --with pytest --with playwright pytest -q
```

If Chromium isn't installed, run `uv run --no-project --with playwright playwright install chromium` first.
