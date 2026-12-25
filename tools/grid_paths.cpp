// Optional offline terrain helper. See docs/paths.md. Directed, multi-surface A*.
// Vertex ids are local to one bake, never player input.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <limits>
#include <queue>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>
using namespace std;
struct Edge {
    int v;
    float dx, wet, hazard;
    bool narrow;
    unsigned short cost;
};
struct Cell {
    float x, y, z;
    unsigned char kind, road, density, layer;
    int count;
};
static_assert(sizeof(Cell) == 20 && sizeof(int) == 4 && sizeof(unsigned short) == 2);
static_assert(sizeof(float) == 4 && numeric_limits<float>::is_iec559);
struct Pin {
    int id, map;
    double x, y, z;
    int at = -1;
};
int main(int argc, char **argv) {
    if (argc < 2 || argc > 4) {
        cerr << "Usage: grid_paths TERRAIN [COVERAGE [DENSITY]] < requests.txt\n";
        return 2;
    }
    const unsigned short one = 1;
    if (*reinterpret_cast<const unsigned char *>(&one) != 1) {
        cerr << "Expected a little-endian host.\n";
        return 2;
    }
    bool extended = argc > 2;
    const double CS = 1600. / 201;
    auto packed = [&](double x, double y) {
        return (int(floor(x / CS)) + 4096) * 8192 + int(floor(y / CS)) + 4096;
    };
    unordered_map<int, int> risks;
    if (argc == 4) {
        ifstream density(argv[3]);
        int key, risk;
        if (!density)
            return 3;
        while (density >> ws && !density.eof()) {
            if (!(density >> key >> risk))
                return 3;
            risks[key] = clamp(risk, 0, 255);
        }
        if (density.bad())
            return 3;
    }
    ifstream f(argv[1], ios::binary);
    int n;
    if (!f.read((char *)&n, 4) || n <= 0 || n > 20000000)
        return 3;
    // Reject a corrupt count in a short file before allocating the graph.
    f.seekg(0, ios::end);
    if (f.tellg() < 4 + streamoff(n) * 20)
        return 3;
    f.seekg(4, ios::beg);
    vector<Cell> c(n);
    vector<vector<Edge>> g(n);
    vector<vector<int>> rev(n);
    for (int u = 0; u < n; u++) {
        auto &cell = c[u];
        if (!f.read((char *)&cell, 20) || cell.count < 0 || cell.count > n ||
            !isfinite(cell.x) || !isfinite(cell.y) || !isfinite(cell.z) ||
            abs(cell.x) > 32000 || abs(cell.y) > 32000 || abs(cell.z) > 32000 || cell.road > 100)
            return 3;
        if (argc == 4) {
            auto found = risks.find(packed(c[u].x, c[u].y));
            if (found != risks.end())
                c[u].density = found->second;
        }
        for (int j = 0; j < c[u].count; j++) {
            int v;
            char k;
            unsigned short cost;
            f.read((char *)&v, 4);
            f.read(&k, 1);
            f.read((char *)&cost, 2);
            if (!f || v >= n || v < 0)
                return 3;
            g[u].push_back({v, 0, 0, 0, k != 0 || cost != 0, cost});
            rev[v].push_back(u);
        }
    }
    if (f.peek() != char_traits<char>::eof() || f.bad())
        return 3;
    auto length = [&](int u, int v) {
        float x = c[v].x - c[u].x, y = c[v].y - c[u].y, z = c[v].z - c[u].z;
        return sqrt(x * x + y * y + z * z);
    };
    for (int u = 0; u < n; u++)
        for (auto &e : g[u]) {
            Cell &a = c[e.v];
            e.dx = max(length(u, e.v), float(e.cost % 2048));
            if (a.kind == 2 || c[u].kind == 2)
                e.wet = 1;
            e.hazard = e.dx * a.density / 12.f * (a.density > 12 ? 1 : 1 - a.road / 100.f);
        }
    int m;
    if (!(cin >> m) || m <= 0 || m > 1000000)
        return 3;
    vector<Pin> p(m);
    unordered_set<int> ids;
    bool seeded = false;
    // Require round-trip reachability from each region's main walking surface.
    vector<int> group(n);
    for (auto &a : p) {
        if (!(cin >> a.id >> a.map >> a.x >> a.y >> a.z) ||
            !isfinite(a.x) || !isfinite(a.y) || !isfinite(a.z) ||
            abs(a.x) > 32000 || abs(a.y) > 32000 || abs(a.z) > 32000)
            return 3;
        if (!ids.insert(a.id).second)
            return 3;
        if (a.id >= 0)
            continue;
        seeded = true;
        int src = -1;
        double best = 1e9;
        for (int i = 0; i < n; i++)
            if (c[i].kind == 1 && g[i].size() >= 5 && rev[i].size() >= 5) {
                double d = hypot(a.x - c[i].x, a.y - c[i].y) + abs(a.z - c[i].z);
                if (d < best) {
                    src = i;
                    best = d;
                }
            }
        if (src < 0 || best > 40)
            return 4;
        if (group[src])
            continue;
        vector<bool> forward(n), backward(n);
        vector<int> todo{src};
        forward[src] = true;
        for (size_t i = 0; i < todo.size(); i++)
            for (auto e : g[todo[i]])
                if (!forward[e.v]) {
                    forward[e.v] = true;
                    todo.push_back(e.v);
                }
        todo = {src};
        backward[src] = true;
        for (size_t i = 0; i < todo.size(); i++)
            for (int v : rev[todo[i]])
                if (!backward[v]) {
                    backward[v] = true;
                    todo.push_back(v);
                }
        int size = 0;
        for (int v : todo)
            if (forward[v]) {
                group[v] = a.id;
                size++;
            }
        cerr << "region " << a.id << " nodes " << size << "\n";
        if (size < 1000)
            return 5;
    }
    if (!seeded)
        return 4;
    // Retain the directionally connected cells for the extended atlas. A
    // million-node sweep for every catalog pin is otherwise quadratic.
    unordered_map<int, vector<int>> choicesAt;
    for (auto &a : p)
        if (a.id >= 0)
            choicesAt[packed(a.x, a.y)];
    for (int i = 0; i < n; ++i) {
        if (!group[i])
            continue;
        int k = packed(c[i].x, c[i].y);
        auto entry = choicesAt.find(k);
        if (entry != choicesAt.end())
            entry->second.push_back(i);
    }
    for (auto &a : p)
        if (a.id >= 0) {
            int choices = 0;
            double best = 1e9, d = 0;
            bool outside = false;
            for (int i : choicesAt[packed(a.x, a.y)]) {
                if (!group[i] || abs(a.x - c[i].x) > 17 || abs(a.y - c[i].y) > 17)
                    continue;
                double r = hypot(a.x - c[i].x, a.y - c[i].y);
                if (r > 16)
                    continue;
                bool away =
                    floor(a.x / CS) != floor(c[i].x / CS) || floor(a.y / CS) != floor(c[i].y / CS);
                if (away)
                    continue;
                choices++;
                // Prefer a known interior elevation. Otherwise resolve stacked
                // walkable surfaces toward the lowest connected layer.
                double dz = a.z == -999 ? c[i].z * 0.0001 : abs(a.z - c[i].z) * 0.75;
                double score = r + dz;
                if (score < best) {
                    best = score;
                    a.at = i;
                    d = r;
                    outside = away;
                }
            }
            cout << "p " << a.id << " " << a.at << " " << d << " " << choices << " " << outside;
            if (a.at >= 0)
                cout << " " << c[a.at].z << " " << int(c[a.at].layer) << " " << group[a.at];
            cout << "\n";
        }
    vector<float> dist(n, numeric_limits<float>::infinity());
    // Parallel edges may have different lengths, flags or traversal costs.
    // Retain the selected adjacency index, not just the predecessor vertex.
    vector<pair<int, int>> via(n);
    vector<int> touched;
    int i, j;
    while (cin >> ws && !cin.eof()) {
        if (!(cin >> i >> j))
            return 3;
        if (i < 0 || j < 0 || i >= m || j >= m)
            return 3;
        int s = p[i].at, t = p[j].at;
        if (s < 0 || t < 0 || group[s] != group[t])
            continue;
        priority_queue<pair<float, int>> q;
        q.emplace(-length(s, t), s);
        dist[s] = 0;
        touched.push_back(s);
        while (!q.empty()) {
            auto [neg, u] = q.top();
            q.pop();
            // Ignore unproductive local bearings that would go around a
            // mountain range. The graph builder supplies independent bridges.
            if (argc == 4 && -neg > 1600 + 4 * length(s, t))
                break;
            if (u == t)
                break;
            if (-neg > dist[u] + length(u, t))
                continue;
            for (int k = 0; k < c[u].count; ++k) {
                const Edge &e = g[u][k];
                float alt = dist[u] + e.dx * (1 + 0.48f * e.wet) + 0.12f * e.hazard;
                if (alt < dist[e.v]) {
                    dist[e.v] = alt;
                    via[e.v] = {u, k};
                    touched.push_back(e.v);
                    q.emplace(-alt - length(e.v, t), e.v);
                }
            }
        }
        if (isfinite(dist[t]) && (argc != 4 || dist[t] <= 1600 + 4 * length(s, t))) {
            vector<int> path;
            float yards = 0, wet = 0, risk = 0, up = 0, down = 0, road = 0;
            int narrow = 0, drops = 0;
            for (int u = t; u != s; u = via[u].first) {
                auto [v, k] = via[u];
                const Edge &e = g[v][k];
                path.push_back(u);
                yards += e.dx;
                wet += e.dx * e.wet;
                risk += e.hazard;
                up += max(0.f, c[u].z - c[v].z);
                down += max(0.f, c[v].z - c[u].z);
                narrow += e.narrow;
                drops += (e.cost && e.cost < 2048);
                road += e.dx * c[u].road / 100.f;
            }
            path.push_back(s);
            cout << "e " << p[i].id << " " << p[j].id << " " << yards << " " << wet << " " << risk
                 << " " << up << " " << down << " " << road << " " << narrow << " " << drops;
            for (auto it = path.rbegin(); it != path.rend(); ++it)
                cout << " " << *it;
            cout << "\n";
        }
        for (int u : touched)
            dist[u] = numeric_limits<float>::infinity();
        touched.clear();
    }
    cout.flush();
    if (cin.bad() || !cout)
        return 6;
    if (!extended)
        return 0;

    // Make both sidecars only after valid requests. Never truncate input,
    // an earlier export, or a file reached through a symlink.
    FILE *coverage = fopen(argv[2], "wbx");
    if (!coverage)
        return 6;
    FILE *coords = nullptr;
    if (argc == 4) {
        string name = string(argv[2]) + ".coords";
        coords = fopen(name.c_str(), "wbx");
        if (!coords) {
            fclose(coverage);
            remove(argv[2]);
            return 6;
        }
    }
    bool ok = !coords || fwrite(c.data(), sizeof(Cell), c.size(), coords) == c.size();
    for (int u = 0; ok && u < n; ++u) {
        if (group[u]) {
            int k = packed(c[u].x, c[u].y);
            ok = fwrite(&k, sizeof(k), 1, coverage) == 1;
        }
    }
    if (coords && fclose(coords) != 0)
        ok = false;
    if (fclose(coverage) != 0)
        ok = false;
    return ok ? 0 : 6;
}
