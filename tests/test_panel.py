import json

import pytest
from playwright.sync_api import expect

from test_viewer import add_posts, panel, ready, tap, text

KEY = "mastodon-media-viewer"


def saved(app):
    return json.loads(app.evaluate(f"localStorage.getItem('{KEY}')"))


def reload(app):
    """Reload as if no posts had been seen yet; test_seen.py covers skipping them."""
    app.evaluate(f"localStorage.removeItem('{KEY}-seen')")
    app.reload()


def labels(app, which):
    return app.locator(f"#{which} .name").all_text_contents()


def add(app, value, button="Show"):
    if not app.evaluate("document.getElementById('filters').open"):
        app.locator("#filters summary").click()
    app.get_by_label("Hashtag, account or word").fill(value)
    app.get_by_role("button", name=button, exact=True).click()


def field(app):
    return app.get_by_label("Hashtag, account or word")


def test_first_visit(app, server):
    expect(app.locator("#filters")).to_have_attribute("open", "")
    assert text(app) == "Add a hashtag or account above to start."
    expect(app.locator("#filters summary")).to_have_text("Filters: 0 shown, 0 excluded")
    assert server.requests == []


def test_add_hashtag_and_reload(app, server):
    add_posts(server, 2)
    field(app).fill("#Lichen")
    app.keyboard.press("Enter")
    ready(app)
    assert text(app) == "post 0" and field(app).input_value() == ""
    reload(app)
    ready(app)
    assert text(app) == "post 0" and labels(app, "show") == ["#lichen"]
    expect(app.locator("#filters")).not_to_have_attribute("open", "")


def test_exclude_from_post_and_undo(app, server):
    add_posts(server, 1)
    add_posts(server, 1, tags=["lichen", "moss"])
    add_posts(server, 1)
    add(app, "#lichen")
    ready(app)
    app.keyboard.press("Escape")
    app.evaluate("document.activeElement.blur()")
    app.keyboard.press("ArrowDown")
    assert text(app) == "post 1"
    panel(app).get_by_role("button", name="Exclude #moss").click()
    assert text(app) == "post 1"
    expect(app.locator("#filters summary")).to_have_text("Filters: 1 shown, 1 excluded")
    expect(app.locator("#notice")).to_contain_text("Excluded #moss")
    app.locator("#notice").get_by_role("button", name="Undo").click()
    assert text(app) == "post 1" and app.evaluate("shown.length") == 3
    assert saved(app)["tabs"][0]["exclude"] == []
    panel(app).get_by_role("button", name="Exclude #moss").click()
    reload(app)
    ready(app)
    assert app.evaluate("shown.length") == 2 and labels(app, "exclude") == ["#moss"]


def test_remove_filters(app, server):
    add_posts(server, 1)
    add(app, "#lichen")
    add(app, "@spam@x.example", "Exclude")
    assert labels(app, "exclude") == ["@spam@x.example"]
    app.get_by_role("button", name="Remove @spam@x.example").click()
    assert labels(app, "exclude") == []
    app.get_by_role("button", name="Remove #lichen").click()
    assert text(app) == "Add a hashtag or account above to start."


def test_add_from_post(app, server):
    add_posts(server, 1, tags=["moss"])
    add_posts(server, 1, tags=["lichen", "moss"])
    add(app, "#lichen")
    ready(app)
    assert text(app) == "post 1"
    panel(app).get_by_role("button", name="#moss", exact=True).click()
    ready(app, 1)
    assert labels(app, "show") == ["#lichen", "#moss"] and text(app) == "post 0"


def test_exclude_wins_over_show(app, server):
    add_posts(server, 1, tags=["lichen", "moss"])
    add_posts(server, 1)
    add(app, "#lichen")
    ready(app)
    add(app, "#moss")
    add(app, "#moss", "Exclude")
    ready(app)
    assert labels(app, "show") == ["#lichen", "#moss"]
    assert text(app) == "post 1" and app.evaluate("shown.length") == 1


def test_show_removes_matching_exclude(app, server):
    add(app, "#zurich", "Exclude")
    add(app, "#Zürich")
    assert labels(app, "exclude") == [] and labels(app, "show") == ["#zürich"]


