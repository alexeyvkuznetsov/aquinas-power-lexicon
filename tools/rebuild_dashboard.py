"""Recreate and check the data block in html/aquinas_power.html (Python 3.12).

Run from a trusted checkout. Reuses functions from the analysis notebook,
without running installation, plotting, or table-writing cells.
"""
import argparse
import ast
import csv
import hashlib
import json
import os
from pathlib import Path
import urllib.request

import igraph as ig
import leidenalg
import networkx as nx
import numpy as np
import pandas as pd
from gensim.models import KeyedVectors
from gensim.models.fasttext import load_facebook_model
from scipy.spatial.distance import cdist

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "html/aquinas_power.html"
BIN = "opera-maiora-lemmas_skip_100.bin"
SEED, N_LEIDEN_RUNS, LOCAL_FIRST, LOCAL_SECOND = 42, 50, 6, 4
MODEL_SHA = "4f973ddb57a9a382b13345c72269c628f10bae1b4b279f26dca9168697b44f5c"


def rows(name):
    with (ROOT / (name + ".csv")).open(encoding="utf-8-sig", newline="") as src:
        return list(csv.reader(src))[1:]


def tab(name):
    return rows("tables/" + name)


TARGET_TERMS = T = [r[0] for r in tab("check_target_communities")]


def import_analysis():
    names = set("""load_lila_model freq network_lemmas similarity_matrix build_network
        build_knn_network number_communities leiden co_membership partition_medoid
        analyse_network local_network_6_4""".split())
    nb = ROOT / "notebooks/01_main_analysis.ipynb"
    for cell in json.loads(nb.read_text(encoding="utf-8"))["cells"]:
        if cell["cell_type"] != "code":
            continue
        tree = ast.parse("".join(cell["source"]))
        for f in tree.body:
            if isinstance(f, ast.FunctionDef) and f.name in names:
                exec(compile(ast.Module(body=[f], type_ignores=[]), str(nb), "exec"), globals())
                names.remove(f.name)
    if names:
        raise ValueError(f"Missing definitions: {names}")


def positions(graph, base):
    """Fixed target anchors. Auxiliary nodes move under spring and collision forces."""
    anchors = dict(dominium=(215,188), potestas=(460,153), praelatio=(343,256),
                   iurisdictio=(598,104), auctoritas=(826,127), imperium=(116,400),
                   principatus=(438,388), regimen=(600,347), gubernatio=(838,326),
                   regnum=(728,487), dominatio=(508,483))
    centres = np.array([[0, 0], [165, 146], [475, 142], [819, 112], [147, 403],
                        [476, 423], [849, 321], [743, 490]])
    words = list(graph)
    c = np.array([base[w] for w in words])
    center = centres[c]
    p = center + np.random.default_rng(SEED).normal(0, 47, center.shape)
    idx = [words.index(w) for w in T]
    fixed = np.array([anchors[t] for t in T])
    p[idx] = fixed
    a = nx.to_numpy_array(graph)
    radius = np.array([13 if w in T else 7 for w in words])
    labels = fixed + [0, 25]
    side = np.array([[len(t)*5.35+9, 12] for t in T])
    sep = radius[None, :] + radius[:, None] + 14
    for it in range(430):
        dist = cdist(p, p)
        np.fill_diagonal(dist, 1e4)
        delta = p[:, None, :] - p[None, :, :]
        f = 2650/dist**3.09 + np.maximum(sep-dist, 0)*.83/dist - a**2.5*.007
        force = (delta*f[:, :, None]).sum(1) + (center-p)*[.057, .093]
        if it > 125:
            d = p[:, None, :] - labels[None, :, :]
            pen = side[None, :, :] + radius[:, None, None] - np.abs(d)
            sel = np.eye(2)[np.argmin(pen, axis=2)]
            force += (np.sign(d)*sel*np.maximum(pen.min(axis=2), 0)[:, :, None]*.9).sum(1)
        p += force * np.minimum(1, 10/np.maximum(np.linalg.norm(force, axis=1), .01))[:, None] * min(1., (430-it)/45)
        p = np.clip(p, [24, 21], [976, 539])
        p[idx] = fixed
    return dict(zip(words, p.round(2).tolist()))


def local(w):
    g = local_network_6_4(w)
    # Reserve rectangular space for each label, including the roots.
    words = list(g)
    levels = nx.get_node_attributes(g, "level")
    a = nx.to_numpy_array(g)
    p = np.array(list(nx.spring_layout(g, seed=SEED, iterations=250).values()))
    p = (p-p.min(0))/np.ptp(p, axis=0)*[820, 465]+[90, 47]
    size = np.array([[15 + len(t)*[6.1, 5.2, 4.65][levels[t]], [30, 25, 22][levels[t]]] for t in words])
    half = size[:, None, :]+size[None, :, :]
    for i in range(400):
        diff = p[:, None, :]-p[None, :, :]
        dist = cdist(p, p)
        np.fill_diagonal(dist, 1e6)
        f = (diff*(2500/dist**3 - a*.011)[:, :, None]).sum(1)
        pen = half-np.abs(diff)
        sep = np.eye(2)[pen.argmin(2)]*np.sign(diff)*pen.min(2).clip(min=0)[:, :, None]
        p += (f*max(0, 1-i/300) + sep.sum(1)*.52).clip(-7, 7)
        p = np.clip(p, size+[4, 6], [996, 554]-size)
    return dict(pos=dict(zip(words, p.round(2).tolist())), levels=levels, edges=edges(g))


