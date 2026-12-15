"""Tabs, each with its own Show and Exclude lists."""
import json

import pytest
from playwright.sync_api import expect

from test_panel import KEY, add, field, labels, saved
from test_seen import come_back, look_at, numbers
from test_viewer import add_posts, panel, ready, text


def names(app):
    return app.locator("#tabs .name").all_text_contents()


def active(app):
    return app.locator("#tabs [aria-current=true]").text_content()


def new_tab(app, *show):
    app.get_by_role("button", name="Add a tab").click()
    for value in show:
        add(app, value)


def switch(app, name):
    app.locator("#tabs").get_by_role("button", name=name, exact=True).click()


def two_tabs(app, server):
    """#lichen (posts 0-19) and #moss (posts 20-39), with #moss open."""
    add_posts(server, 20)
    add_posts(server, 20, tags=["moss"])
    add(app, "#lichen")
    ready(app)
    new_tab(app, "#moss")
    ready(app)


def test_first_tab_is_named_after_its_filters(app, server):
    assert names(app) == ["New tab"]
    add(app, "#lichen")
    add(app, "#Moss #Macro")
    assert names(app) == ["#lichen, #moss #macro"]


def test_account_names_are_short_in_tabs(app, server):
    server.add(acct="ana@example.com")
    add(app, "@ana@example.com")
    expect(app.locator("#tabs .name")).to_have_text("@ana")
    expect(app.locator("#tabs .name")).to_have_attribute("title", "@ana@example.com")


def test_new_tab_is_empty_and_ready_for_typing(app, server):
    add_posts(server, 3)
    add(app, "#lichen")
    add(app, "#ai", "Exclude")
    ready(app)
    app.locator("#filters summary").click()
    new_tab(app)
    assert names(app) == ["#lichen", "New tab"] and active(app) == "New tab"
    assert labels(app, "show") == labels(app, "exclude") == []
    assert text(app) == "Add a hashtag or account above to start."
    expect(app.locator("#filters")).to_have_attribute("open", "")
    expect(field(app)).to_be_focused()


def test_tabs_have_separate_filters(app, server):
    two_tabs(app, server)
    add(app, "#ai", "Exclude")
    assert text(app) == "post 20"
    switch(app, "#lichen")
    assert text(app) == "post 0"
    assert labels(app, "show") == ["#lichen"] and labels(app, "exclude") == []
    add(app, "spam", "Exclude")
    switch(app, "#moss")
    assert labels(app, "show") == ["#moss"] and labels(app, "exclude") == ["#ai"]


def test_options_are_shared(app, server):
    two_tabs(app, server)
    app.get_by_label("Blur").uncheck()
    switch(app, "#lichen")
    expect(app.get_by_label("Blur")).not_to_be_checked()


def test_switching_keeps_the_place_without_requests(app, server):
    two_tabs(app, server)
    look_at(app, 8)
    switch(app, "#lichen")
    look_at(app, 5)
    server.requests.clear()
    switch(app, "#moss")
    assert text(app) == "post 27"
    switch(app, "#lichen")
    assert text(app) == "post 4"
    assert server.requests == []
    app.evaluate("goTo(5)")
    assert text(app) == "post 5"
    assert app.locator(".post").count() == 20


def test_switching_keeps_the_end(app, server):
    two_tabs(app, server)
    app.evaluate("goTo(99)")
    assert text(app) == "No more posts."
    switch(app, "#lichen")
    switch(app, "#moss")
    assert text(app) == "No more posts."


def test_switching_drops_a_post_that_was_just_excluded(app, server):
    add_posts(server, 1, tags=["moss", "ai"])
    add_posts(server, 1, tags=["moss"])
    add(app, "#moss")
    ready(app)
    panel(app).get_by_role("button", name="Exclude #ai").click()
    assert text(app) == "post 0"
    new_tab(app)
    switch(app, "#moss")
    assert text(app) == "post 1"


def test_options_changed_in_another_tab(app, server):
    add_posts(server, 3)
    add_posts(server, 1, tags=["moss"])
    add_posts(server, 1, tags=["moss"], kind="video")
    add(app, "#lichen")
    ready(app)
    new_tab(app, "#moss")
    ready(app)
    switch(app, "#lichen")
    app.get_by_label("Photos").uncheck()
    switch(app, "#moss")
    assert text(app) == "post 4"


def test_changing_the_server_restarts_every_tab(app, server):
    two_tabs(app, server)
    app.locator("#server").fill("mas.to")
    app.keyboard.press("Enter")
    ready(app)
    server.requests.clear()
    switch(app, "#lichen")
    ready(app)
    assert text(app) == "post 0"
    assert server.requests and all("//mas.to/" in r for r in server.requests)


@pytest.mark.parametrize("answer_while_away", [True, False])
def test_switching_while_loading(app, server, answer_while_away):
    add_posts(server, 20)
    add_posts(server, 20, tags=["moss"])
    add(app, "#lichen")
    ready(app)
    server.hold("tag/moss")
    new_tab(app, "#moss")
    app.wait_for_function("state === 'loading'")
    switch(app, "#lichen")
    assert text(app) == "post 0"
    if answer_while_away:
        server.release()
        app.wait_for_timeout(200)
        assert text(app) == "post 0" and app.evaluate("shown.length") == 20
    switch(app, "#moss")
    if not answer_while_away:
        server.release()
    ready(app)
    assert text(app) == "post 20"
    assert numbers(app) == list(range(20, 40))
    assert len([r for r in server.requests if "tag/moss" in r and "max_id" not in r]) == 1


