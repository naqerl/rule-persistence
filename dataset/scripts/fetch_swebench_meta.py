#!/usr/bin/env python3
"""Fetch SWE-rebench metadata rows for selected instance_ids via HTTP-range
projection over the public nebius/SWE-rebench parquet files (no full download).

Writes dataset/metadata/swebench_meta.json keyed by instance_id.
"""
import json, sys, time, urllib.request
import duckdb

INSTANCE_IDS = json.load(open(sys.argv[1])) if len(sys.argv) > 1 else [
    "encode__starlette-2711",
    "minio__minio-py-761",
    "sendgrid__sendgrid-python-233",
    "awslabs__aws-embedded-metrics-python-20",
    "bugsnag__bugsnag-python-333",
    "pre-commit__pre-commit-hooks-1039",
    "reata__sqllineage-26",
    "yt-project__unyt-548",
    "adamchainz__apig-wsgi-53",
    "facelessuser__soupsieve-80",
    "pre-commit__pre-commit-933",
    "peterbe__hashin-109",
]
OUT = sys.argv[2] if len(sys.argv) > 2 else "dataset/metadata/swebench_meta.json"
FILES = [
    "https://huggingface.co/datasets/nebius/SWE-rebench/resolve/main/data/filtered-00000-of-00001.parquet",
    "https://huggingface.co/datasets/nebius/SWE-rebench/resolve/main/data/test-00000-of-00002.parquet",
    "https://huggingface.co/datasets/nebius/SWE-rebench/resolve/main/data/test-00001-of-00002.parquet",
]
con = duckdb.connect()
con.execute("INSTALL httpfs; LOAD httpfs;")
ids = ",".join("'" + x.replace("'", "''") + "'" for x in INSTANCE_IDS)
cols = ["instance_id", "repo", "base_commit", "environment_setup_commit",
        "created_at", "license_name", "docker_image", "image_name",
        "problem_statement", "hints_text", "patch", "test_patch",
        "FAIL_TO_PASS", "PASS_TO_PASS"]
out = {}
t0 = time.time()
for url in FILES:
    sql_cols = ", ".join(cols)
    try:
        rows = con.execute(
            f"SELECT {sql_cols} FROM read_parquet('{url}') WHERE instance_id IN ({ids})"
        ).fetchall()
    except Exception as e:
        print("ERR", url.split('/')[-1], repr(e), file=sys.stderr)
        continue
    print(url.split('/')[-1], "matched", len(rows), f"{time.time()-t0:.1f}s", file=sys.stderr)
    for row in rows:
        d = dict(zip(cols, row))
        out[d["instance_id"]] = d
json.dump(out, open(OUT, "w"), indent=1, sort_keys=True)
print("wrote", len(out), "meta rows to", OUT, file=sys.stderr)
missing = sorted(set(INSTANCE_IDS) - set(out))
if missing:
    print("MISSING", missing, file=sys.stderr); sys.exit(1)
