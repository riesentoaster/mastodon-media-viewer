"""Videos play while they're on screen, and are paused and muted otherwise."""
from test_panel import add
from test_viewer import add_posts, count, exclude, ready, start, tap, text


def videos(app):
    """(playing, muted) for every video, in feed order."""
    return [tuple(v) for v in app.evaluate("() => [...document.querySelectorAll('video')].map(v => [!v.paused, v.muted])")]


def wait_until_moving(app, n=0):
    app.wait_for_function("n => { const v = document.querySelectorAll('video')[n]; return !v.paused && v.currentTime > 0.1; }", arg=n)


def unmute(app, n=0):
    app.evaluate("n => { document.querySelectorAll('video')[n].muted = false; }", n)


PLAYING, OFF = (True, True), (False, True)


def test_only_the_video_on_screen_plays(app, server):
    add_posts(server, 2, kind="video")
    start(app)
    ready(app)
    wait_until_moving(app, 0)
    assert videos(app) == [PLAYING, OFF]
    app.keyboard.press("ArrowDown")
    wait_until_moving(app, 1)
    assert videos(app) == [OFF, PLAYING]


def test_leaving_pauses_and_mutes_and_returning_plays_muted(app, server):
    add_posts(server, 1, kind="video")
    add_posts(server, 1)
    start(app)
    ready(app)
    wait_until_moving(app)
    unmute(app)
    app.keyboard.press("ArrowDown")
    assert videos(app) == [OFF]
    app.keyboard.press("ArrowUp")
    assert videos(app) == [PLAYING]


def test_swiping_away_pauses_and_mutes(app, server):
    add_posts(server, 1, kind="video")
    add_posts(server, 1)
    start(app)
    ready(app)
    unmute(app)
    app.mouse.move(300, 600)
    app.mouse.wheel(0, 500)
    app.wait_for_function("current === 1")
    assert videos(app) == [OFF]


def test_gif_plays_and_loops(app, server):
    add_posts(server, 1, kind="gifv")
    start(app)
    ready(app)
    wait_until_moving(app)
    assert app.evaluate("document.querySelector('video').loop")


def test_video_among_photos(app, server):
    add_posts(server, 1, kind=["image", "video", "image"])
    start(app)
    ready(app)
    assert videos(app) == [OFF]
    tap(app)
    wait_until_moving(app)
    unmute(app)
    # Clicking a video uses its own controls, so the counter is the way on.
    app.locator(".post .count").click()
    assert count(app) == "3 of 3" and videos(app) == [OFF]


def test_sensitive_video_waits_until_revealed(app, server):
    add_posts(server, 1, kind="video", sensitive=True)
    start(app)
    ready(app)
    assert videos(app) == [OFF]
    tap(app)
    wait_until_moving(app)


def test_unticking_blur_starts_the_video(app, server):
    add_posts(server, 1, kind="video", sensitive=True)
    add(app, "#lichen")
    ready(app)
    assert videos(app) == [OFF]
    app.get_by_label("Blur sensitive media").uncheck()
    wait_until_moving(app)


def test_excluding_stops_the_video(app, server):
    add_posts(server, 1, kind="video", acct="loud@x.example")
    add_posts(server, 1)
    start(app)
    ready(app)
    unmute(app)
    exclude(app, "account", "loud@x.example")
    assert text(app) == "post 1" and videos(app) == [OFF]


def test_changing_filters_stops_the_old_video(app, server):
    add_posts(server, 1, kind="video")
    start(app)
    ready(app)
    unmute(app)
    app.evaluate("() => { window.old = document.querySelector('video'); start(); }")
    assert app.evaluate("[old.paused, old.muted]") == [True, True]


def test_loading_more_leaves_the_video_as_the_user_set_it(app, server):
    add_posts(server, 1, kind="video")
    add_posts(server, 60)
    start(app)
    ready(app)
    wait_until_moving(app)
    unmute(app)
    app.evaluate("load()")
    assert videos(app) == [(True, False)]
    app.evaluate("() => { document.querySelector('video').pause(); render(); }")
    assert videos(app) == [(False, False)]


def test_hiding_the_tab_pauses_and_mutes(app, server):
    add_posts(server, 1, kind="video")
    start(app)
    ready(app)
    wait_until_moving(app)
    unmute(app)
    hide = "h => { Object.defineProperty(document, 'hidden', { value: h, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); }"
    app.evaluate(hide, True)
    assert videos(app) == [OFF]
    app.evaluate(hide, False)
    assert videos(app) == [PLAYING]
