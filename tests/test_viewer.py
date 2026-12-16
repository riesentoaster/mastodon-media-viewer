import pytest
from playwright.sync_api import expect


def start(app, show=(("tag", "lichen"),), exclude=(), **settings):
    show = [{"type": t, "value": v} for t, v in show]
    app.evaluate("([lists, s]) => { Object.assign(tab(), lists); Object.assign(settings, s); start(); }", [{"show": show, "exclude": list(exclude)}, settings])


def add_posts(server, n, **kw):
    for _ in range(n):
        server.add(text=f"<p>post {len(server.posts)}</p>", **kw)


def panel(app):
    """The panel that fills the screen right now."""
    app.evaluate("() => { document.querySelector('[data-seen]')?.removeAttribute('data-seen'); }")
    app.evaluate("""() => {
        const box = document.getElementById('feed').getBoundingClientRect();
        document.elementFromPoint(box.left + 5, box.top + box.height / 2).closest('.post, #end').dataset.seen = '';
    }""")
    return app.locator("[data-seen]")


def text(app):
    p = panel(app)
    return p.locator(".text").inner_text() if p.get_attribute("id") != "end" else p.inner_text().strip()


def count(app):
    return panel(app).locator(".count").inner_text()


def ready(app, n=0):
    app.wait_for_function("n => shown.length > n && state !== 'loading'", arg=n)


def tap(app, x=0.6):
    box = panel(app).locator(".stage").bounding_box()
    app.mouse.click(box["x"] + box["width"] * x, box["y"] + box["height"] / 2)


def exclude(app, kind, value):
    app.evaluate("f => { tab().exclude.push(f); render(); }", {"type": kind, "value": value})


def test_tap_goes_through_photos_then_posts(app, server):
    add_posts(server, 1, media=3)
    add_posts(server, 1)
    start(app)
    ready(app)
    seen = [count(app)]
    for _ in range(2):
        tap(app)
        seen.append(count(app))
    assert seen == ["1 of 3", "2 of 3", "3 of 3"] and text(app) == "post 0"
    tap(app)
    assert text(app) == "post 1"
    expect(panel(app).locator(".count")).to_be_hidden()
    tap(app, 0.1)
    assert text(app) == "post 0" and count(app) == "3 of 3"


def test_shows_one_photo_at_a_time(app, server):
    add_posts(server, 1, media=3, description="moss")
    start(app)
    ready(app)
    tap(app)
    visible = panel(app).locator("img:visible")
    assert visible.count() == 1
    assert visible.get_attribute("src").endswith("1-1.svg") and visible.get_attribute("alt") == "moss"


def test_arrow_keys(app, server):
    add_posts(server, 3, media=2)
    start(app)
    ready(app)
    app.keyboard.press("ArrowUp")
    assert text(app) == "post 0"
    app.keyboard.press("ArrowRight")
    assert (text(app), count(app)) == ("post 0", "2 of 2")
    app.keyboard.press("ArrowDown")
    app.keyboard.press("ArrowDown")
    assert text(app) == "post 2"
    app.keyboard.press("ArrowUp")
    app.keyboard.press("ArrowLeft")
    assert (text(app), count(app)) == ("post 0", "2 of 2")


def test_arrows_ignored_in_text_field_or_with_modifier(app, server):
    add_posts(server, 2)
    start(app)
    ready(app)
    app.keyboard.press("Shift+ArrowDown")
    app.evaluate("() => { const i = document.createElement('input'); document.body.append(i); i.focus(); }")
    app.keyboard.press("ArrowDown")
    app.keyboard.press("ArrowRight")
    assert text(app) == "post 0"


def test_swipe_updates_current(app, server):
    add_posts(server, 4)
    start(app)
    ready(app)
    app.mouse.move(300, 400)
    app.mouse.wheel(0, 500)
    app.wait_for_function("current === 1")
    app.keyboard.press("ArrowRight")
    assert text(app) == "post 2"


def test_loads_more_before_the_end(app, server):
    add_posts(server, 100)
    start(app)
    ready(app)
    for n in range(1, 100):
        app.wait_for_function("n => shown.length > n", arg=n)
        app.keyboard.press("ArrowDown")
        assert text(app) == f"post {n}"
    app.keyboard.press("ArrowDown")
    expect(app.locator("#end")).to_have_text("No more posts.")
    assert text(app) == "No more posts."


