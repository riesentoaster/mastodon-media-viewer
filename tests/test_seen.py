"""Posts seen on an earlier visit are skipped, without asking the server for them again."""
import pytest
from playwright.sync_api import expect

from test_panel import add
from test_viewer import add_posts, ready, text

SEEN_KEY = "mastodon-media-viewer-seen"


def add_newer(server, n, **kw):
    """Add posts that are newer than everything so far, as if time had passed."""
    for _ in range(n):
        add_posts(server, 1, **kw)
        post = server.posts.pop()
        post["id"] = str(int(server.posts[0]["id"]) + 1)
        server.posts.insert(0, post)


def visit(app, server, *show, see):
    """Open a feed and look at its first posts."""
    for value in show:
        add(app, value)
        ready(app)
    look_at(app, see)


def look_at(app, n):
    for i in range(n):
        app.wait_for_function("i => shown.length > i", arg=i)
        app.evaluate("i => goTo(i)", i)
    app.wait_for_function("state !== 'loading'")


def come_back(app, server):
    server.requests.clear()
    app.reload()
    app.wait_for_function("state !== 'loading'")


def numbers(app):
    app.evaluate("async () => { while (state === 'more') await load(); }")
    return [int(t.split()[1]) for t in app.evaluate("shown.map(p => plainText(p.content))")]


@pytest.mark.parametrize("ranges,new,want", [
    ([], ["90", "80"], [["90", "80"]]),
    ([["70", "60"]], ["90", "80"], [["90", "80"], ["70", "60"]]),
    ([["70", "60"]], ["90", "65"], [["90", "60"]]),
    ([["90", "80"], ["70", "60"], ["50", "40"]], ["85", "60"], [["90", "60"], ["50", "40"]]),
    ([["90", "60"]], ["80", "70"], [["90", "60"]]),
    ([["99", "98"]], ["101", "100"], [["101", "100"], ["99", "98"]]),
])
def test_add_range(app, ranges, new, want):
    assert app.evaluate("([r, n]) => addRange(r, n)", [ranges, new]) == want


def test_coming_back_shows_new_posts_then_jumps_past_the_seen_ones(app, server):
    add_posts(server, 300)
    visit(app, server, "#lichen", see=201)
    last_seen = server.posts[200]["id"]
    add_newer(server, 3)
    come_back(app, server)
    ready(app, 3)
    assert text(app) == "post 302"
    assert len(server.requests) == 2 and f"max_id={last_seen}" in server.requests[1]
    assert numbers(app) == [302, 301, 300] + list(range(201, 300))


def test_several_visits_join_up(app, server):
    add_posts(server, 100)
    visit(app, server, "#lichen", see=10)
    add_newer(server, 5)
    come_back(app, server)
    look_at(app, 7)  # the 5 new ones, then posts 10 and 11
    come_back(app, server)
    assert numbers(app) == list(range(12, 100))
    stored = app.evaluate(f"JSON.parse(localStorage.getItem('{SEEN_KEY}'))")
    assert len(stored["mastodon.social"][0]["ranges"]) == 1


def test_stopping_before_the_seen_stretch(app, server):
    add_posts(server, 50)
    visit(app, server, "#lichen", see=10)
    add_newer(server, 5)
    come_back(app, server)
    look_at(app, 2)
    come_back(app, server)
    assert numbers(app) == [52, 51, 50] + list(range(10, 50))


def test_new_hashtag_still_shows_its_older_posts(app, server):
    for n in range(60):
        add_posts(server, 1, tags=[["lichen"], ["moss"], ["lichen", "moss"]][n % 3])
    visit(app, server, "#lichen", see=20)  # up to post 29
    add(app, "#moss")
    come_back(app, server)
    # All of #moss that wasn't also in #lichen, and everything after post 29.
    assert numbers(app) == [n for n in range(60) if n % 3 == 1 or n > 29]


def test_hashtags_share_requests_once_they_have_the_same_history(app, server):
    add_posts(server, 30, tags=["lichen", "moss"])
    visit(app, server, "#lichen", see=10)
    add(app, "#moss")
    ready(app)
    come_back(app, server)
    assert any("any[]=" not in url for url in server.requests)
    look_at(app, 5)
    come_back(app, server)
    assert all("/tag/lichen?any[]=moss" in url for url in server.requests)


def test_nothing_is_skipped_during_the_same_visit(app, server):
    add_posts(server, 5)
    add_posts(server, 1, kind="video")
    visit(app, server, "#lichen", see=1)
    add(app, "#moss")
    ready(app)
    assert text(app) == "post 0"
    look_at(app, 3)
    app.get_by_label("Videos and GIFs").uncheck()
    assert text(app) == "post 2" and app.evaluate("shown.length") == 5