def edges(g):
    return [[x, y, round(z, 8)] for x, y, z in g.edges.data("weight")]


def build():
    ranks = {w: wv.most_similar(w, topn=50) for w in T}
    for t, i, w, val, count in tab("top15_neighbors"):
        found, value = ranks[t][int(i)-1]
        assert found == w and abs(float(val)-value) < 1e-6 and int(count) == freq(w)
    near = {w: [[v, round(s, 7), freq(v)] for v, s in ns] for w, ns in ranks.items()}
    checks = {r[0]: list(map(int, r[1:])) for r in tab("check_target_pairs")}
    for pair, a, b, c in tab("robustness_pairs"):
        assert checks[pair][0] == int(b)
        checks[pair].extend([int(a), int(c)])
    pairs = []
    for pair, s, z, ab, ba, same in tab("pairwise_similarity"):
        x, y = pair.split(" – ")
        assert abs(float(s)-wv.similarity(x, y)) < .000501
        assert wv.most_similar(x, topn=int(ab))[-1][0] == y
        assert wv.most_similar(y, topn=int(ba))[-1][0] == x
        pairs.append([x, y, float(s), float(z), int(ab), int(ba), checks[pair]])
    base = {w: int(c) for c, _, _, words in tab("communities_medoid") for w in words.split(", ")}
    variants = []
    for j, (n, threshold, count) in enumerate([(15, .59, 724), (15, 0, 677), (15, .59, 513),
                                               (10, .60, 404), (20, .58, 1210)]):
        words = [w for w in network_lemmas(n) if j != 2 or freq(w) >= 10]
        s = similarity_matrix(words)
        g = build_network(words, s, threshold) if j != 1 else build_knn_network(words, s, 8)
        if j == 1:
            for x, y, value, mutual in tab("check_knn_edges"):
                assert abs(g[x][y]["weight"] - float(value)) < 1e-7
                g[x][y]["weight"] = float(value)
        a = analyse_network(g)
        assert count == len(g.edges)
        for x, y, *_, values in pairs:
            assert a["together"].at[x, y] == values[j], (j, x, y)
        if j == 0:
            assert a["membership"] == base
            scan = []
            for t, e, _, components, share in tab("threshold_scan"):
                h = build_network(words, s, float(t))
                assert h.size() == int(e) and nx.number_connected_components(h) == int(components)
                scan.append([float(t), int(e), int(components), float(share)])
            links = edges(build_network(words, s, .30))
            for t, e, *_ in scan:
                assert sum(v >= t for x, y, v in links) == e
        variants.append(dict(n=n, t=threshold, c=a["membership"], q=round(a["Q"], 4),
                             edges=edges(g) if j else [], seed=a["medoid_seed"]))
        if j == 4:
            # One map for all networks: place extra words with their strongest main neighbour.
            full = {w: base.get(w) or base[max(base, key=lambda x: s[i, words.index(x)])]
                    for i, w in enumerate(words)}
            pos = positions(g, full)
    locals_ = {w: local(w) for w in T}
    for w, _, _, v, e in tab("local_networks"):
        assert [len(locals_[w][k]) for k in ("pos", "edges")] == [int(v), int(e)]
    vocabulary = set(pos).union(*(l["pos"] for l in locals_.values()))
    contexts = rows("contexts/contexts")
    assert len(contexts) == 54 and len(pairs) == 55
    return dict(T=T, near=near, freq={w: freq(w) for w in sorted(vocabulary)}, pairs=pairs,
                variants=variants, pos=pos, local=locals_, edges=links, scan=scan, contexts=contexts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=str(ROOT / "models" / BIN))
    parser.add_argument("--output", type=Path, default=ROOT / "html/aquinas_power_rebuilt.html")
    args = parser.parse_args()
    import_analysis()
    wv, _ = load_lila_model(dict(file=args.model, sha256=MODEL_SHA,
        url="https://embeddings.lila-erc.eu/samples/download/OperaMaiora/" + BIN))
    payload = json.dumps(build(), ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    html = APP.read_text(encoding="utf-8")
    head, tail = html.split("const D=", 1)
    tail = tail.split(";\n// End data", 1)[1]
    args.output.write_text(head+"const D="+payload+";\n// End data"+tail, encoding="utf-8")
    print(f"Verified five networks, 275 pair counts, 11 local graphs and 54 passages. Saved {args.output}")
