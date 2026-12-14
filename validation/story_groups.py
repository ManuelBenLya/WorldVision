"""How well headline vectors group map stories about the same event (ADR-0012).

The pipeline's own code does the work (``enrichment.story_groups``): Titan Text
Embeddings v2 for the vectors, ``assign_groups`` for the groups. Pairs of headlines are
labelled blind (without their similarity) as the same event, related (the same story
from another angle: another city's vigil, a reaction, another day of a visit) or
different.

    python -m validation.story_groups export --name 1212 \\
        --start "2026-12-12 00:00" --end "2026-12-14 00:00"         # Athena, AWS_PROFILE
    python -m validation.story_groups embed --name 1212             # Bedrock, ~$0.002
    python -m validation.story_groups pairs --name 1212             # writes pairs to label
    python -m validation.story_groups groups --name 1214            # writes pairs to label
    python -m validation.story_groups report

- ``export``: the window's 2,000 most important titled stories and 2,000 drawn at random.
- ``pairs`` (the ``tune`` set): each story's nearest neighbour, 27 pairs drawn from each
  0.05 band of similarity from 0.40. A band's share of the real pairs (``band_pairs``)
  weighs it in the report, so the bands, sampled alike, count as often as they occur.
- ``groups`` (the ``check`` set, on another day): ``assign_groups`` over the sample, then
  up to 3 members of each group, each against the group's first story.
- ``report``: for each threshold, the share of the pairs it joins that are the same
  event, related or different, and the share of same-event pairs it joins; then the
  check set.

Gold labels: ``validation/story_pairs_gold.csv``. The thresholds in
``enrichment/story_groups.py`` were chosen on the tune set (2026-12-12/13) and checked
on 2026-12-14.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter, defaultdict

import numpy as np

from enrichment.story_groups import Embedder, Grouped, assign_groups, parse_time
from validation.classifier.common import REPO, work_file

GOLD = REPO / "validation" / "story_pairs_gold.csv"
TOP, RANDOM = 2000, 2000
BANDS = (0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80)
PER_BAND, PER_GROUP, CHECK_PAIRS = 27, 3, 90


def stories_file(name: str):
    return work_file(f"groups-{name}.json")


def vectors_file(name: str):
    return work_file(f"groups-{name}.npy")


def export(name: str, start: str, end: str) -> None:
    import boto3

    from serving.athena import Athena

    athena = Athena("worldvision", boto3.client("athena", region_name="eu-west-1"))
    where = f"""from marts.mart_map_stories
        where has_title and news_type <> 'no_headline'
          and first_seen >= timestamp '{start} UTC' and first_seen < timestamp '{end} UTC'"""
    columns = "story_id, title, cast(first_seen as varchar)"
    top = athena.rows(f"select {columns} {where} order by importance desc, story_id limit {TOP}")
    drawn = athena.rows(
        f"select {columns} {where} order by xxhash64(to_utf8(story_id)) limit {TOP + RANDOM}"
    )
    stories: dict[str, list] = {}
    for row in top + drawn:
        if len(stories) < TOP + RANDOM:
            stories.setdefault(row[0], list(row))
    stories_file(name).write_text(json.dumps(list(stories.values())))
    print(f"{len(stories)} stories -> {stories_file(name)}")


def embed(name: str, cap: float) -> None:
    stories = json.loads(stories_file(name).read_text())
    embedder = Embedder(max_usd=cap)
    vectors = embedder.embed([title for _, title, _ in stories])
    if any(vector is None for vector in vectors):
        raise SystemExit(f"{sum(v is None for v in vectors)} headlines without a vector")
    np.save(vectors_file(name), np.stack(vectors))
    print(f"{len(vectors)} vectors, ${embedder.usd:.4f} -> {vectors_file(name)}")


def load(name: str) -> tuple[list, np.ndarray]:
    return json.loads(stories_file(name).read_text()), np.load(vectors_file(name))


def write_blind(name: str, kind: str, pairs: list, stories: list) -> None:
    """The pairs to label, shuffled, without their similarity; and the key to them."""
    random.Random(7).shuffle(pairs)
    blind = work_file(f"groups-{name}-{kind}-blind.txt")
    with blind.open("w") as f:
        for n, (a, b, *_) in enumerate(pairs):
            f.write(f"{n}\t{stories[a][1]}\n\t{stories[b][1]}\n")
    work_file(f"groups-{name}-{kind}-key.json").write_text(json.dumps(pairs))
    print(f"{len(pairs)} pairs to label -> {blind}")


def pairs(name: str) -> None:
    stories, vectors = load(name)
    similar = vectors @ vectors.T
    np.fill_diagonal(similar, -1)
    nearest = {}
    for a, b in enumerate(similar.argmax(1)):
        pair = tuple(sorted((a, int(b))))
        nearest[pair] = float(similar[pair])
    rng, chosen = random.Random(7), []
    for low, high in zip(BANDS, (*BANDS[1:], 1.01), strict=True):
        band = [
            (a, b, s, low)
            for (a, b), s in nearest.items()
            if low <= s < high and stories[a][1].lower() != stories[b][1].lower()
        ]
        picked = rng.sample(band, min(PER_BAND, len(band)))
        chosen += [(a, b, s, low, len(band)) for a, b, s, low in picked]
        print(f"band {low:.2f}: {len(band)} nearest-neighbour pairs, {len(picked)} drawn")
    write_blind(name, "tune", chosen, stories)


def groups(name: str) -> None:
    stories, vectors = load(name)
    new = [(story[0], parse_time(story[2]), vectors[i]) for i, story in enumerate(stories)]
    row = {story[0]: i for i, story in enumerate(stories)}
    members = defaultdict(list)
    for key, group, _ in assign_groups(new, Grouped.empty()):
        members[group].append(key)
    print(f"{len(stories)} stories -> {len(members)} points")
    rng, chosen = random.Random(11), []
    for group, keys in members.items():
        others = [key for key in keys if key != group]
        for key in rng.sample(others, min(PER_GROUP, len(others))):
            a, b = row[group], row[key]
            chosen.append((a, b, float(vectors[a] @ vectors[b])))
    rng.shuffle(chosen)
    write_blind(name, "check", chosen[:CHECK_PAIRS], stories)


def report() -> None:
    with GOLD.open(newline="") as f:
        gold = list(csv.DictReader(f))
    tune = [row for row in gold if row["set"] == "tune"]
    by_band = defaultdict(Counter)
    band_pairs = {}
    for row in tune:
        by_band[float(row["band"])][row["label"]] += 1
        band_pairs[float(row["band"])] = int(row["band_pairs"])
    print("band   drawn  same  related  different")
    for band in sorted(by_band):
        c = by_band[band]
        counts = f"{c['same']:4d}  {c['related']:7d}  {c['different']:9d}"
        print(f"{band:.2f}  {sum(c.values()):5d}  {counts}")

    def expected(band: float, label: str) -> float:
        """The band's real pairs with that label, from the share among those drawn."""
        counts = by_band[band]
        return band_pairs[band] * counts[label] / sum(counts.values())

    print("\nthreshold  same  related  different  same-event pairs joined")
    for threshold in BANDS[2:7]:
        joined = [band for band in by_band if band >= threshold]
        totals = {
            label: sum(expected(b, label) for b in joined)
            for label in ("same", "related", "different")
        }
        n = sum(totals.values())
        missed = sum(expected(b, "same") for b in by_band if b < threshold)
        print(
            f"{threshold:.2f}       {totals['same'] / n:4.0%}  {totals['related'] / n:7.0%}"
            f"  {totals['different'] / n:9.1%}  {totals['same'] / (totals['same'] + missed):.0%}"
        )
    check = Counter(row["label"] for row in gold if row["set"] == "check")
    n = sum(check.values())
    print(
        f"\ncheck set (members against their group's first story, another day): {n} pairs, "
        + ", ".join(
            f"{label} {check[label]} ({check[label] / n:.0%})"
            for label in ("same", "related", "different")
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("export")
    p.add_argument("--name", required=True)
    p.add_argument("--start", required=True, help="UTC, e.g. 2026-12-12 00:00")
    p.add_argument("--end", required=True)
    p = sub.add_parser("embed")
    p.add_argument("--name", required=True)
    p.add_argument("--cap", type=float, default=0.02, help="Bedrock spend cap, USD")
    for command in ("pairs", "groups"):
        sub.add_parser(command).add_argument("--name", required=True)
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "export":
        export(args.name, args.start, args.end)
    elif args.command == "embed":
        embed(args.name, args.cap)
    elif args.command in ("pairs", "groups"):
        {"pairs": pairs, "groups": groups}[args.command](args.name)
    else:
        report()


if __name__ == "__main__":
    main()
