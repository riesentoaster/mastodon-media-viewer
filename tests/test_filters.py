import pytest

SERVER = "mastodon.social"


@pytest.mark.parametrize("raw,want", [
    ("#Lichen", {"type": "tag", "value": "lichen"}),
    (" #Zürich ", {"type": "tag", "value": "zürich"}),
    ("@Ana@Pixelfed.social", {"type": "account", "value": "ana@pixelfed.social"}),
    ("@ana", {"type": "account", "value": "ana@mastodon.social"}),
    ("Give  away", {"type": "text", "value": "give away"}),
    ("#Lichen  #macro", {"type": "all", "value": "#lichen #macro"}),
    ("@Ana #moss #macro", {"type": "all", "value": "@ana@mastodon.social #moss #macro"}),
    ("#moss @ana@x.example", {"type": "all", "value": "#moss @ana@x.example"}),
    ("#lichen #LICHEN", {"type": "tag", "value": "lichen"}),
    ("@a @b", None), ("#lichen #", None),
    ("", None), ("#", None), ("#two words", None), ("@", None), ("@a@b@c", None),
])
def test_parse_filter(app, raw, want):
    assert app.evaluate("([r, s]) => parseFilter(r, s)", [raw, SERVER]) == want


@pytest.mark.parametrize("kind,value,label", [
    ("tag", "lichen", "#lichen"),
    ("account", "ana@pixelfed.social", "@ana@pixelfed.social"),
    ("text", "giveaway", '"giveaway"'),
    ("all", "@ana@x.example #moss", "@ana@x.example #moss"),
])
def test_filter_label(app, kind, value, label):
    assert app.evaluate("f => filterLabel(f)", {"type": kind, "value": value}) == label


@pytest.mark.parametrize("a,b,want", [
    (("tag", "zürich"), ("tag", "zurich"), True),
    (("tag", "straße"), ("tag", "strasse"), True),
    (("tag", "cat"), ("text", "cat"), False),
    (("all", "#zürich #night"), ("all", "#night #zurich"), True),
    (("all", "#a #b"), ("all", "#a #c"), False),
    (("text", "über"), ("text", "uber"), False),
])
def test_same_filter(app, a, b, want):
    a, b = ({"type": t, "value": v} for t, v in (a, b))
    assert app.evaluate("([a, b]) => sameFilter(a, b)", [a, b]) is want


@pytest.mark.parametrize("kind,value,post,want", [
    ("tag", "lichen", dict(tags=["Lichen"]), True),
    ("tag", "lichen", dict(tags=["lichens"]), False),
    ("tag", "zürich", dict(tags=["zurich"]), True),
    ("tag", "łódź", dict(tags=["lodz"]), True),
    ("tag", "kızılay", dict(tags=["Kizilay"]), True),
    ("all", "#lichen #macro", dict(tags=["Macro", "fern", "Lichen"]), True),
    ("all", "#lichen #macro", dict(tags=["lichen"]), False),
    ("all", "@ana@x.example #moss", dict(acct="ana@x.example", tags=["moss"]), True),
    ("all", "@ana@x.example #moss", dict(acct="bo@x.example", tags=["moss"]), False),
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
def test_matches_any(app, server, kind, value, post, want):
    excludes = [{"type": "tag", "value": "unrelated"}, {"type": kind, "value": value}]
    assert app.evaluate("([p, e, s]) => matchesAny(p, e, s)", [server.add(**post), excludes, SERVER]) is want


def test_plain_text_keeps_breaks_and_drops_markup(app):
    html = '<p>One<br>two &amp; <a href="x">three</a></p><p>Four</p><script>bad()</script>'
    assert app.evaluate("h => plainText(h)", html) == "One\ntwo & three\n\nFour"


@pytest.mark.parametrize("text,want", [
    ("Nice #moss today\n\n#a #Über_b\n#c", "Nice #moss today"),
    ("#only #tags", ""),
    ("No tags", "No tags"),
])
def test_strip_trailing_tags(app, text, want):
    assert app.evaluate("t => stripTrailingTags(t)", text) == want


def test_plain_text_separates_list_items(app):
    html = "<p>Pets:</p><ul><li>cats</li><li>dogs</li></ul><blockquote>quote</blockquote>after"
    assert app.evaluate("h => plainText(h)", html).split() == ["Pets:", "cats", "dogs", "quote", "after"]
