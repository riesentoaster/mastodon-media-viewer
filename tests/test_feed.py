import pytest

MASTODON = "mastodon.social"


def tags(*names):
    return [{"type": "tag", "value": n} for n in names]


def account(value):
    return {"type": "account", "value": value}


def open_feed(app, show, allowed="() => true"):
    app.evaluate(f"show => {{ window.feed = createFeed('{MASTODON}', show, {allowed}); }}", show)


def load(app, method="loadMore"):
    """One load, as {ids, status, kind, failed}."""
    return app.evaluate("""async method => {
        const r = await feed[method]();
        return { ids: r.posts.map(p => p.id), uris: r.posts.map(p => p.uri), status: r.status, kind: r.error?.kind,
                 failed: r.failed.map(f => [f.label, f.error.kind]) };
    }""", method)


def load_all(app):
    ids = []
    for _ in range(50):
        r = load(app)
        ids += r["ids"]
        if r["status"] != "more":
            return ids, r["status"]
    raise AssertionError("the feed never ended")


def test_seven_tags_use_two_requests(app, server):
    for n in range(1, 8):
        server.add(tags=[f"t{n}"])
    open_feed(app, tags("t1", "t2", "t3", "t4", "t5", "t6", "zürich"))
    load(app)
    first, second = server.requests[:2]
    assert "/tag/t1?" in first and first.count("any[]=") == 4
    assert "/tag/t6?" in second and second.count("any[]=") == 1 and "any[]=zürich" in second
    assert "only_media=true" in first and "limit=40" in first


def test_merges_newest_first_without_duplicates(app, server):
    for n in range(60):
        server.add(tags=["t1", "t6"] if n % 5 == 0 else ["t1"] if n % 2 else ["t6"],
                   acct="ana@example.com" if n % 3 else "bo@example.com")
    server.add(tags=[], acct="bo@example.com")
    open_feed(app, tags("t1", "t2", "t3", "t4", "t5", "t6") + [account("bo@example.com")])
    assert load_all(app) == ([p["id"] for p in server.posts], "end")


def test_sparse_source_is_not_skipped_past(app, server):
    for n in range(101):
        server.add(tags=["busy"]) if n != 50 else server.add(tags=[], acct="quiet@example.com")
    open_feed(app, tags("busy") + [account("quiet@example.com")])
    ids, _ = load_all(app)
    assert ids.index(server.posts[50]["id"]) == 50 and len(ids) == 101


def test_drops_unusable_media(app, server):
    server.add(kind="audio")
    server.add(media=0)
    mixed = server.add(media=2)
    mixed["media_attachments"][0]["type"] = "unknown"
    open_feed(app, tags("lichen"))
    assert load_all(app)[0] == [mixed["id"]]
    open_feed(app, tags("lichen"))
    assert app.evaluate("async () => (await feed.loadMore()).posts[0].media_attachments.length") == 1


def test_excluded_posts_returned_but_not_counted(app, server):
    for n in range(100):
        server.add(tags=["lichen"], text="yes" if n >= 90 else "no")
    open_feed(app, tags("lichen"), "p => p.content === 'yes'")
    r = load(app)
    assert len(r["ids"]) == 100 and r["status"] == "more" and len(server.requests) == 3


def test_pauses_after_five_rounds(app, server):
    for _ in range(400):
        server.add()
    open_feed(app, tags("lichen"), "() => false")
    first = load(app)
    assert first["status"] == "paused" and len(server.requests) == 5
    second = load(app)
    assert first["ids"] + second["ids"] == [p["id"] for p in server.posts]


def test_network_error_then_retry_continues(app, server):
    for _ in range(90):
        server.add()
    open_feed(app, tags("lichen"))
    first = load(app)
    server.fail = {"max_id": "abort"}
    broken = load(app)
    assert (broken["status"], broken["kind"], broken["ids"]) == ("error", "network", [])
    server.fail = {}
    second = load(app, "retry")
    rest, _ = load_all(app)
    assert first["ids"] + second["ids"] + rest == [p["id"] for p in server.posts]


