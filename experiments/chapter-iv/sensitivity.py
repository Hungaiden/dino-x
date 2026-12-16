import sys

sys.path.extend([".", ".venv/Lib/site-packages"])
import concurrent.futures
import csv
import hashlib
import json
import logging
import math
from collections import defaultdict
from pathlib import Path

import dotenv
import psycopg

from app.ai.matching.scorer import (
    compute_category_score,
    compute_image_score,
    compute_location_score,
    compute_multi_image_algorithms,
    compute_signal_combinations,
    compute_time_score,
    resolve_canonical_group,
)
from app.infrastructure.storage.s3 import S3Storage, extract_storage_ref

m = json.load(open("../experiments/chapter-iv/manifest.json"))
c = psycopg.connect(
    dotenv.dotenv_values(".env")["DATABASE_URL"].replace("postgresql+psycopg:", "postgresql:"),
    connect_timeout=8,
)
c.read_only = True


def query(sql):
    return c.execute(sql, (m["shared_candidate_post_ids"],)).fetchall()


logging.disable(logging.CRITICAL)
root = Path("../experiments/chapter-iv")
imgs = query(
    "select id::text,post_id::text,original_url from post_images where post_id=any(%s::uuid[])"
)
st = S3Storage()
cache = Path(".cache/v2sha.json")
old = (
    {(i, p): h for i, p, h in json.loads(cache.read_text())}
    if cache.exists() and "--refresh" not in sys.argv
    else {}
)


def digest(row):
    i, p, u = row
    if old.get((i, p)):
        return i, p, old[i, p]
    priv, k = extract_storage_ref(u)
    try:
        b = st.client.get_object(Bucket=st._resolve_bucket(private=priv), Key=k)["Body"].read()
        return i, p, hashlib.sha256(b).hexdigest() if b else None
    except Exception as e:
        print("storage", type(e).__name__, getattr(e, "response", {}).get("Error", {}).get("Code"))
        return i, p, None


with concurrent.futures.ThreadPoolExecutor(8) as pool:
    D = list(pool.map(digest, imgs))
cache.parent.mkdir(exist_ok=True)
cache.write_text(json.dumps(D))


H = defaultdict(set)
for _i, p, h in D:
    if h:
        H[p].add(h)
A, B = [set(m[k]["candidate_post_ids"]) for k in ("validation", "test")]
V, T = [
    [(x["lost_post_id"], x["found_post_id"]) for x in m[k]["pairs"]] for k in ("validation", "test")
]
cross = set.union(*(H[p] for p in A)) & set.union(*(H[p] for p in B))
missing = {p for i, p, h in D if not h}
X = {p for p in A | B if H[p] & cross}
bad = X | missing
print("cross", len(cross), "missing", len(missing))
for s, L in [(A, V), (B, T)]:
    print(
        "imgs",
        sum(p in s for i, p, h in D),
        "crossPosts",
        len(X & s),
        "missing",
        len(missing & s),
        "pairs",
        [
            (i + 1, bool(H[a] & H[b]), bool(X & {a, b}), bool(missing & {a, b}))
            for i, (a, b) in enumerate(L)
            if H[a] & H[b] or bad & {a, b}
        ],
    )
    for a, b in L:
        if H[a] & H[b] or bad & {a, b}:
            bad.update([a, b])
    print("keep", len(s - bad), sum(p in s - bad for i, p, h in D), sum(a not in bad for a, b in L))

P = {
    p: (t, cat, title, loc, dt)
    for p, t, cat, title, loc, dt in query(
        "select id::text,post_type::text,category_id,title,location_name,event_time from posts where id=any(%s::uuid[])"
    )
}
objects = defaultdict(list)
for p, i, label, v in query(
    "select o.post_id::text,o.id::text,o.label,e.image_embedding::text from detected_objects o join object_embeddings e on e.object_id=o.id where e.image_embedding is not null and o.post_id=any(%s::uuid[]) order by o.id"
):
    objects[p].append((i, label, json.loads(v)))
c.close()
print("vectors", sum(map(len, objects.values())), len(objects), set(r[0] for r in P.values()))
assert set(objects) == set(P) == A | B


def score(a, b):
    entries = [
        dict(
            row_id=i,
            col_id=j,
            similarity=compute_image_score(vec_a=v, vec_b=w),
            lost_label=lost_label,
            r=r,
        )
        for i, lost_label, v in objects[a]
        for j, r, w in objects[b]
    ]
    agg = compute_multi_image_algorithms(
        entries,
        vecs_a=[x[2] for x in objects[a]],
        vecs_b=[x[2] for x in objects[b]],
        algorithm="greedy_bipartite",
    )
    top = agg["best_entry"]
    lost_label, r = top["lost_label"], top["r"]
    _, ca, ta, la, da = P[a]
    _, cb, tb, lb, db = P[b]
    img = agg["algo_scores"]["greedy_bipartite"]
    full = compute_signal_combinations(
        image_score=img,
        category_score=compute_category_score(ca, cb, lost_label, r, lost_title=ta, found_title=tb),
        location_score=compute_location_score(la, lb),
        time_score=compute_time_score(da, db),
        canonical_lost_group=resolve_canonical_group(lost_label, ta),
        canonical_found_group=resolve_canonical_group(r, tb),
    )["full_model"]
    return img, full


S = {
    (a, b): score(a, b)
    for a in sorted(B)
    if P[a][0] == "lost"
    for b in sorted(B)
    if P[b][0] == "found"
}
drop = {p for a, b in T if H[a] & H[b] for p in (a, b)}
assert not (X | missing) & {p for pair in T for p in pair}
rows = []
detail = []
for name, pool, skip in [
    ("Original", B, set()),
    ("Control", B, drop),
    ("A", B - drop, drop),
    ("B", B - drop - X, drop),
    ("Strict", B - drop - X - missing, drop),
]:
    for idx, mode in enumerate(["CLIP", "Full"]):
        ranks = []
        gaps = []
        for n, (a, b) in enumerate(T, 1):
            if a in skip:
                continue
            for q, d in [(a, b), (b, a)]:
                scores = {
                    p: S[(q, p) if q == a else (p, q)][idx] for p in pool if P[p][0] != P[q][0]
                }
                rank = (
                    sorted(scores, key=lambda p: (-scores[p], p)).index(d) + 1
                    if scores[d] > 0
                    else math.inf
                )
                gap = scores[d] - max(v for p, v in scores.items() if p != d)
                ranks.append(rank)
                gaps.append(gap)
                detail.append([name, mode, n, P[q][0], rank, gap])
        N = len(ranks)
        row = [
            name,
            len(pool),
            mode,
            N,
            sum(r == 1 for r in ranks),
            sum(r <= 3 for r in ranks),
            round(sum(1 / r for r in ranks) / N, 4),
            round(sum(1 / math.log2(1 + r) for r in ranks if r <= 5) / N, 4),
            round(sum(gaps) / N, 4),
        ]
        print(row)
        rows.append(row)
for f, header, data in [
    ("sensitivity", "subset posts mode queries hit1_count hit3_count MRR NDCG5 gap", rows),
    ("ranks", "subset mode pair query rank gap", detail),
]:
    with (root / (f + ".csv")).open("w", newline="") as out:
        w = csv.writer(out)
        w.writerow(header.split())
        w.writerows(data)
