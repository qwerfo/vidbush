"""Print the test files of one shard: python scripts/test_shard.py <shard> <shards>.

Files are dealt largest first to the shard with the least so far, so every file is in exactly one shard and
the shards take about as long as each other. Size stands in for time, except for the files in SLOW."""
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1] / "tests"
SLOW: dict[str, int] = {}  # file name -> weight in bytes, for files whose time is far from their size


def shards(n: int) -> list[list[str]]:
    out: list[tuple[int, list[str]]] = [(0, []) for _ in range(n)]
    files = sorted(TESTS.glob("test_*.py"), key=lambda p: (-SLOW.get(p.name, p.stat().st_size), p.name))
    for p in files:
        i = min(range(n), key=lambda k: out[k][0])
        out[i] = (out[i][0] + SLOW.get(p.name, p.stat().st_size), out[i][1] + [f"tests/{p.name}"])
    return [names for _, names in out]


if __name__ == "__main__":
    print(" ".join(shards(int(sys.argv[2]))[int(sys.argv[1])]))
