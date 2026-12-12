"""Train a small headline classifier on a teacher's labels, and predict with it.

Variants, all on BAAI/bge-small-en-v1.5 (33M parameters, ~130 MB; CPU is enough):

- ``lr``: the frozen sentence embedding + logistic regression (round 1's student).
- ``lr-features``: the same, plus the story's other signals: the colours its headline
  words vouch for (the rule's lexicon), the colours with an event between political
  actors, and the CAMEO root codes and quad classes of its events.
- ``finetune``: the whole encoder fine-tuned with a classification head.

Training stories are the teacher's parsed answers on ``train.parquet``. Predictions for
``labelled`` (dev/test) and ``pool-<day>`` go to the work folder as
``student-<teacher>-<variant>.<part>.parquet``.

    python -m validation.classifier.student --teacher nova-pro --variant lr-features \\
        --predict labelled pool-2026-12-10
"""

from __future__ import annotations

import argparse
import os
import time

import duckdb
import numpy as np

from validation.classifier.common import (
    CLASSES,
    prediction_file,
    save_predictions,
    work_file,
)

ENCODER = "BAAI/bge-small-en-v1.5"
ROOT_CODES = [f"{n:02d}" for n in range(1, 21)]
FEATURES = """words_conflict, words_protest, words_cooperation,
    actors_conflict, actors_protest, actors_cooperation, root_codes, quad_classes"""


def per_1000(seconds: float, rows: list) -> str:
    return f"{1000 * seconds / max(len(rows), 1):.1f} s per 1,000"


def stories(part: str) -> list[tuple]:
    return duckdb.sql(
        f"select story_id, title, {FEATURES} from '{work_file(part + '.parquet')}' "
        "order by story_id"
    ).fetchall()


def embed(part: str, rows: list[tuple]) -> np.ndarray:
    """Sentence embeddings, cached per part (same order as `rows`)."""
    cache = work_file(f"emb-{part}.npz")
    ids = np.array([r[0] for r in rows])
    if cache.exists():
        saved = np.load(cache)
        if np.array_equal(saved["ids"], ids):
            return saved["vectors"]
    from sentence_transformers import SentenceTransformer

    start = time.perf_counter()
    encoder = SentenceTransformer(ENCODER, device="cpu")
    vectors = encoder.encode([r[1] for r in rows], batch_size=128, normalize_embeddings=True)
    elapsed = time.perf_counter() - start
    print(f"embedded {part}: {len(rows)} in {elapsed:.0f} s ({per_1000(elapsed, rows)})")
    np.savez(cache, ids=ids, vectors=vectors)
    return vectors


def side_features(rows: list[tuple]) -> np.ndarray:
    """Lexicon colours, actor colours, root codes and quad classes as 0/1 columns."""
    out = np.zeros((len(rows), 6 + len(ROOT_CODES) + 4), dtype=np.float32)
    for i, (_, _, *flags, roots, quads) in enumerate(rows):
        out[i, :6] = [bool(f) for f in flags]  # NULL for a labelled story not in the warehouse
        for code in roots or []:
            if code in ROOT_CODES:
                out[i, 6 + ROOT_CODES.index(code)] = 1
        for quad in quads or []:
            if quad in (1, 2, 3, 4):
                out[i, 6 + len(ROOT_CODES) + quad - 1] = 1
    return out


def teacher_labels(teacher: str) -> dict[str, str]:
    path = prediction_file(f"teacher-{teacher}", "train")
    return dict(duckdb.sql(f"select story_id, cls from '{path}' where score > 0").fetchall())


class LinearStudent:
    def __init__(self, with_features: bool) -> None:
        self.with_features = with_features

    def inputs(self, part: str, rows: list[tuple]) -> np.ndarray:
        x = embed(part, rows)
        return np.hstack([x, side_features(rows)]) if self.with_features else x

    def fit(self, rows: list[tuple], labels: list[str]) -> None:
        from sklearn.linear_model import LogisticRegression

        index = {r[0]: i for i, r in enumerate(stories("train"))}
        x = self.inputs("train", stories("train"))[[index[r[0]] for r in rows]]
        self.model = LogisticRegression(max_iter=3000, C=4.0).fit(x, labels)

    def predict(self, part: str, rows: list[tuple]) -> np.ndarray:
        probs = self.model.predict_proba(self.inputs(part, rows))
        order = [list(self.model.classes_).index(c) for c in CLASSES]
        return probs[:, order]


