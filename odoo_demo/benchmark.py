"""Short local measurement. No output of ERP rows or authentication material."""

import json
import math
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

from database.odoo_reader import read_snapshot


def measure():
    t0 = perf_counter()
    expected = read_snapshot()
    first_ms = round((perf_counter() - t0) * 1000, 2)

    def sample(_):
        start = perf_counter()
        data = read_snapshot()
        elapsed = (perf_counter() - start) * 1000
        if data != expected:
            raise RuntimeError("The projection changed during the benchmark.")
        return elapsed

    results = {"first_ms": first_ms}
    for workers in (1, 4):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            values = sorted(pool.map(sample, range(32)))
        results[f"n32_workers{workers}"] = {
            f"p{q}_ms": round(values[math.ceil(q * len(values) / 100) - 1], 2) for q in (50, 95, 100)
        }
    return results


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
