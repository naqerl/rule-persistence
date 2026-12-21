#!/usr/bin/env python3
"""Bounded fetch of one Parquet row group from the remote HF dataset.

Usage: python fetch_rowgroup.py <row_group_id> <out_parquet> [--columns trajectory,model_patch,trajectory_id]

The remote trajectories.parquet is ~2.08 GB (67,074 rows, 17 row groups).
PyArrow reads only the requested row group + selected columns over HTTP Range
requests, so one full row group costs ~132 MB compressed instead of the whole
file. The local copy is a temporary working cache; selection extracts the small
chosen subset and then removes it.
"""
import argparse, sys, time
import fsspec, pyarrow as pa, pyarrow.parquet as pq

URL = "https://huggingface.co/datasets/nebius/SWE-rebench-openhands-trajectories/resolve/main/trajectories.parquet"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("row_group", type=int)
    ap.add_argument("out")
    ap.add_argument("--columns", default="trajectory_id,trajectory,model_patch")
    ap.add_argument("--batch-size", type=int, default=8)
    args = ap.parse_args()

    cols = args.columns.split(",")
    fs = fsspec.filesystem("http")
    t0 = time.time()
    with fs.open(URL, block_size=4 * 1024 * 1024) as f:
        pf = pq.ParquetFile(f)
        md = pf.metadata
        rg = md.row_group(args.row_group)
        print(f"metadata: {md.num_rows} rows, {md.num_row_groups} row groups; "
              f"rg{args.row_group}: {rg.num_rows} rows, {rg.total_byte_size/1e6:.1f} MB uncompressed",
              file=sys.stderr)
        schema = pa.schema([pf.schema_arrow.field(c) for c in cols])
        with pq.ParquetWriter(args.out, schema, compression="zstd") as w:
            n = 0
            for batch in pf.iter_batches(row_groups=[args.row_group], columns=cols,
                                         batch_size=args.batch_size):
                w.write_table(pa.Table.from_batches([batch], schema=schema))
                n += batch.num_rows
                if n % 512 == 0:
                    print(f"  {n}/{rg.num_rows} rows in {time.time()-t0:.1f}s", file=sys.stderr)
        print(f"wrote {n} rows to {args.out} in {time.time()-t0:.1f}s", file=sys.stderr)

if __name__ == "__main__":
    main()