def test_adding_midway_does_not_mark_newer_posts_as_seen(app, server):
    for n in range(40):
        add_posts(server, 1, tags=["moss"] if n % 2 else ["lichen"])
    visit(app, server, "#lichen", see=6)  # post 10 is on screen
    add(app, "#moss")
    ready(app, 6)
    look_at(app, 8)  # posts 11 and 12
    come_back(app, server)
    assert numbers(app) == [1, 3, 5, 7, 9] + list(range(13, 40))


def test_scrolling_back_up_after_adding_midway(app, server):
    for n in range(40):
        add_posts(server, 1, tags=["moss"] if n % 2 else ["lichen"])
    visit(app, server, "#lichen", see=6)
    add(app, "#moss")
    ready(app, 6)
    app.evaluate("goTo(1)")
    come_back(app, server)
    assert numbers(app) == [1, 3, 5, 7, 9] + list(range(11, 40))


def test_failed_source_is_not_marked_as_seen(app, server):
    for n in range(20):
        add_posts(server, 1, tags=["lichen"] if n % 2 else [], acct="li@x.example" if n % 2 else "bo@x.example")
    add(app, "#lichen")
    ready(app)
    add(app, "@bo@x.example")
    app.wait_for_function("settings.show.length === 2")
    app.evaluate(f"localStorage.removeItem('{SEEN_KEY}')")
    server.fail = {"/statuses": 500}
    app.reload()
    ready(app)
    look_at(app, 5)
    server.fail = {}
    come_back(app, server)
    assert numbers(app) == [0, 2, 4, 6, 8] + list(range(10, 20))


def test_retrying_after_a_failed_start_still_records(app, server):
    add_posts(server, 10)
    server.fail = {"/timelines/": 500}
    add(app, "#lichen")
    expect(app.get_by_role("button", name="Retry")).to_be_visible()
    server.fail = {}
    app.get_by_role("button", name="Retry").click()
    ready(app)
    look_at(app, 4)
    come_back(app, server)
    assert numbers(app) == list(range(4, 10))


def test_nothing_new(app, server):
    add_posts(server, 2)
    visit(app, server, "#lichen", see=2)
    come_back(app, server)
    assert text(app) == "No new posts."


def test_checkbox_shows_everything_again(app, server):
    add_posts(server, 10)
    visit(app, server, "#lichen", see=5)
    come_back(app, server)
    assert text(app) == "post 5"
    app.locator("#filters summary").click()
    app.get_by_label("Skip posts I've seen").uncheck()
    ready(app)
    assert numbers(app) == list(range(10))
    come_back(app, server)
    assert text(app) == "post 0"


def test_reset_button_and_undo(app, server):
    add_posts(server, 10)
    visit(app, server, "#lichen", see=5)
    come_back(app, server)
    app.locator("#filters summary").click()
    app.get_by_role("button", name="Reset seen posts").click()
    ready(app)
    assert text(app) == "post 0"
    app.locator("#notice").get_by_role("button", name="Undo").click()
    ready(app)
    assert text(app) == "post 5"
    app.get_by_role("button", name="Reset seen posts").click()
    ready(app)
    come_back(app, server)
    assert numbers(app) == list(range(1, 10))  # only post 0 was on screen since the reset


def test_each_server_has_its_own_history(app, server):
    add_posts(server, 10)
    visit(app, server, "#lichen", see=5)
    come_back(app, server)
    app.locator("#filters summary").click()
    app.get_by_label("Server").fill("mas.to")
    app.get_by_label("Server").press("Enter")
    ready(app)
    assert text(app) == "post 0"


@pytest.mark.parametrize("stored", [
    "{", "null", "5", '{"mastodon.social": 3}', '{"mastodon.social": [null, {"type": "tag"}]}',
    '{"mastodon.social": [{"type": "tag", "value": "lichen", "ranges": [null, ["1"], 4]}]}',
])
def test_damaged_history(app, server, stored):
    add_posts(server, 3)
    add(app, "#lichen")
    ready(app)
    app.evaluate(f"s => localStorage.setItem('{SEEN_KEY}', s)", stored)
    app.reload()
    ready(app)
    assert text(app) == "post 0"
    look_at(app, 2)
    come_back(app, server)
    assert text(app) == "post 2"


def test_turning_skipping_back_on_also_skips_this_visit(app, server):
    add_posts(server, 10)
    visit(app, server, "#lichen", see=4)
    skip = app.get_by_label("Skip posts I've seen")
    skip.uncheck()
    ready(app)
    assert text(app) == "post 0"
    skip.check()
    ready(app)
    assert text(app) == "post 4"


def test_combined_filters_have_their_own_history(app, server):
    for n in range(40):
        add_posts(server, 1, tags=["lichen", "macro"] if n % 2 else ["lichen"])
    visit(app, server, "#lichen #macro", see=5)  # up to post 9
    come_back(app, server)
    assert text(app) == "post 11"
    app.locator("#filters summary").click()
    add(app, "#lichen")
    ready(app)
    come_back(app, server)
    assert numbers(app) == [2, 4, 6, 8, 10] + list(range(12, 40))  # 0 and 11 were on screen too
