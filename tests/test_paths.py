"""Exercise the standalone terrain tool with an invented graph, no game assets."""

import heapq
import math
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

CPP = Path(__file__).resolve().parents[1] / "tools" / "grid_paths.cpp"
CXX = shutil.which("c++")
INT = struct.Struct("<i")
CELL = struct.Struct("<fffBBBBi")
ARC = struct.Struct("<iBH")
# Negative ID for the region and arbitrary export labels for two adjacent pins.
PINS = [(-1, 1, 8, 8, 0), (101, 1, 8, 8, 0), (77, 1, 16, 8, 0)]


def lattice(side=32):
    """Eight neighbors give interior anchors enough incident edges in both directions."""
    cells, edges = [], []
    for y in range(side):
        for x in range(side):
            cells.append([8 * x, 8 * y, 0, 1, 0, 0, 0])
            edges.append([
                (v * side + u, 0, 0)
                for v in range(max(y - 1, 0), min(y + 2, side))
                for u in range(max(x - 1, 0), min(x + 2, side))
                if (u, v) != (x, y)
            ])
    return cells, edges


def terrain(cells, edges):
    data = bytearray(INT.pack(len(cells)))
    for cell, outgoing in zip(cells, edges, strict=True):
        data.extend(CELL.pack(*cell, len(outgoing)))
        for arc in outgoing:
            data.extend(ARC.pack(*arc))
    return data


def requests(pins=PINS, queries="1 2"):
    rows = [" ".join(map(str, row)) for row in pins]
    return "\n".join([str(len(rows)), *rows, queries, ""])


def dijkstra(cells, edges, start, goal):
    """Independent weighted-distance reference. No Euclidean heuristic or pruning."""
    best = {start: 0.0}
    heap = [(0.0, start)]
    while heap:
        cost, u = heapq.heappop(heap)
        if u == goal:
            return cost
        if cost > best[u]:
            continue
        for v, _, packed in edges[u]:
            a, b = cells[u], cells[v]
            length = max(math.dist(a[:3], b[:3]), packed % 2048)
            wet = 2 in (a[3], b[3])
            risk = b[5] / 12
            if b[5] <= 12:
                risk *= 1 - b[4] / 100
            candidate = cost + length * (1 + 0.48 * wet + 0.12 * risk)
            if candidate < best.get(v, math.inf):
                best[v] = candidate
                heapq.heappush(heap, (candidate, v))
    raise AssertionError("Reference fixture unexpectedly disconnected")


