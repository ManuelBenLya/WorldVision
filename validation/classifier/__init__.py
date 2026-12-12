"""Compare headline classifiers for the map's story colours with the rule (ADR-0009).

The rule of ADR-0008 colours a story when its headline names a topic and one of its events
is between political actors. Each candidate here replaces the headline half: a classifier
reads the headline and says conflict, protest, cooperation, talk or other, and the story
keeps that colour only if it has an event of that colour between political actors (the
same actor test). Run from the repo root, in a venv with the ``nlp`` extra:

    python -m validation.classifier.export --eval-day 2026-12-10   # stories from the warehouse
    python -m validation.classifier.teacher --model nova-pro --part labelled
    python -m validation.classifier.teacher --model nova-pro --part train
    python -m validation.classifier.student --teacher nova-pro --variant lr
    python -m validation.classifier.evaluate prescreen
    python -m validation.classifier.evaluate sample --day 2026-12-10 --candidates ...
    python -m validation.classifier.evaluate report --day 2026-12-10 --candidates ...

Outputs (stories, teacher labels, predictions, models, the Bedrock spend ledger) go to
``$WORLDVISION_CLASSIFIER_WORK`` (default ``~/.cache/worldvision-bakeoff/work``), not to the
repo. Labels that measure live in the repo: ``validation/story_labels.csv`` (Claude's
labels of 12-02 and 12-03, the dev and test days) and ``validation/story_labels_gold.csv``
(fresh days, labelled blind after every candidate had made its predictions). Those label
definitions are in ``validation/classifier/RUBRIC_COLOURS.md``.

Round 3 (ADR-0011) asks for a news type and a place instead, with the production prompt
``enrichment/RUBRIC.md``; its gold labels are ``validation/story_types_gold.csv``:

    N="python -m validation.classifier.news_types"; C="v4=r3v4-gpt-oss-120b-flex"
    $N export --day 2026-12-08
    $N label --day 2026-12-08 --model gpt-oss-120b-flex --tag r3v4
    $N sample --day 2026-12-08 --candidates $C
    $N report --day 2026-12-08 --candidates $C
"""