@pytest.mark.parametrize("value,button,message", [
    ("cat", "Show", "Text can only be excluded. Mastodon can't search text without a login."),
    ("#two words", "Exclude", "Use #hashtag, @user@server, a word, or #several #together."),
    ("", "Show", "Use #hashtag, @user@server, a word, or #several #together."),
    ("@gone@x.example #moss", "Show", "mastodon.social doesn't know @gone@x.example."),
    ("#LICHEN", "Show", "#lichen is already in the list."),
    ("@gone@x.example", "Show", "mastodon.social doesn't know @gone@x.example."),
])
def test_messages(app, server, value, button, message):
    add_posts(server, 1)
    add(app, "#lichen")
    ready(app)
    add(app, value, button)
    expect(app.locator("#notice")).to_have_text(message)
    assert field(app).input_value() == value
    assert labels(app, "show") == ["#lichen"] and labels(app, "exclude") == []


def test_account_lookup_failure_is_explained(app, server):
    server.fail = {"lookup": "abort"}
    add(app, "@ana@example.com")
    expect(app.locator("#notice")).to_have_text("Couldn't reach mastodon.social, or it isn't a Mastodon server.")
    assert labels(app, "show") == []


def test_add_account(app, server):
    add_posts(server, 2, tags=[], acct="Ana@Example.com")
    add(app, "@ana@example.com")
    ready(app)
    assert text(app) == "post 0" and labels(app, "show") == ["@ana@example.com"]


@pytest.mark.parametrize("raw,want", [
    ("https://Mas.to/explore", "mas.to"), (" mas.to ", "mas.to"), ("localhost:3000", "localhost:3000"),
    ("", None), ("two words", None), ("@ana@mas.to", None), ("mastodon", None),
])
def test_clean_server(app, raw, want):
    assert app.evaluate("s => cleanServer(s)", raw) == want


def test_server_change(app, server):
    add_posts(server, 1)
    add(app, "#lichen")
    ready(app)
    box = app.get_by_label("Server")
    box.fill("not a server")
    box.press("Enter")
    expect(app.locator("#notice")).to_have_text("That doesn't look like a server name.")
    assert saved(app)["server"] == "mastodon.social"
    box.fill("https://Mas.to/explore")
    box.press("Enter")
    app.wait_for_function("settings.server === 'mas.to'")
    ready(app)
    assert saved(app)["server"] == "mas.to" and box.input_value() == "mas.to"
    assert server.requests[-1].startswith("https://mas.to/api/v1/timelines/tag/lichen")


def test_not_a_mastodon_server(app, server):
    server.fail = {"mas.to": "html"}
    add(app, "#lichen")
    app.get_by_label("Server").fill("mas.to")
    app.get_by_label("Server").press("Enter")
    expect(app.locator("#end")).to_contain_text("Couldn't reach mas.to, or it isn't a Mastodon server.")


def test_blur_checkbox(app, server):
    add_posts(server, 1)
    add_posts(server, 1, sensitive=True)
    add(app, "#lichen")
    ready(app)
    app.evaluate("goTo(1)")
    blurred = "() => getComputedStyle(document.querySelector('.sensitive .media')).filter !== 'none'"
    assert app.evaluate(blurred)
    app.get_by_label("Blur sensitive media").uncheck()
    assert not app.evaluate(blurred) and text(app) == "post 1"
    reload(app)
    ready(app)
    assert not app.evaluate(blurred)
    assert not app.evaluate("document.getElementById('blur').checked")


def test_filters_changed_while_loading(app, server):
    add_posts(server, 1, tags=["slow"])
    add_posts(server, 1, tags=["lichen"])
    server.hold("/tag/slow")
    add(app, "#slow")
    app.get_by_role("button", name="Remove #slow").click()
    add(app, "#lichen")
    ready(app)
    server.release()
    app.wait_for_timeout(200)
    assert app.evaluate("posts.length") == 1 and text(app) == "post 1"


@pytest.mark.parametrize("stored", [
    "{", "null", '{"show": 5}', '{"show": [{"type": "x"}]}', '{"show": [null], "exclude": [{"type": "tag"}], "server": 3}',
    '{"show": [{"type": "all", "value": "oops"}], "exclude": [{"type": "all", "value": "# #"}]}',
    '{"tabs": [], "active": 3}', '{"tabs": [null], "active": "x"}', '{"tabs": [{"id": 7, "show": [{"type": "text", "value": "a"}]}]}',
])
def test_damaged_settings(app, server, stored):
    app.evaluate(f"s => localStorage.setItem('{KEY}', s)", stored)
    app.reload()
    assert text(app) == "Add a hashtag or account above to start."
    assert app.evaluate("settings") == {"tabs": [{"id": "", "show": [], "exclude": []}], "active": "", "photos": True, "videos": True, "blur": True, "skipSeen": True, "server": "mastodon.social"}


