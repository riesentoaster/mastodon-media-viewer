"""Videos play with sound while they're on screen, and are paused and muted otherwise."""
import json

from test_panel import KEY, add
from test_viewer import add_posts, count, exclude, ready, start, tap, text


def videos(app):
    """(playing, muted) for every video, in feed order."""
    return [tuple(v) for v in app.evaluate("() => [...document.querySelectorAll('video')].map(v => [!v.paused, v.muted])")]


def wait_until_moving(app, n=0):
    app.wait_for_function("n => { const v = document.querySelectorAll('video')[n]; return !v.paused && v.currentTime > 0.1; }", arg=n)


PLAYING, OFF = (True, False), (False, True)


def test_only_the_video_on_screen_plays(app, server):
    add_posts(server, 2, kind="video")
    start(app)
    ready(app)
    wait_until_moving(app, 0)
    assert videos(app) == [PLAYING, OFF]
    app.keyboard.press("ArrowDown")
    wait_until_moving(app, 1)
    assert videos(app) == [OFF, PLAYING]


def test_leaving_pauses_and_mutes_and_returning_plays_again(app, server):
    add_posts(server, 1, kind="video")
    add_posts(server, 1)
    start(app)
    ready(app)
    wait_until_moving(app)
    app.keyboard.press("ArrowDown")
    assert videos(app) == [OFF]
    app.keyboard.press("ArrowUp")
    assert videos(app) == [PLAYING]


def test_swiping_away_pauses_and_mutes(app, server):
    add_posts(server, 1, kind="video")
    add_posts(server, 1)
    start(app)
    ready(app)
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
    exclude(app, "account", "loud@x.example")
    assert text(app) == "post 1" and videos(app) == [OFF]


def test_changing_filters_stops_the_old_video(app, server):
    add_posts(server, 1, kind="video")
    start(app)
    ready(app)
    app.evaluate("() => { window.old = document.querySelector('video'); start(); }")
    assert app.evaluate("[old.paused, old.muted]") == [True, True]


def test_loading_more_leaves_the_video_as_the_user_set_it(app, server):
    add_posts(server, 1, kind="video")
    add_posts(server, 60)
    start(app)
    ready(app)
    wait_until_moving(app)
    app.evaluate("() => { document.querySelector('video').muted = true; return load(); }")
    assert videos(app) == [(True, True)]
    app.evaluate("() => { document.querySelector('video').pause(); render(); }")
    assert videos(app) == [(False, True)]


def test_hiding_the_tab_pauses_and_mutes(app, server):
    add_posts(server, 1, kind="video")
    start(app)
    ready(app)
    wait_until_moving(app)
    hide = "h => { Object.defineProperty(document, 'hidden', { value: h, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); }"
    app.evaluate(hide, True)
    assert videos(app) == [OFF]
    app.evaluate(hide, False)
    assert videos(app) == [PLAYING]


def test_plays_muted_until_the_browser_allows_sound(app, server):
    """Right after opening the page there's been no tap or key yet, so browsers refuse sound."""
    add_posts(server, 2, kind="video")
    saved = json.dumps({"show": [{"type": "tag", "value": "lichen"}]})
    app.evaluate(f"s => localStorage.setItem('{KEY}', s)", saved)
    app.reload()
    app.wait_for_timeout(1500)  # don't look earlier: Playwright's evaluate() itself counts as a user action
    wait_until_moving(app, 0)
    assert videos(app) == [(True, True), OFF]
    app.keyboard.press("ArrowDown")
    wait_until_moving(app, 1)
    assert videos(app) == [OFF, PLAYING]


def set_muted(app, n, muted):
    """What the sound button in the video's own controls does."""
    app.evaluate("([n, m]) => { document.querySelectorAll('video')[n].muted = m; }", [n, muted])
    app.wait_for_timeout(50)


def test_muting_one_video_mutes_the_ones_after_it(app, server):
    add_posts(server, 4, kind="video")
    start(app)
    ready(app)
    wait_until_moving(app, 0)
    set_muted(app, 0, True)
    app.keyboard.press("ArrowDown")
    wait_until_moving(app, 1)
    app.keyboard.press("ArrowDown")
    wait_until_moving(app, 2)
    assert videos(app) == [OFF, OFF, (True, True), OFF]
    set_muted(app, 2, False)
    app.keyboard.press("ArrowDown")
    wait_until_moving(app, 3)
    assert videos(app) == [OFF, OFF, OFF, PLAYING]
    app.keyboard.press("ArrowUp")
    assert videos(app) == [OFF, OFF, PLAYING, OFF]


def test_leaving_a_video_does_not_count_as_muting(app, server):
    add_posts(server, 3, kind="video")
    start(app)
    ready(app)
    for key in ["ArrowDown", "ArrowUp", "ArrowDown", "ArrowDown"]:
        app.keyboard.press(key)
    app.wait_for_timeout(200)
    app.keyboard.press("ArrowUp")
    wait_until_moving(app, 1)
    assert videos(app) == [OFF, PLAYING, OFF]


def test_turning_the_volume_to_zero_counts_as_muting(app, server):
    add_posts(server, 2, kind="video")
    start(app)
    ready(app)
    app.evaluate("() => { document.querySelector('video').volume = 0; }")
    app.wait_for_timeout(50)
    app.keyboard.press("ArrowDown")
    assert videos(app) == [OFF, (True, True)]


def test_changing_filters_keeps_the_sound_choice(app, server):
    add_posts(server, 1, kind="video")
    start(app)
    ready(app)
    set_muted(app, 0, True)
    start(app)
    ready(app)
    assert videos(app) == [(True, True)]


def test_keys_work_after_using_a_video(app, server):
    add_posts(server, 1, kind="video")
    add_posts(server, 3)
    start(app)
    ready(app)
    wait_until_moving(app)
    app.locator("video").click()
    app.keyboard.press("ArrowDown")
    assert text(app) == "post 1" and app.evaluate("document.querySelector('video').volume") == 1
    app.keyboard.press("ArrowUp")
    app.wait_for_timeout(600)  # or the two clicks count as a double click, which means fullscreen
    app.locator("video").click()
    assert app.evaluate("document.fullscreenElement") is None
    app.mouse.wheel(0, 500)
    app.wait_for_function("current === 1")
    app.keyboard.press("Space")
    app.wait_for_timeout(100)
    assert videos(app) == [OFF]
    app.keyboard.press("ArrowDown")
    assert text(app) == "post 2"
