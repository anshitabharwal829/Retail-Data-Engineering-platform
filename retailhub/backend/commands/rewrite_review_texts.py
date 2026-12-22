"""One-off: rewrite simulated review texts with the current generator, without a new simulator run.

    python -m commands.rewrite_review_texts            # dry run: plan and report only
    python -m commands.rewrite_review_texts --apply    # write it, in one transaction

Only body and title change. Ids, ratings, users, products, order items, flags, helpful counts and
both timestamps stay as they are (updated_at is pinned, so its ON UPDATE does not fire).

The old generator drew bodies from a short fixed list per rating, and 7% of reviews copied an
earlier one: 60% word for word, 40% with the last full stop swapped for "!!". It copied from any
rating, so some copies carry another rating's text. A copy is provable when it ends in "!!", or its
text or title came from another rating's list. An exact copy within the same rating looks like
every other repeat of that short list, so those are lost; they are replaced by randomly chosen
same-rating exact repeats, enough to bring copies back to about 7%.

Every copy is then given a source: an earlier, non-copied review with the same stars (the review it
was copied from when that one qualifies), so its text fits its rating. Copies take the source's new
text exactly, or with the "!!" ending if they had it, and the source's title.

Reviews the simulator did not write (the seed's hand-written ones) are left alone.
"""

import argparse
import asyncio
import random
import sys
from collections import Counter
from typing import cast

from sqlalchemy import CursorResult, text

from app.database import SessionLocal, engine
from commands.simulator.shop import TITLES, compose_review, shout

SEED = 20261222
TARGET_COPY_RATE = 0.07

# The old generator's texts, needed to tell which rating a body was written for.
OLD_TEXT = {
    5: ["Excellent quality, exactly as shown. Delivery was quick too.", "Totally worth the price. Would buy again!",
        "My family loved it. Packaging was neat and secure.", "Best purchase this month, highly recommended.",
        "Superb product, good finish and arrived before the expected date."],
    4: ["Good product for the price. Delivery took a day longer than promised.", "Nice quality, slightly smaller than I expected.",
        "Works well so far. Packaging could be better.", "Value for money. Colour is a bit different from the photo."],
    3: ["Average. Does the job but nothing special.", "Okay for the price. Quality is just fine.",
        "Mixed feelings. Some parts are good, others feel cheap."],
    2: ["Not as described. The material feels cheap.", "Stopped working properly after two weeks."],
    1: ["Very poor quality, waste of money.", "Received a damaged item and the replacement took ages.",
        "Do not buy. Completely different from the pictures."],
}
OLD_SUFFIXES = ["Delivered in Pune.", "Gifted it to my mother.", "Second time buying.", "Bought during the sale.",
                "Customer care was helpful."]
OLD_BODIES = {
    (base + (" " + suffix if suffix else "")): rating
    for rating, bases in OLD_TEXT.items() for base in bases for suffix in ["", *OLD_SUFFIXES]
}
OLD_SHOUTED = {shout(body): body for body in OLD_BODIES}

UNTOUCHED = ("id, user_id, product_id, order_item_id, rating, is_verified_purchase, helpful_count, is_flagged, "
             "is_visible, created_at, updated_at")


def plan(rows: list[dict]) -> tuple[dict[int, tuple[str, str | None]], dict]:
    rng = random.Random(SEED)
    sim = [r for r in rows if r["body"] in OLD_BODIES or r["body"] in OLD_SHOUTED]
    skipped = [r["id"] for r in rows if r not in sim]

    def written_for(row) -> int:
        return OLD_BODIES[OLD_SHOUTED.get(row["body"], row["body"])]

    shouted = {r["id"] for r in sim if r["body"] in OLD_SHOUTED}
    provable = {r["id"] for r in sim if r["id"] in shouted or written_for(r) != r["rating"]
                or (r["title"] is not None and r["title"] not in TITLES[r["rating"]])}
    # Same-rating exact repeats that could have been the lost exact copies.
    seen: set[tuple] = set()
    candidates = []
    for r in sim:
        key = (r["rating"], r["body"], r["title"])
        if r["id"] not in provable and key in seen:
            candidates.append(r["id"])
        seen.add(key)
    topup = max(0, round(TARGET_COPY_RATE * len(sim)) - len(provable))
    chosen = set(rng.sample(candidates, min(topup, len(candidates))))
    copies = provable | chosen

    new: dict[int, tuple[str, str | None]] = {}
    originals: dict[int, list[dict]] = {}  # by rating: earlier non-copies, with their old text
    sources: dict[int, int] = {}
    unsourced = []
    for r in sim:
        rating = r["rating"]
        if r["id"] not in copies:
            title = r["title"] if r["title"] is None or r["title"] in TITLES[rating] else rng.choice(TITLES[rating])
            new[r["id"]] = (compose_review(rng, rating), title)
            originals.setdefault(rating, []).append(r)
            continue
        pool = originals.get(rating, [])
        if not pool:  # nothing earlier with these stars to copy: write it fresh instead
            unsourced.append(r["id"])
            new[r["id"]] = (compose_review(rng, rating), r["title"] if r["title"] in TITLES[rating] else None)
            originals.setdefault(rating, []).append(r)
            continue
        copied = OLD_SHOUTED.get(r["body"], r["body"])
        same = [o for o in pool if o["body"] == copied and o["title"] == r["title"]]
        source = same[0] if same else rng.choice(pool)
        body, title = new[source["id"]]
        new[r["id"]] = (shout(body) if r["id"] in shouted else body, title)
        sources[r["id"]] = source["id"]

    by_id = {r["id"]: r for r in sim}
    stats = {
        "simulated": len(sim), "skipped_not_simulated": skipped, "provable_copies": len(provable),
        "provable_shouted": len(shouted), "provable_cross_rating": len(provable - shouted),
        "topup_candidates": len(candidates), "topup_copies": len(chosen), "unsourced_copies": unsourced,
        "copies": len(sources), "sources": sources, "shouted": shouted,
        "source_kept": sum(1 for cid, sid in sources.items()
                           if by_id[sid]["body"] == OLD_SHOUTED.get(by_id[cid]["body"], by_id[cid]["body"])),
    }
    return new, stats