def test_blocked_storage(app, server):
    app.add_init_script("Object.defineProperty(window, 'localStorage', { get() { throw new Error('blocked'); } })")
    app.reload()
    add_posts(server, 1)
    add(app, "#lichen")
    ready(app)
    assert text(app) == "post 0"


def test_tapping_the_photo_works_with_panel_open(app, server):
    add_posts(server, 2)
    add(app, "#lichen")
    ready(app)
    tap(app)
    assert text(app) == "post 1"


@pytest.mark.parametrize("width", [390, 1200])
@pytest.mark.parametrize("which", ["undo", "long", "failed"])
def test_notice_stays_off_the_media(app, server, width, which):
    app.set_viewport_size({"width": width, "height": 800})
    add_posts(server, 2, tags=["lichen", "averylonghashtagforonesmallphone"])
    add(app, "#lichen")
    ready(app)
    app.locator("#filters summary").click()
    before = app.locator("#feed").bounding_box()
    app.evaluate({
        "undo": "() => { excludeFilter({ type: 'tag', value: 'averylonghashtagforonesmallphone' }); }",
        "long": "() => { showFilter({ type: 'text', value: 'cat' }); }",
        "failed": "() => notify(\"Couldn't load \" + '@someone@a-long-server.example, '.repeat(6), { keep: true })",
    }[which])
    notice = app.locator("#notice").bounding_box()
    assert notice["y"] + notice["height"] <= before["y"] and notice["x"] >= 0 and notice["x"] + notice["width"] <= width
    assert app.locator("#feed").bounding_box() == before
    if which != "long":
        app.locator("#notice button").click()
        expect(app.locator("#notice")).to_be_hidden()


def test_notice_goes_away_quickly(app, server):
    add(app, "#moss", "Exclude")
    expect(app.locator("#notice")).to_be_visible()
    app.wait_for_timeout(2000)
    expect(app.locator("#notice")).to_be_visible()
    app.wait_for_timeout(1500)
    expect(app.locator("#notice")).to_be_hidden(timeout=1)


def open_middle_post(app, server):
    """Three posts with #moss and #fern, plus one before and after; the second #moss post is on screen."""
    add_posts(server, 1)
    add_posts(server, 3, tags=["lichen", "moss", "fern"])
    add_posts(server, 1)
    add(app, "#lichen")
    ready(app)
    app.evaluate("goTo(2)")
    assert text(app) == "post 2"


def press(app, name):
    panel(app).get_by_role("button", name=name, exact=True).click()


def test_post_stays_while_excluding_several_of_its_hashtags(app, server):
    open_middle_post(app, server)
    press(app, "Exclude #moss")
    press(app, "Exclude #fern")
    press(app, "Exclude @ana@example.com")
    assert text(app) == "post 2"
    assert labels(app, "exclude") == ["#moss", "#fern", "@ana@example.com"]


def test_other_matching_posts_go_at_once_and_this_one_when_leaving(app, server):
    open_middle_post(app, server)
    press(app, "Exclude #moss")
    assert app.locator(".post:visible .text").all_text_contents() == ["post 0", "post 2", "post 4"]
    app.keyboard.press("ArrowDown")
    assert text(app) == "post 4"
    app.keyboard.press("ArrowUp")
    assert text(app) == "post 0"
    assert app.evaluate("[current, shown.length]") == [0, 2]


def test_swiping_away_from_an_excluded_post(app, server):
    open_middle_post(app, server)
    press(app, "Exclude #moss")
    app.mouse.move(300, 600)
    app.mouse.wheel(0, 400)
    app.wait_for_function("shown.length === 2")
    assert text(app) == "post 4" and app.evaluate("current") == 1


def test_leaving_the_only_post_after_excluding_it(app, server):
    add_posts(server, 1)
    add(app, "#lichen")
    ready(app)
    press(app, "Exclude #lichen")
    app.keyboard.press("ArrowUp")
    assert text(app) == "post 0"
    app.keyboard.press("ArrowDown")
    assert text(app) == "No posts left. Change your filters to see more."