def test_render_after_exclude(app, server):
    server.add(text="<p>a</p>", acct="a@x.example")
    server.add(text="<p>b</p>", acct="b@x.example", media=2)
    server.add(text="<p>c</p>", acct="c@x.example")
    start(app)
    ready(app)
    app.keyboard.press("ArrowDown")
    app.keyboard.press("ArrowRight")
    exclude(app, "account", "a@x.example")
    assert (text(app), count(app)) == ("b", "2 of 2")
    exclude(app, "account", "b@x.example")
    assert text(app) == "c"


def test_exclude_everything_and_bring_it_back(app, server):
    add_posts(server, 3)
    start(app)
    ready(app)
    app.wait_for_function("state === 'end'")
    app.keyboard.press("ArrowDown")
    exclude(app, "tag", "lichen")
    assert text(app) == "No posts left. Change your filters to see more."
    app.evaluate("() => { tab().exclude = []; render(); }")
    assert text(app) == "post 1"


def test_paused_offers_to_keep_looking(app, server):
    add_posts(server, 250, tags=["lichen", "moss"])
    server.add(text="<p>found</p>")
    start(app, exclude=[{"type": "tag", "value": "moss"}])
    expect(app.locator("#end")).to_contain_text("Nothing new in the last few pages because of your filters.")
    assert len(server.requests) == 5
    app.get_by_role("button", name="Keep looking").click()
    app.wait_for_function("shown.length === 1")
    assert text(app) == "found"


def test_connection_drop_keeps_place(app, server):
    add_posts(server, 60)
    server.fail = {"max_id": "abort"}
    start(app)
    ready(app)
    for _ in range(40):
        app.keyboard.press("ArrowDown")
    expect(app.locator("#end")).to_contain_text("Couldn't reach mastodon.social, or it isn't a Mastodon server.")
    app.keyboard.press("ArrowUp")
    assert text(app) == "post 39"
    app.keyboard.press("ArrowDown")
    server.fail = {}
    app.get_by_role("button", name="Retry").click()
    ready(app, 40)
    assert text(app) == "post 40"


@pytest.mark.parametrize("how,message", [
    (422, "mastodon.social needs a login to read this. Choose another server in Filters."),
    (429, "mastodon.social is limiting requests until"),
    (500, "mastodon.social couldn't answer this request."),
])
def test_error_messages(app, server, how, message):
    server.fail = {"/timelines/": how}
    start(app)
    expect(app.locator("#end")).to_contain_text(message)


def test_dropped_source_is_named(app, server):
    add_posts(server, 1)
    start(app, show=(("tag", "lichen"), ("account", "gone@example.com")))
    expect(app.locator("#notice")).to_contain_text("Couldn't load @gone@example.com.")
    assert text(app) == "post 0"


def test_blur(app, server):
    add_posts(server, 1, media=2, sensitive=True, spoiler_text="Big spider")
    add_posts(server, 1)
    start(app)
    ready(app)
    blurred = "() => getComputedStyle(document.querySelector('.post .media')).filter !== 'none'"
    assert app.evaluate(blurred)
    expect(panel(app).locator(".warning")).to_contain_text("Big spider")
    tap(app)
    assert not app.evaluate(blurred) and count(app) == "1 of 2"
    expect(panel(app).locator(".warning")).to_be_hidden()
    tap(app)
    assert count(app) == "2 of 2"
    start(app, blur=False)
    ready(app)
    assert not app.evaluate(blurred)


def test_video_click_does_not_navigate(app, server):
    add_posts(server, 1, kind="video")
    add_posts(server, 1)
    start(app)
    ready(app)
    video = panel(app).locator("video")
    assert video.evaluate("v => [v.controls, v.autoplay]") == [True, False]
    tap(app)
    assert text(app) == "post 0"


def test_unsafe_content(app, server):
    server.add(text='<p>x</p><img src=x onerror="window.hacked=1">', url="javascript:alert(1)")
    server.add(url="https://example.com/ok")
    start(app)
    ready(app)
    links = app.locator(".post .meta a")
    assert app.locator(".post").count() == 2
    assert links.evaluate_all("all => all.map(a => a.href)") == ["https://example.com/ok"]
    assert app.evaluate("window.hacked") is None
    assert links.get_attribute("rel") == "noopener"


def test_trailing_hashtags_become_chips(app, server):
    server.add(text="<p>Nice</p><p>#Lichen #moss</p>", tags=["lichen", "moss"], spoiler_text="Plants")
    start(app)
    ready(app)
    assert text(app) == "Nice"
    assert panel(app).locator(".chip .name").all_inner_texts() == ["@ana@example.com", "#lichen", "#moss"]
    expect(panel(app).locator(".info")).to_contain_text("Plants")