def test_failing_while_away(app, server):
    add_posts(server, 5)
    add(app, "#lichen")
    ready(app)
    server.fail["tag/moss"] = "abort"
    server.hold("tag/moss")
    new_tab(app, "#moss")
    app.wait_for_function("state === 'loading'")
    switch(app, "#lichen")
    server.release()
    app.wait_for_timeout(200)
    assert text(app) == "post 0"
    switch(app, "#moss")
    expect(app.locator("#end")).to_contain_text("Couldn't reach")


def test_unusable_answer_while_away(app, server):
    add_posts(server, 5)
    server.add(tags=["moss"], media_attachments=None)
    add(app, "#lichen")
    ready(app)
    server.hold("tag/moss")
    new_tab(app, "#moss")
    app.wait_for_function("state === 'loading'")
    switch(app, "#lichen")
    before = app.evaluate("state")
    server.release()
    app.wait_for_timeout(200)
    assert app.evaluate("state") == before
    switch(app, "#moss")
    expect(app.locator("#end")).to_contain_text("couldn't answer")


def test_switching_during_an_account_lookup(app, server):
    two_tabs(app, server)
    server.add(acct="ana@example.com")
    server.hold("lookup")
    add(app, "@ana@example.com")
    switch(app, "#lichen")
    server.release()
    expect(app.locator("#notice")).to_contain_text("wasn't added")
    assert names(app) == ["#lichen", "#moss"]


def test_close_and_undo(app, server):
    two_tabs(app, server)
    look_at(app, 6)
    server.requests.clear()
    app.get_by_role("button", name="Close #moss").click()
    assert names(app) == ["#lichen"] and text(app) == "post 0"
    expect(app.locator("#notice")).to_contain_text("Closed #moss")
    app.locator("#notice").get_by_role("button", name="Undo").click()
    assert names(app) == ["#lichen", "#moss"] and active(app) == "#moss"
    assert text(app) == "post 25" and server.requests == []


def test_only_the_open_tab_can_be_closed_and_never_the_last(app, server):
    two_tabs(app, server)
    expect(app.get_by_role("button", name="Close #lichen")).to_have_count(0)
    switch(app, "#lichen")
    app.get_by_role("button", name="Close #lichen").click()
    assert names(app) == ["#moss"] and active(app) == "#moss"
    expect(app.locator("#tabs .remove")).to_have_count(0)


def test_undo_never_reaches_into_another_tab(app, server):
    two_tabs(app, server)
    add(app, "#ai", "Exclude")
    switch(app, "#lichen")
    expect(app.locator("#notice")).to_be_hidden()


def test_editing_stops_when_switching(app, server):
    two_tabs(app, server)
    app.get_by_role("button", name="Edit #moss").click()
    switch(app, "#lichen")
    assert field(app).input_value() == ""
    expect(app.get_by_role("button", name="Show", exact=True)).to_be_visible()


def test_reload_returns_to_the_open_tab_and_loads_only_that(app, server):
    two_tabs(app, server)
    new_tab(app)
    switch(app, "#moss")
    come_back(app, server)
    assert names(app) == ["#lichen", "#moss", "New tab"] and active(app) == "#moss"
    assert not any("lichen" in r for r in server.requests)


def test_settings_from_before_tabs(app, server):
    add_posts(server, 30)
    tag = {"type": "tag", "value": "lichen"}
    ban = {"type": "text", "value": "spam"}
    old = {"show": [tag], "exclude": [ban], "photos": True, "videos": False, "blur": False, "skipSeen": True, "server": "mas.to"}
    seen = {"mas.to": [{**tag, "ranges": [[server.posts[0]["id"], server.posts[9]["id"]]]}]}
    app.evaluate("([k, s, seen]) => { localStorage.setItem(k, s); localStorage.setItem(k + '-seen', seen); }",
                 [KEY, json.dumps(old), json.dumps(seen)])
    app.reload()
    ready(app)
    assert names(app) == ["#lichen"] and labels(app, "exclude") == ['"spam"']
    assert text(app) == "post 10"
    expect(app.get_by_label("Videos")).not_to_be_checked()
    add(app, "#ai", "Exclude")
    assert [len(t["exclude"]) for t in saved(app)["tabs"]] == [2]


def test_posts_hidden_in_one_tab_are_not_seen_in_another(app, server):
    for i in range(20):
        add_posts(server, 1, tags=["lichen", "macro"] if i % 2 else ["lichen"])
    add(app, "#lichen")
    add(app, "#macro", "Exclude")
    ready(app)
    look_at(app, 10)
    new_tab(app, "#lichen")
    ready(app)
    come_back(app, server)
    ready(app)
    assert 3 in numbers(app)


def test_reset_seen_posts_covers_every_tab(app, server):
    two_tabs(app, server)
    look_at(app, 8)
    switch(app, "#lichen")
    look_at(app, 5)
    come_back(app, server)
    assert numbers(app)[0] == 5
    app.locator("#filters summary").click()
    app.get_by_role("button", name="Reset seen posts").click()
    ready(app)
    assert numbers(app)[0] == 0
    switch(app, "#moss")
    ready(app)
    assert numbers(app)[0] == 20


def test_many_tabs_leave_room_for_the_filters_line(app, server):
    for size in [(1200, 800), (390, 800)]:
        app.set_viewport_size({"width": size[0], "height": size[1]})
        for _ in range(8):
            new_tab(app)
        assert app.evaluate("document.documentElement.scrollWidth <= innerWidth")
        for part in [app.locator("#tabs [aria-current=true]"), app.locator("#tabs .new")]:
            box = part.bounding_box()
            label = app.locator("#filters summary span").first.bounding_box()
            assert box["x"] >= 0 and box["x"] + box["width"] <= label["x"]