def test_excluded_chip_is_marked_and_can_be_taken_back(app, server):
    open_middle_post(app, server)
    press(app, "Exclude #moss")
    press(app, "Exclude #fern")
    assert panel(app).locator(".chip.excluded .name").all_text_contents() == ["#moss", "#fern"]
    press(app, "Stop excluding #moss")
    assert labels(app, "exclude") == ["#fern"] and text(app) == "post 2"
    assert panel(app).locator(".chip.excluded .name").all_text_contents() == ["#fern"]
    app.locator("#exclude").get_by_role("button", name="Remove #fern").click()
    assert panel(app).locator(".chip.excluded").count() == 0
    assert app.evaluate("shown.length") == 5


def media_seen(app):
    """Go through everything from the top and note the kind of each item."""
    app.evaluate("goTo(0)")
    app.evaluate("document.activeElement.blur()")
    kinds = []
    while (p := panel(app)).get_attribute("id") != "end":
        kinds.append(p.locator(".media > :not([hidden])").evaluate("e => e.tagName"))
        app.keyboard.press("ArrowRight")
    for _ in kinds:  # go back, because posts remember which item was showing
        app.keyboard.press("ArrowLeft")
    return kinds


def test_photo_and_video_checkboxes(app, server):
    add_posts(server, 1)
    add_posts(server, 1, kind="video")
    add_posts(server, 1, kind="gifv")
    add_posts(server, 1, kind=["image", "video", "image"])
    add(app, "#lichen")
    ready(app)
    requests = len(server.requests)
    videos, photos = app.get_by_label("Videos and GIFs"), app.get_by_label("Photos")
    assert media_seen(app) == ["IMG", "VIDEO", "VIDEO", "IMG", "VIDEO", "IMG"]
    videos.uncheck()
    assert media_seen(app) == ["IMG", "IMG", "IMG"]
    videos.check()
    photos.uncheck()
    assert media_seen(app) == ["VIDEO", "VIDEO", "VIDEO"]
    assert len(server.requests) == requests
    reload(app)
    ready(app)
    assert media_seen(app) == ["VIDEO", "VIDEO", "VIDEO"]
    assert not photos.is_checked() and videos.is_checked()


def test_media_checkboxes_keep_the_place(app, server):
    for n in range(30):
        add_posts(server, 1, kind="video" if n % 3 == 0 else "image")
    add(app, "#lichen")
    ready(app)
    app.evaluate("goTo(10)")
    videos, photos = app.get_by_label("Videos and GIFs"), app.get_by_label("Photos")
    videos.uncheck()
    assert text(app) == "post 10"
    photos.uncheck()
    videos.check()
    assert text(app) == "post 12"  # post 10 is a photo, and 12 is the next video
    photos.check()
    assert text(app) == "post 12" and app.evaluate("shown.length") == 30


def test_item_count_follows_the_checkboxes(app, server):
    add_posts(server, 1, kind=["image", "video", "image"])
    add(app, "#lichen")
    ready(app)
    app.evaluate("() => { step(1); step(1); }")
    counter = panel(app).locator(".count")
    assert counter.inner_text() == "3 of 3"
    app.get_by_label("Videos and GIFs").uncheck()
    assert counter.inner_text() == "2 of 2"
    app.get_by_label("Videos and GIFs").check()
    app.get_by_label("Photos").uncheck()
    expect(counter).to_be_hidden()


def test_turning_off_photos_loads_more_to_find_videos(app, server):
    add_posts(server, 100)
    add_posts(server, 1, kind="video")
    add(app, "#lichen")
    ready(app)
    app.get_by_label("Photos").uncheck()
    app.wait_for_function("shown.length === 1")
    assert text(app) == "post 100"


def test_neither_photos_nor_videos(app, server):
    add_posts(server, 100)
    add(app, "#lichen")
    ready(app)
    app.get_by_label("Videos and GIFs").uncheck()
    before = len(server.requests)
    app.get_by_label("Photos").uncheck()
    expect(app.locator("#end")).to_have_text("Photos and videos are both turned off in Filters.")
    app.wait_for_timeout(200)
    assert len(server.requests) == before and app.locator(".post:visible").count() == 0
    reload(app)
    app.wait_for_timeout(300)
    assert len(server.requests) == before
    app.get_by_label("Photos").check() if app.locator("#filters").get_attribute("open") is not None else (
        app.locator("#filters summary").click(), app.get_by_label("Photos").check())
    ready(app)
    assert text(app) == "post 0"