def test_one_failing_source_is_dropped(app, server):
    post = server.add()
    open_feed(app, [account("gone@example.com")] + tags("lichen"))
    r = load(app)
    assert r["ids"] == [post["id"]] and r["failed"] == [["@gone@example.com", "notfound"]]


def test_failed_tag_group_is_named_in_full(app, server):
    server.add(tags=[], acct="ana@example.com")
    server.fail = {"/timelines/": 500}
    open_feed(app, tags("a", "b") + [account("ana@example.com")])
    assert load(app)["failed"] == [["#a, #b", "http"]]


def test_error_when_every_source_fails(app, server):
    server.fail = {"/timelines/": 422}
    open_feed(app, tags("lichen"))
    r = load(app)
    assert (r["status"], r["kind"]) == ("error", "login")


@pytest.mark.parametrize("how,kind", [
    (401, "login"), (403, "login"), (422, "login"), (429, "limit"), (404, "notfound"), (500, "http"),
    ("html", "network"), ("abort", "network"),
])
def test_error_kinds(app, server, how, kind):
    server.fail = {"/timelines/": how}
    got = app.evaluate("""s => api(s, 'timelines/tag/x').then(() => 'ok',
        e => [e instanceof ApiError, e.kind, e.resetAt && e.resetAt.toISOString()])""", MASTODON)
    assert got == [True, kind, "2030-01-01T12:00:00.000Z" if how == 429 else None]


def test_ids_that_are_not_numbers(app, server):
    """Some Mastodon-compatible servers, such as Pleroma, use ids like BDU9rv5PHWE3fEKuY4."""
    for n in range(50):
        server.add(tags=["lichen"] if n % 2 else [], acct="ana@example.com" if n % 2 else "bo@example.com")
    for post in server.posts:
        post["id"] = "BDU" + post["id"]
    open_feed(app, tags("lichen") + [account("bo@example.com")])
    assert load_all(app) == ([p["id"] for p in server.posts], "end")


def combined(value):
    return {"type": "all", "value": value}


def test_hashtags_together(app, server):
    for names in (["a"], ["b"], ["a", "b"], ["a", "b", "c"]):
        server.add(tags=names)
    open_feed(app, [combined("#a #b")])
    assert load_all(app)[0] == [p["id"] for p in server.posts[2:]]
    assert "/tag/a?all[]=b&" in server.requests[0]


def test_more_hashtags_than_the_server_accepts(app, server):
    server.add(tags=list("abcdef"))
    match = server.add(tags=list("abcdefg"))
    open_feed(app, [combined("#a #b #c #d #e #f #g")])
    assert load_all(app)[0] == [match["id"]]


def test_account_with_hashtags(app, server):
    server.add(tags=["moss"], acct="bo@x.example")
    server.add(tags=["fern"], acct="ana@x.example")
    one = server.add(tags=["moss"], acct="ana@x.example")
    both = server.add(tags=["moss", "macro"], acct="ana@x.example")
    open_feed(app, [combined("#moss @ana@x.example")])
    assert load_all(app)[0] == [one["id"], both["id"]]
    assert "tagged=moss&" in server.requests[-1]
    open_feed(app, [combined("@ana@x.example #moss #macro")])
    assert load_all(app)[0] == [both["id"]]


def test_combined_next_to_separate_sources(app, server):
    server.add(tags=["moss"], acct="ana@x.example")
    server.add(tags=["fern"], acct="ana@x.example")
    server.add(tags=["lichen"])
    server.add(tags=["moss"])
    server.add(tags=["moss", "lichen"], acct="ana@x.example")
    open_feed(app, [combined("@ana@x.example #moss")] + tags("lichen"))
    assert load_all(app)[0] == [server.posts[i]["id"] for i in (0, 2, 4)]
