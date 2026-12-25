# Offline terrain paths

[`grid_paths.cpp`](../tools/grid_paths.cpp) finds directed walking paths through a supplied 3D graph. It attaches locations to walkable surfaces, runs A* and reports the vertices and distance components for each path. The public demo and addon run without it. The repository includes a synthetic graph generator for testing. Bring your own authorized terrain data for other applications.

## Try it

From the repository root, run `python3 -m unittest -v tests.test_paths`. The [tests](../tests/test_paths.py) compile the helper in a temporary directory if `c++` is on PATH. They compare twelve paths with a separate Dijkstra implementation and check stacked surfaces, parallel arcs, one-way edges, disconnected regions and invalid input.

To see one path between adjacent points on the 32 × 32 test lattice, use a new directory under `build`.

```sh
mkdir -p build
mkdir build/path-example
c++ -std=c++17 -O2 tools/grid_paths.cpp -o build/path-example/grid_paths
python3 - <<'PY'
from pathlib import Path
from tests.test_paths import lattice, terrain, requests
folder = Path('build/path-example')
(folder / 'terrain.bin').write_bytes(terrain(*lattice()))
(folder / 'requests.txt').write_text(requests())
PY
build/path-example/grid_paths build/path-example/terrain.bin < build/path-example/requests.txt
```

The program reports `region -1 nodes 1024` on stderr. On stdout the last row connects pin 101 to pin 77 over eight yards, via graph vertices 33 and 34.

```text
p 101 33 0 1 0 0 0 -1
p 77 34 0 1 0 0 0 -1
e 101 77 8 0 0 0 0 0 0 0 33 34
```

## Input contract

```text
grid_paths TERRAIN [COVERAGE [DENSITY]] < requests.txt
```

Use one shared world coordinate frame in yards. All x, y and z values must be finite and within ±32,000. The map field is metadata. It does **not** separate regions or transform coordinates. Never overlay unrelated maps in the same frame. The solver trusts the supplied arcs, including any bridges, passages or jumps. Review geometry and check walkability before using results in a route.

**TERRAIN** is a little-endian binary file. The host must also be little-endian. The formats below use Python `struct` notation without padding. After the header, write each cell immediately followed by all its outgoing arcs. Vertex IDs are zero-based cell indices in file order.

| Record | Layout | Fields |
| --- | --- | --- |
| Header | `<i` | Number of cells, 1 through 20,000,000 |
| Cell | `<fffBBBBi` | x, y, z (float32), kind (1 ground, 2 water), road percent (0–100), density, layer, outgoing count (0 through cell count) |
| Arc | `<iBH` | Destination vertex, flag byte, unsigned 16-bit encoded cost |

**Standard input** is whitespace-separated text. Supply a pin count (1 through 1,000,000), that many `label map x y z` rows, then any number of `from_index to_index` pairs. Labels must be unique integers. Query indices are **zero-based positions in the full pin list**, including anchors.

* At least one negative label anchors a region. The solver picks the nearest ground vertex with at least five incoming and five outgoing arcs, within 40 yards by horizontal distance plus absolute elevation difference. Its strongly connected component must contain at least 1,000 vertices. The first anchor in a component supplies its region label.
* Ordinary pins use nonnegative labels. Only vertices in anchored components in the same grid cell qualify. Minimize horizontal distance plus 0.75 times absolute elevation difference. For unknown height, set z to `-999` to use 0.0001 times vertex height as the adjustment instead.

## Output and scoring

```text
p label vertex horizontal_offset choices outside [z layer region]
e from_label to_label yards wet hazard up down road narrow drops vertex0 vertex1 ...
```

Each ordinary pin gets a `p` row. Vertex −1 means no attachment and the optional fields are absent. The reserved outside field is always zero. An `e` row includes both endpoints. A query involving an anchor, unattached pin or two different regions produces no `e` row.

A* minimizes `yards + 0.48 × wet + 0.12 × hazard` using straight-line 3D distance as its heuristic. This score excludes pin offsets and has no time conversion. Each arc contributes the greater of its 3D length and `encoded_cost % 2048` in yards. Wet counts that length if either endpoint is water. Hazard adds length times destination density divided by 12. At density ≤12, multiply that contribution by `1 − road_percent / 100`. Road sums length times the destination road fraction. Up and down sum ascent and descent separately. Narrow counts arcs with nonzero flag or cost. Drops counts costs from 1 through 2047.

## Optional files and limits

* **COVERAGE** writes a headerless series of `<i` keys, one per anchored vertex in index order, including repeats. Set `s = 1600 / 201`. The key is `(4096 + floor(x/s)) * 8192 + 4096 + floor(y/s)`.
* **DENSITY** supplies whitespace-separated integer key and density pairs. Values clamp to 0–255, the last value wins, and unspecified cells retain their density. Supplying this file, even empty, also suppresses paths scoring above `1600 + 4 × straight_line_distance` and writes `COVERAGE.coords`. This file contains every updated cell record in vertex order without header or arcs.

Use trusted local files. The graph and its reverse need memory proportional to the vertex and arc counts. Sidecar outputs require unused filenames. Discard any partial results on failure. Exit codes are 0 for success, 2 for usage or host mismatch, 3 for invalid input, 4 for missing or unusable anchor, 5 for undersized component and 6 for stream or output failure. The [Python route layer](../optimizer/navigation.py) has its own graph format. Converting the report into routing inputs requires a separate adapter.