def test_narrow_layout(app, server):
    add_posts(server, 2, tags=["lichen"] + [f"averylonghashtagnumber{n}" for n in range(30)])
    app.set_viewport_size({"width": 390, "height": 800})
    start(app)
    ready(app)
    stage, info = (panel(app).locator(s).bounding_box() for s in (".stage", ".info"))
    assert info["y"] >= stage["y"] + stage["height"] - 1 and info["height"] <= 800 * 0.34 + 1
    assert app.evaluate("document.documentElement.scrollWidth") == 390


def test_resize_keeps_the_post(app, server):
    add_posts(server, 10)
    start(app)
    ready(app)
    for _ in range(6):
        app.keyboard.press("ArrowDown")
    app.set_viewport_size({"width": 500, "height": 500})
    app.wait_for_timeout(300)
    assert text(app) == "post 6" and app.evaluate("current") == 6


def mid_swipe(app, position):
    """Leave the feed between two posts, as a finger would."""
    app.evaluate("""p => { const f = document.getElementById('feed'); f.style.scrollSnapType = 'none'; f.scrollTop = p * f.clientHeight; }""", position)


def where(app):
    return round(app.evaluate("() => { const f = document.getElementById('feed'); return f.scrollTop / f.clientHeight; }"), 1)


def test_loading_does_not_interrupt_a_swipe(app, server):
    add_posts(server, 80)
    server.hold("max_id")
    start(app)
    app.wait_for_function("shown.length === 40")
    app.evaluate("goTo(34)")
    mid_swipe(app, 34.4)
    server.release()
    app.wait_for_function("shown.length === 80")
    app.wait_for_timeout(200)
    assert where(app) == 34.4


def test_pausing_mid_swipe_does_not_move_the_post(app, server):
    add_posts(server, 10)
    start(app)
    ready(app)
    mid_swipe(app, 1.6)
    app.wait_for_function("current === 2")
    assert where(app) == 1.6


def test_login_reason_is_shown_when_only_hashtags_need_it(app, server):
    add_posts(server, 1, tags=[])
    server.fail = {"/timelines/": 422}
    start(app, show=(("tag", "lichen"), ("account", "ana@example.com")))
    expect(app.locator("#notice")).to_contain_text("mastodon.social needs a login to read this.")
    expect(app.locator("#notice")).to_contain_text("Couldn't load #lichen.")


def test_unexpected_answer_is_reported(app, server):
    add_posts(server, 1)
    server.posts[0]["account"] = None
    start(app)
    expect(app.locator("#end")).to_contain_text("mastodon.social couldn't answer this request.")
    expect(app.get_by_role("button", name="Retry")).to_be_visible()


def test_links_in_text(app, server):
    server.add(text='<p>See <a href="https://blog.example/a?b=1&amp;c=2"><span class="invisible">https://</span>blog.example/a</a>'
                    ' by <a href="https://x.example/@bo" class="u-url mention">@<span>bo</span></a>'
                    ' <a href="javascript:alert(1)">bad</a> <a href="/relative">odd</a></p>'
                    '<p><a href="https://x.example/tags/moss" rel="tag">#<span>moss</span></a></p>')
    start(app)
    ready(app)
    assert text(app) == "See https://blog.example/a by @bo bad odd"
    links = app.locator(".text a")
    assert links.evaluate_all("as => as.map(a => [a.textContent, a.getAttribute('href'), a.target, a.rel])") == [
        ["https://blog.example/a", "https://blog.example/a?b=1&c=2", "_blank", "noopener"],
        ["@bo", "https://x.example/@bo", "_blank", "noopener"],
    ]
    with app.expect_popup() as popup:
        links.nth(1).click()
    popup.value.close()
    assert text(app).startswith("See")


def test_link_before_trailing_hashtags(app, server):
    server.add(text='<p>One</p><p>Two <a href="https://a.example">https://a.example</a></p><p>#lichen #moss</p>')
    start(app)
    ready(app)
    assert text(app) == "One\n\nTwo https://a.example"


def test_profile_link(app, server):
    add_posts(server, 1, acct="ana@example.com")
    add_posts(server, 1, acct="eve@example.com")
    server.accounts["eve@example.com"]["url"] = "javascript:alert(1)"
    start(app)
    ready(app)
    link = panel(app).get_by_role("link", name="Open profile")
    assert link.get_attribute("href") == "https://example.com/@ana@example.com"
    assert link.get_attribute("target") == "_blank" and link.get_attribute("rel") == "noopener"
    app.keyboard.press("ArrowDown")
    assert text(app) == "post 1"
    expect(panel(app).get_by_text("Open profile")).to_have_count(0)