def measure(rows: list[dict], copies: set[int]) -> dict:
    """Copy rate, and how many non-copies repeat an earlier body by chance."""
    seen: set[str] = set()
    chance = 0
    for r in rows:
        if r["id"] not in copies and r["body"] in seen:
            chance += 1
        seen.add(r["body"])
    counts = Counter(r["body"] for r in rows)
    return {
        "rows": len(rows), "copy_rate": len(copies) / len(rows), "chance_repeats": chance,
        "chance_repeat_rate": chance / len(rows),
        "rows_sharing_a_body": sum(n for n in counts.values() if n > 1) / len(rows),
        "distinct_bodies": len(counts),
    }


async def load(session) -> list[dict]:
    result = await session.execute(text(f"SELECT {UNTOUCHED}, title, body FROM reviews ORDER BY created_at, id"))
    return [dict(r._mapping) for r in result]


async def fingerprint(session) -> tuple:
    row = (await session.execute(text(
        f"SELECT COUNT(*), SUM(CRC32(CONCAT_WS('|', {UNTOUCHED}))), MAX(updated_at) FROM reviews"))).one()
    return tuple(row)


async def main(apply: bool) -> None:
    async with SessionLocal() as session:  # one transaction: committed only at the very end, if every check passes
        rows = await load(session)
        before = await fingerprint(session)
        new, stats = plan(rows)
        copies = set(stats["sources"])
        print(f"rows before: {len(rows)}; simulated {stats['simulated']}; left alone {stats['skipped_not_simulated']}")
        print(f"provable copies {stats['provable_copies']} (\"!!\" {stats['provable_shouted']}, "
              f"other rating's text/title {stats['provable_cross_rating']}); "
              f"top-up {stats['topup_copies']} of {stats['topup_candidates']} same-rating exact repeats; "
              f"unsourced {stats['unsourced_copies']}")
        print(f"copies whose source is the review they were copied from: {stats['source_kept']} of {stats['copies']}")
        old_measure = measure(rows, copies)
        after_rows = [{**r, "body": new[r["id"]][0], "title": new[r["id"]][1]} if r["id"] in new else r for r in rows]
        new_measure = measure(after_rows, copies)
        print("old texts:", {k: round(v, 4) if isinstance(v, float) else v for k, v in old_measure.items()})
        print("new texts:", {k: round(v, 4) if isinstance(v, float) else v for k, v in new_measure.items()})
        if not apply:
            print("dry run: nothing written")
            for r in after_rows[:6] + [r for r in after_rows if r["id"] in copies][:4]:
                print(f"  #{r['id']} {r['rating']}★ {r['title']!r}: {r['body']}")
            await session.rollback()
            return

        await session.execute(text("CREATE TEMPORARY TABLE review_rewrite (id BIGINT PRIMARY KEY, title VARCHAR(120) NULL, body TEXT)"))
        await session.execute(text("INSERT INTO review_rewrite (id, title, body) VALUES (:id, :title, :body)"),
                              [{"id": i, "title": t, "body": b} for i, (b, t) in new.items()])
        changed = cast(CursorResult, await session.execute(text(
            "UPDATE reviews r JOIN review_rewrite w ON w.id = r.id "
            "SET r.body = w.body, r.title = w.title, r.updated_at = r.updated_at"))).rowcount
        after = await fingerprint(session)
        stored = {r["id"]: r for r in await load(session)}
        problems = []
        if after != before:
            problems.append(f"untouched columns changed: {before} -> {after}")
        for cid, sid in stats["sources"].items():
            want = shout(stored[sid]["body"]) if cid in stats["shouted"] else stored[sid]["body"]
            if stored[cid]["body"] != want or stored[cid]["title"] != stored[sid]["title"] \
                    or stored[cid]["rating"] != stored[sid]["rating"]:
                problems.append(f"copy {cid} does not match source {sid}")
        for r in stored.values():
            if r["id"] in new and r["title"] is not None and r["title"] not in TITLES[r["rating"]]:
                problems.append(f"title of {r['id']} does not fit {r['rating']} stars")
        await session.execute(text("DROP TEMPORARY TABLE review_rewrite"))
        if problems:
            print("rolled back:", *problems[:10], sep="\n  ")
            await session.rollback()
            sys.exit(1)
        print(f"updated {changed} rows; rows after: {len(stored)}; untouched columns identical; "
              f"all {len(copies)} copies match their source")
        await session.commit()


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--apply", action="store_true", help="write the new texts (default: dry run)")
    apply = args.parse_args().apply

    async def run() -> None:
        try:
            await main(apply)
        finally:
            await engine.dispose()

    asyncio.run(run())