def test_undo_never_reverts_a_later_checkbox(app, server):
    add_posts(server, 1)
    add(app, "#lichen")
    add(app, "#moss", "Exclude")
    expect(app.locator("#notice")).to_be_visible()
    app.get_by_label("Blur sensitive media").uncheck()
    expect(app.locator("#notice")).to_be_hidden(timeout=500)


def mixed_feed(app, server):
    """60 posts, alternating #lichen and #moss; only #lichen is shown, and post 20 is on screen."""
    for n in range(60):
        add_posts(server, 1, tags=["moss"] if n % 2 else ["lichen"], acct="mo@x.example" if n % 2 else "li@x.example")
    add(app, "#lichen")
    ready(app)
    app.evaluate("goTo(10)")
    assert text(app) == "post 20"


def feed_texts(app):
    app.wait_for_function("state !== 'loading'")
    app.evaluate("async () => { while (state === 'more') await load(); }")
    return [int(t.split()[1]) for t in app.evaluate("shown.map(p => plainText(p.content))")]


SEEN = list(range(0, 21, 2))  # the #lichen posts up to number 20


@pytest.mark.parametrize("value", ["#moss", "@mo@x.example"])
def test_adding_to_show_keeps_the_place(app, server, value):
    mixed_feed(app, server)
    add(app, value)
    app.wait_for_function("tab().show.length === 2 && shown.length > 11 && state !== 'loading'")
    assert text(app) == "post 20"
    assert feed_texts(app) == SEEN + list(range(21, 60))
    app.evaluate("document.activeElement.blur()")
    app.keyboard.press("ArrowDown")
    assert text(app) == "post 21"


def test_undoing_an_addition_keeps_the_place(app, server):
    mixed_feed(app, server)
    add(app, "#moss")
    app.locator("#notice").get_by_role("button", name="Undo").click()
    ready(app, 11)
    assert text(app) == "post 20" and feed_texts(app) == list(range(0, 60, 2))


def test_removing_from_show_keeps_the_place(app, server):
    mixed_feed(app, server)
    add(app, "#moss")
    app.wait_for_function("shown.length > 11 && state !== 'loading'")
    app.evaluate("goTo(13)")
    assert text(app) == "post 23"
    app.get_by_role("button", name="Remove #lichen").click()
    ready(app, 2)
    assert text(app) == "post 23" and feed_texts(app) == list(range(21, 60, 2))


def test_removing_the_source_of_the_current_post_moves_to_the_next(app, server):
    mixed_feed(app, server)
    add(app, "#moss")
    app.wait_for_function("shown.length > 11 && state !== 'loading'")
    app.evaluate("goTo(12)")
    assert text(app) == "post 22"
    app.get_by_role("button", name="Remove #lichen").click()
    ready(app, 2)
    assert text(app) == "post 23" and feed_texts(app) == list(range(21, 60, 2))


def test_adding_to_show_keeps_a_post_that_was_just_excluded(app, server):
    mixed_feed(app, server)
    panel(app).get_by_role("button", name="Exclude @li@x.example").click()
    add(app, "#moss")
    ready(app, 2)
    assert text(app) == "post 20"


def test_adding_at_the_start_begins_with_the_newest_and_at_the_end_with_the_unseen(app, server):
    add_posts(server, 2, tags=["moss"])
    add_posts(server, 2, tags=["lichen"])
    add_posts(server, 1, tags=["fern"])
    server.posts.sort(key=lambda p: p["id"], reverse=True)
    add(app, "#lichen")
    ready(app)
    add(app, "#moss")
    ready(app, 2)
    assert text(app) == "post 0"
    app.evaluate("goTo(99)")
    assert text(app) == "No more posts."
    add(app, "#fern")
    ready(app)
    assert text(app) == "post 4" and app.evaluate("shown.length") == 1