class FineTunedStudent:
    def __init__(self, teacher: str) -> None:
        self.path = work_file(f"models/student-{teacher}-finetune")

    def fit(self, rows: list[tuple], labels: list[str], epochs: int = 2) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        torch.manual_seed(20261212)
        torch.set_num_threads(os.cpu_count() or 4)
        tokenizer = AutoTokenizer.from_pretrained(ENCODER)
        model = AutoModelForSequenceClassification.from_pretrained(ENCODER, num_labels=len(CLASSES))
        y = torch.tensor([CLASSES.index(label) for label in labels])
        titles = [r[1] for r in rows]
        optimiser = torch.optim.AdamW(model.parameters(), lr=3e-5, weight_decay=0.01)
        steps = epochs * ((len(titles) + 31) // 32)
        schedule = torch.optim.lr_scheduler.OneCycleLR(
            optimiser, 3e-5, total_steps=steps, pct_start=0.06
        )
        model.train()
        start, step = time.perf_counter(), 0
        for epoch in range(epochs):
            order = torch.randperm(len(titles))
            for i in range(0, len(titles), 32):
                batch = order[i : i + 32]
                enc = tokenizer(
                    [titles[j] for j in batch],
                    padding=True,
                    truncation=True,
                    max_length=64,
                    return_tensors="pt",
                )
                loss = model(**enc, labels=y[batch]).loss
                loss.backward()
                optimiser.step()
                schedule.step()
                optimiser.zero_grad()
                step += 1
                if step % 200 == 0:
                    print(
                        f"  epoch {epoch + 1} step {step}/{steps} loss {loss.item():.3f} "
                        f"({time.perf_counter() - start:.0f} s)"
                    )
        model.save_pretrained(self.path)
        tokenizer.save_pretrained(self.path)

    def predict(self, part: str, rows: list[tuple]) -> np.ndarray:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(self.path)
        model = AutoModelForSequenceClassification.from_pretrained(self.path).eval()
        out = []
        start = time.perf_counter()
        with torch.no_grad():
            for i in range(0, len(rows), 256):
                enc = tokenizer(
                    [r[1] for r in rows[i : i + 256]],
                    padding=True,
                    truncation=True,
                    max_length=64,
                    return_tensors="pt",
                )
                out.append(torch.softmax(model(**enc).logits, dim=-1).numpy())
        elapsed = time.perf_counter() - start
        print(f"classified {part}: {len(rows)} in {elapsed:.0f} s ({per_1000(elapsed, rows)})")
        return np.vstack(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--teacher", required=True)
    parser.add_argument("--variant", choices=("lr", "lr-features", "finetune"), required=True)
    parser.add_argument("--predict", nargs="+", default=["labelled"])
    args = parser.parse_args()

    labels = teacher_labels(args.teacher)
    train = [r for r in stories("train") if r[0] in labels]
    print(
        f"training on {len(train)} stories labelled by {args.teacher}: "
        + ", ".join(f"{c} {sum(labels[r[0]] == c for r in train)}" for c in CLASSES)
    )
    student = (
        FineTunedStudent(args.teacher)
        if args.variant == "finetune"
        else LinearStudent(with_features=args.variant == "lr-features")
    )
    start = time.perf_counter()
    student.fit(train, [labels[r[0]] for r in train])
    print(f"trained in {time.perf_counter() - start:.0f} s")
    for part in args.predict:
        rows = stories(part)
        probs = student.predict(part, rows)
        best = probs.argmax(axis=1)
        preds = [
            (r[0], CLASSES[b], float(probs[i, b]))
            for i, (r, b) in enumerate(zip(rows, best, strict=True))
        ]
        path = save_predictions(f"student-{args.teacher}-{args.variant}", part, preds)
        print("saved", path.name)


if __name__ == "__main__":
    main()
