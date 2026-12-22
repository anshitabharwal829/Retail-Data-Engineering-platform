from commands.rewrite_review_texts import OLD_TEXT, measure, plan
from commands.simulator.shop import OPENERS, TITLES, shout


def row(id: int, rating: int, body: str, title: str | None) -> dict:
    return {"id": id, "rating": rating, "body": body, "title": title}


def test_copies_follow_a_same_rating_source_and_other_texts_are_new():
    five, one = OLD_TEXT[5][0], OLD_TEXT[1][0]
    rows = [
        row(1, 4, "A hand-written seed review.", "Seed title"),
        *[row(10 + i, 5, five, "Loved it") for i in range(20)],
        *[row(40 + i, 1, one, None) for i in range(10)],
        row(60, 1, five, "Loved it"),          # another rating's text and title: a copy
        row(61, 5, shout(five), "Loved it"),   # the sloppy "!!" copy
    ]
    new, stats = plan(rows)
    assert 1 not in new and stats["skipped_not_simulated"] == [1]
    assert {60, 61} <= set(stats["sources"])
    for copy, source in stats["sources"].items():
        body, title = new[source]
        assert new[copy] == ((shout(body) if copy in stats["shouted"] else body), title)
    for r in rows[1:]:
        body, title = new[r["id"]]
        assert title is None or title in TITLES[r["rating"]]
        assert any(body.startswith(o.rstrip(".!")) for o in OPENERS[r["rating"]])
    after = [{**r, "body": new[r["id"]][0]} if r["id"] in new else r for r in rows]
    assert measure(after, set(stats["sources"]))["chance_repeats"] < 5
