"""Reproducible, offline retrieval benchmark. Run with PYTHONPATH=. from this checkout."""

import argparse
import hashlib
import json
import math
import os
import platform
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from rag import library
from rag.document_loader import Passage
from rag.embeddings import Index as Legacy
from rag.library_index import Index
from rag.library_store import GUIDES, session

CASES = Path(__file__).with_name("bench_library_cases.json")


def key(citation):
    return citation["id"] + "/" + citation["section"]


def evaluate(cases, search):
    rows = []
    for question, expected in cases:
        found = search(question)
        rank = found.index(expected) + 1 if expected in found else None
        rows.append(
            {
                "question": question,
                "expected": expected,
                "returned": found,
                "rank": rank,
                "pass": rank == 1 if expected else not found,
            }
        )
    positives = [x for x in rows if x["expected"]]
    negatives = [x for x in rows if not x["expected"]]
    return {
        "cases": len(cases),
        "correct": sum(x["pass"] for x in rows),
        "answerable": len(positives),
        "correct_top1": sum(x["rank"] == 1 for x in positives),
        "found_top3": sum(bool(x["rank"]) for x in positives),
        "mrr_at_3": round(sum(1 / x["rank"] for x in positives if x["rank"]) / len(positives), 4),
        "unanswerable": len(negatives),
        "correct_rejections": sum(not x["returned"] for x in negatives),
        "errors": [x for x in rows if not x["pass"]],
    }


def elapsed_ms(start):
    return (perf_counter_ns() - start) / 1e6


def timing(cases, repeats):
    times = []
    reindex = []
    for _ in range(repeats):
        start = perf_counter_ns()
        library.reindex()
        reindex.append(elapsed_ms(start))
        for question, _ in cases:
            start = perf_counter_ns()
            library.search(question)
            times.append(elapsed_ms(start))

    def summary(data):
        return {
            "n": len(data),
            "p50_ms": round(median(data), 4),
            "p95_ms": round(sorted(data)[math.ceil(len(data) * 0.95) - 1], 4),
        }

    # Synthetic thread contention only. This is not a web or database benchmark.
    observed = {q: library.search(q) for q, _ in cases}

    def threaded(question):
        start = perf_counter_ns()
        found = library.search(question)
        duration = elapsed_ms(start)
        assert found == observed[question]
        return duration

    with ThreadPoolExecutor(max_workers=8) as pool:
        stress = list(pool.map(threaded, [q for q, _ in cases] * repeats))
    return {"service": summary(times), "reindex": summary(reindex), "eight_workers": summary(stress)}


def run(split, repeats):
    os.environ.pop("ERP_KB_DIR", None)  # Deliberately exclude all additions.
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    sets = cases if split == "all" else {split: cases[split]}
    combined = [case for subset in sets.values() for case in subset]
    assert len({q for q, _ in combined}) == len(combined)
    with session(refresh=True) as (_, guides, _):
        current = Index(guides)
        passages = [Passage(g.id + "/" + s.id, s.title, s.text) for g in guides for s in g.sections]
        previous = Legacy(passages)
        available = {p.title for p in passages}
    assert all(not ref or ref in available for _, ref in combined)

    def legacy(question):
        passage = previous.best(question)
        return [passage.title] if passage else []

    # Validate that *every returned* public citation opens the current section,
    # including non-leading and not-gold passages.
    opened = 0

    def deployed(question):
        nonlocal opened
        hits = library.search(question)
        assert len(hits) <= 3
        for item in hits:
            doc = library.document(item["id"])
            part = next(p for p in doc["sections"] if p["id"] == item["section"])
            assert doc["title"] == item["title"] and doc["version"] == item["version"]
            assert part["title"] == item["heading"] and part["text"] == item["quote"]
            opened += 1
        return [key(c) for c in hits]

    def channel(method):
        return lambda q: [key(c) for c in current.retrieve(q, method=method)]

    strategies = {
        "lexical": channel("lexical"),
        "v2_same_sections": legacy,
        "concept": channel("concept"),
        "hybrid": deployed,
    }
    quality = {
        name: {method: evaluate(group, search) for method, search in strategies.items()}
        for name, group in sets.items()
    }
    return {
        "runtime": {
            "os": platform.system(),
            "cpu_arch": platform.machine(),
            "python": platform.python_version(),
        },
        "sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (GUIDES, CASES, Path(__file__).resolve().parents[1] / "rag" / "library_index.py")
        },
        "documents": len(guides),
        "sections": len(passages),
        "quality": quality,
        "verified_citations": opened,
        "timing": timing(combined, repeats),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--split", choices=("all", "dev", "evaluation"), default="all")
    cli.add_argument("--repeat", type=int, default=20)
    options = cli.parse_args()
    if not 1 <= options.repeat <= 100:
        cli.error("--repeat must be in [1,100]")
    print(json.dumps(run(options.split, options.repeat), ensure_ascii=False, indent=2))