@unittest.skipUnless(CXX, "Optional path helper needs a C++17 compiler named c++")
class GridPathsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.exe = Path(folder.name) / "grid_paths"
        subprocess.run([CXX, "-std=c++17", str(CPP), "-o", str(cls.exe)], check=True, timeout=90)
        cls.raw = terrain(*lattice())

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = self.root / "terrain.bin"
        self.coverage = self.root / "coverage.bin"
        self.coords = self.root / "coverage.bin.coords"
        self.risk = self.root / "density.txt"
        self.data.write_bytes(self.raw)

    def solve(self, stdin=None, *args, code=0):
        result = subprocess.run(
            [str(self.exe), str(self.data), *map(str, args)],
            input=requests() if stdin is None else stdin,
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return [line.split() for line in result.stdout.splitlines()]

    def test_indices_labels_and_unreachable_pins(self):
        extra = [(901, 1, -50, 0, 0)]
        rows = self.solve(requests(PINS + extra, "1 2\n1 1\n2 1\n0 1\n1 3"))
        self.assertEqual(rows[0], "p 101 33 0 1 0 0 0 -1".split())
        self.assertEqual(rows[2], "p 901 -1 0 0 0".split())
        self.assertEqual(rows[3], "e 101 77 8 0 0 0 0 0 0 0 33 34".split())
        self.assertEqual(rows[4], "e 101 101 0 0 0 0 0 0 0 0 33".split())
        self.assertEqual(rows[5][-2:], ["34", "33"])
        self.assertEqual(len(rows), 6)

    def test_path_cost_against_dijkstra(self):
        cells, arcs = lattice()
        for i, cell in enumerate(cells):
            cell[2] = i % 5
            cell[3] = 2 if i % 11 == 0 else 1
            cell[4] = (7 * i) % 101
            cell[5] = (13 * i) % 28
        self.data.write_bytes(terrain(cells, arcs))
        ids = [33, 359, 694, 993]
        pins = [PINS[0]] + [(i, 1, *cells[i][:3]) for i in ids]
        queries = "\n".join(f"{i} {j}" for i in range(1, 5) for j in range(1, 5) if i != j)
        rows = self.solve(requests(pins, queries))[len(ids):]
        self.assertEqual(len(rows), 12)
        for row in rows:
            src, dest = map(int, row[1:3])
            yards, wet, hazard = map(float, row[3:6])
            actual = yards + 0.48 * wet + 0.12 * hazard
            reference = dijkstra(cells, arcs, src, dest)
            self.assertAlmostEqual(actual, reference, delta=reference * 1e-5)

    def test_parallel_arcs_preserve_the_selected_cost(self):
        cells, arcs = lattice()
        arcs[33].insert(0, (34, 1, 18))
        self.data.write_bytes(terrain(cells, arcs))
        self.assertEqual(self.solve()[-1], "e 101 77 8 0 0 0 0 0 0 0 33 34".split())

    def test_stacked_surfaces_and_one_way_fringes(self):
        cells, arcs = lattice()
        cells.extend([[8, 8, 12, 1, 0, 0, 3], [8, -8, 0, 1, 0, 0, 0]])
        arcs[33].extend([(1024, 0, 2048 + 15), (1025, 0, 0)])
        arcs.extend([[(33, 0, 17)], []])
        self.data.write_bytes(terrain(cells, arcs))
        pins = [PINS[0], (1, 1, 8, 8, -999), (2, 1, 8, 8, 12), (3, 1, 8, -8, 0)]
        rows = self.solve(requests(pins, "1 2\n2 1\n1 3"), self.coverage)
        self.assertEqual(rows[0], "p 1 33 0 2 0 0 0 -1".split())
        self.assertEqual(rows[1], "p 2 1024 0 2 0 12 3 -1".split())
        self.assertEqual(rows[2][2], "-1")
        self.assertEqual(rows[3], "e 1 2 15 0 0 12 0 0 1 0 33 1024".split())
        self.assertEqual(rows[4], "e 2 1 17 0 0 0 12 0 1 1 1024 33".split())
        self.assertEqual(len(rows), 5)
        self.assertEqual(self.coverage.stat().st_size, 1025 * INT.size)

    def test_disconnected_regions_have_no_crossing(self):
        cells, arcs = lattice()
        other = [[x + 800, *rest] for x, *rest in cells]
        remote = [[(v + 1024, k, c) for v, k, c in outgoing] for outgoing in arcs]
        self.data.write_bytes(terrain(cells + other, arcs + remote))
        pins = PINS + [
            (-2, 1, 808, 8, 0), (4, 1, 808, 8, 0), (5, 1, 816, 8, 0), (-3, 1, 808, 8, 0),
        ]
        rows = self.solve(requests(pins, "1 4\n4 1\n4 5"))
        self.assertEqual(rows[2], "p 4 1057 0 1 0 0 0 -2".split())
        self.assertEqual(rows[4], "e 4 5 8 0 0 0 0 0 0 0 1057 1058".split())
        self.assertEqual(len(rows), 5)

    def test_directional_risk_and_output_layout(self):
        cells, arcs = lattice()
        cells[34][3:6] = [2, 50, 0]
        self.data.write_bytes(terrain(cells, arcs))
        key = (4096 + 2) * 8192 + 4096 + 1
        self.risk.write_text(f"{key} 12\n")
        rows = self.solve(requests(queries="1 2\n2 1"), self.coverage, self.risk)
        self.assertEqual(rows[2][3:9], "8 8 4 0 0 4".split())
        self.assertEqual(rows[3][3:9], "8 8 0 0 0 0".split())
        self.assertEqual(INT.unpack_from(self.coverage.read_bytes(), 34 * INT.size), (key,))
        blob = self.coords.read_bytes()
        self.assertEqual(len(blob), 1024 * CELL.size)
        self.assertEqual(CELL.unpack_from(blob, 34 * CELL.size)[3:6], (2, 50, 12))

    def test_density_mode_bounds_long_detours(self):
        cells, arcs = lattice()
        cells.append([8, 8, 10, 1, 0, 0, 1])
        arcs[33].append((1024, 0, 1800))
        arcs.append([(33, 0, 0)])
        self.data.write_bytes(terrain(cells, arcs))
        stdin = requests(PINS[:2] + [(2, 1, 8, 8, 10)])
        self.assertEqual(self.solve(stdin)[-1][3], "1800")
        self.risk.write_text("")
        rows = self.solve(stdin, self.coverage, self.risk)
        self.assertEqual([row[0] for row in rows], ["p", "p"])

    def test_anchor_and_component_requirements(self):
        self.solve(requests(PINS[1:], ""), code=4)
        self.solve(requests([(-1, 1, -500, -500, 0)], ""), code=4)
        self.data.write_bytes(terrain(*lattice(31)))
        self.solve(code=5)

    def test_invalid_files_and_requests(self):
        for bad in (b"", INT.pack(20_000_000), self.raw[:-1], self.raw + b"trailing"):
            self.data.write_bytes(bad)
            self.solve(code=3)
        for offset, value in (
            (4, struct.pack("<f", math.nan)),
            (4 + 13, bytes([101])),
            (4 + CELL.size, INT.pack(1024)),
        ):
            bad = self.raw.copy()
            bad[offset:offset + len(value)] = value
            self.data.write_bytes(bad)
            self.solve(code=3)
        self.data.write_bytes(self.raw)
        for bad in ("", "0", requests(queries="1"), requests(queries="1 3"),
                    requests(queries="extra"), requests(PINS + PINS[1:])):
            self.solve(bad, code=3)
        self.solve(None, self.coverage, self.risk, code=3)
        self.risk.write_text("10 10\n11")
        self.solve(None, self.coverage, self.risk, code=3)
        self.assertFalse(self.coverage.exists())
        self.assertFalse(self.coords.exists())

    def test_refuses_to_overwrite_sidecars_or_input(self):
        self.solve(None, self.data, code=6)
        self.assertEqual(self.data.read_bytes(), self.raw)
        self.coords.write_bytes(b"preserve")
        self.risk.write_text("")
        self.solve(None, self.coverage, self.risk, code=6)
        self.assertEqual(self.coords.read_bytes(), b"preserve")
        self.assertFalse(self.coverage.exists())


if __name__ == "__main__":
    unittest.main()