def test_combined_filters_in_the_panel(app, server):
    add_posts(server, 1, tags=["lichen"])
    add_posts(server, 1, tags=["lichen", "macro"])
    add_posts(server, 1, tags=["lichen", "macro", "ai"])
    add(app, "#lichen #macro")
    ready(app)
    assert labels(app, "show") == ["#lichen #macro"] and app.evaluate("shown.length") == 2
    add(app, "#MACRO #lichen")
    expect(app.locator("#notice")).to_have_text("#macro #lichen is already in the list.")
    add(app, "#ai #macro", "Exclude")
    assert app.evaluate("shown.length") == 1
    reload(app)
    ready(app)
    assert text(app) == "post 1" and labels(app, "exclude") == ["#ai #macro"]


def edit(app, label, value=None, key="Enter"):
    app.get_by_role("button", name=f"Edit {label}", exact=True).click()
    if value is not None:
        field(app).fill(value)
        app.keyboard.press(key)


def test_editing_a_filter_in_show(app, server):
    for n in range(40):
        add_posts(server, 1, tags=["lichen", "macro"] if n % 2 else ["lichen"])
    add(app, "#lichen")
    add(app, "#fern")
    ready(app)
    app.evaluate("goTo(5)")
    edit(app, "#lichen")
    assert field(app).input_value() == "#lichen"
    expect(field(app)).to_be_focused()
    field(app).fill("#lichen #macro")
    app.get_by_role("button", name="Save").click()
    ready(app, 2)
    assert labels(app, "show") == ["#lichen #macro", "#fern"]  # same spot in the list
    assert text(app) == "post 5" and feed_texts(app) == [1, 3, 5] + list(range(7, 40, 2))
    assert field(app).input_value() == ""
    edit(app, "#lichen #macro", "#lichen")
    app.wait_for_function("tab().show[0].value === 'lichen'")
    assert text(app) == "post 5"
    app.locator("#notice").get_by_role("button", name="Undo").click()
    assert labels(app, "show") == ["#lichen #macro", "#fern"]


def test_editing_an_exclude_stays_an_exclude(app, server):
    add(app, "give away", "Exclude")
    edit(app, '"give away"')
    assert field(app).input_value() == "give away"
    field(app).fill("#ai")
    app.keyboard.press("Enter")
    assert labels(app, "exclude") == ["#ai"] and labels(app, "show") == []


def test_cancelling_an_edit(app, server):
    add(app, "#lichen")
    for cancel in (lambda: app.keyboard.press("Escape"), lambda: app.get_by_role("button", name="Cancel").click()):
        edit(app, "#lichen")
        expect(app.locator("#show .chip.editing")).to_have_count(1)
        expect(app.get_by_role("button", name="Show", exact=True)).to_be_hidden()
        field(app).fill("#other")
        cancel()
        assert field(app).input_value() == "" and labels(app, "show") == ["#lichen"]
        expect(app.locator(".chip.editing")).to_have_count(0)
        expect(app.get_by_role("button", name="Save")).to_be_hidden()
    add(app, "#moss")
    assert labels(app, "show") == ["#lichen", "#moss"]


def test_mistakes_while_editing(app, server):
    add(app, "#lichen")
    add(app, "#moss")
    edit(app, "#lichen", "#moss")
    expect(app.locator("#notice")).to_have_text("#moss is already in the list.")
    field(app).fill("#")
    app.keyboard.press("Enter")
    expect(app.locator("#notice")).to_contain_text("Use #hashtag")
    field(app).fill("@gone@x.example #moss")
    app.keyboard.press("Enter")
    expect(app.locator("#notice")).to_contain_text("doesn't know")
    assert labels(app, "show") == ["#lichen", "#moss"]
    expect(app.locator(".chip.editing .name")).to_have_text("#lichen")


def test_saving_without_changes(app, server):
    add_posts(server, 3)
    add(app, "#lichen")
    ready(app)
    requests = len(server.requests)
    edit(app, "#lichen", "#Lichen")
    expect(app.locator(".chip.editing")).to_have_count(0)
    assert field(app).input_value() == "" and labels(app, "show") == ["#lichen"]
    assert len(server.requests) == requests


def test_removing_the_filter_being_edited(app, server):
    add(app, "#lichen")
    add(app, "#moss")
    edit(app, "#lichen")
    app.get_by_role("button", name="Remove #lichen").click()
    assert field(app).input_value() == ""
    expect(app.get_by_role("button", name="Show", exact=True)).to_be_visible()
    assert labels(app, "show") == ["#moss"]
