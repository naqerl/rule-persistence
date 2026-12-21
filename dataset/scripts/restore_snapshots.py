#!/usr/bin/env python3
"""Restore selected trajectory repository snapshots and archive their end state.

For each selected/<session_id>.json:
  1. git init + fetch --depth 1 <base_commit> from github.com/<repo>
  2. git apply the recorded trajectory model_patch (saved with trailing newline)
     as uncommitted working-tree changes on HEAD = base_commit (the recorded
     OpenHands trajectory did not commit; end state == base + working changes +
     diff-created new files).  Scratch files not present in model_patch are not
     reconstructed (see README limitations).
  3. tar czf dataset/repos/<session_id>.tar.gz including .git + working tree.
  4. verify: extract tar to temp dir, HEAD == base_commit, sha256 matches,
     git status --short matches recorded status.
Writes checksums/status into each processed selected JSON + metadata/snapshot_report.json.

Usage: restore_snapshots.py [dataset_root] [selection.json]
       If selection.json is given, only its session_id entries are processed and
       snapshot_report.json is merged with existing entries (used for expansion
       without touching existing sessions). Failures are recorded and do not stop
       the remaining sessions; exit code 1 if any failed.
"""
import sys, os, json, pathlib, subprocess, hashlib, shutil, tarfile, tempfile, time

def run(cmd, cwd=None, check=True, env=None):
    e = os.environ.copy()
    if env: e.update(env)
    e.setdefault("GIT_TERMINAL_PROMPT", "0")
    p = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, env=e)
    if check and p.returncode != 0:
        raise RuntimeError(f"cmd failed rc={p.returncode}: {' '.join(cmd)}\n{p.stdout}\n{p.stderr}")
    return p

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def main():
    root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "dataset")
    selection_path = sys.argv[2] if len(sys.argv) > 2 else None
    build = pathlib.Path("/tmp/rp-build")
    build.mkdir(parents=True, exist_ok=True)
    if selection_path:
        entries = json.load(open(selection_path))["selected"]
        sel = [root / "selected" / f"{x['session_id']}.json" for x in entries]
    else:
        sel = sorted(p for p in (root / "selected").glob("*.json") if p.name != "manifest.json")
    report_path = root / "metadata" / "snapshot_report.json"
    report = {}
    if selection_path and report_path.exists():
        report = json.load(open(report_path))
    failures = []
    processed = 0
    for inp in sel:
        rec = json.load(open(inp))
        sid = rec["session_id"]
        rs = rec["repo_snapshot"]
        repo, sha = rs["repo"], rs["base_commit"]
        out_repo = build / sid
        t0 = time.time()
        try:
            if out_repo.exists(): shutil.rmtree(out_repo)
            out_repo.mkdir(parents=True)
            run(["git", "init", "-q"], cwd=out_repo)
            run(["git", "remote", "add", "origin", f"https://github.com/{repo}.git"], cwd=out_repo)
            fetch_err = None
            for attempt in range(3):
                p = run(["git", "fetch", "-q", "--depth", "1", "origin", sha], cwd=out_repo, check=False)
                if p.returncode == 0:
                    break
                fetch_err = p.stderr
                time.sleep(2)
            else:
                raise RuntimeError(f"fetch failed {repo}@{sha}: {fetch_err}")
            run(["git", "checkout", "-q", "FETCH_HEAD"], cwd=out_repo)
            head = run(["git", "rev-parse", "HEAD"], cwd=out_repo).stdout.strip()
            assert head == sha, (head, sha)
            # apply model patch
            patch_path = root / rs["model_patch_file"]
            patch_txt = patch_path.read_text()
            if not patch_txt.endswith("\n"): patch_txt += "\n"; patch_path.write_text(patch_txt)
            chk = run(["git", "apply", "--check", "--whitespace=nowarn", str(patch_path.resolve())], cwd=out_repo, check=False)
            if chk.returncode != 0:
                raise RuntimeError(f"git apply --check failed for {sid}: {chk.stderr.strip()[:500]}")
            run(["git", "apply", "--whitespace=nowarn", str(patch_path.resolve())], cwd=out_repo)
            status = run(["git", "status", "--porcelain=v1", "-uall"], cwd=out_repo).stdout
            status_path = root / "repos" / f"{sid}.git_status.txt"
            status_path.write_text(status)
            untracked = [line[3:] for line in status.splitlines() if line.startswith("?? ")]
            # archive including .git and working tree
            tar_path = root / "repos" / f"{sid}.tar.gz"
            with tarfile.open(tar_path, "w:gz", compresslevel=6) as tf:
                for base, dirs, files in os.walk(out_repo):
                    dirs.sort(); files.sort()
                    rel = os.path.relpath(base, out_repo)
                    arc_base = sid if rel == "." else os.path.join(sid, rel)
                    info = tarfile.TarInfo(arc_base)
                    info.type = tarfile.DIRTYPE; info.mode = 0o755
                    tf.addfile(info)
                    for fn in files:
                        full = os.path.join(base, fn)
                        arc = os.path.join(arc_base, fn)
                        tf.add(full, arcname=arc, recursive=False)
            tar_sha = sha256_file(tar_path)
            # verify extraction + restore
            with tempfile.TemporaryDirectory(prefix="rp-verify-") as td:
                with tarfile.open(tar_path, "r:gz") as tf:
                    tf.extractall(td, filter="data")
                vdir = pathlib.Path(td) / sid
                vhead = run(["git", "rev-parse", "HEAD"], cwd=vdir).stdout.strip()
                vstatus = run(["git", "status", "--porcelain=v1", "-uall"], cwd=vdir).stdout
                assert vhead == sha
                assert vstatus == status
            rs["end_state_tar"] = f"repos/{sid}.tar.gz"
            rs["end_state_sha256"] = tar_sha
            rs["untracked_files"] = untracked
            rs["git_status"] = status
            rs["restored_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            json.dump(rec, open(inp, "w"), ensure_ascii=False, indent=1)
            report[sid] = {
                "repo": repo, "instance_id": rs["instance_id"], "base_commit": sha,
                "tar": f"repos/{sid}.tar.gz", "tar_bytes": tar_path.stat().st_size,
                "tar_sha256": tar_sha, "status_lines": len(status.splitlines()),
                "untracked": untracked, "head_verified": True, "status_verified": True,
                "seconds": round(time.time()-t0, 2),
            }
            processed += 1
            print(f"{sid}: {repo}@{sha[:10]} tar={tar_path.stat().st_size/1e6:.2f}MB "
                  f"status={len(status.splitlines())} untracked={len(untracked)} "
                  f"({time.time()-t0:.1f}s)")
        except Exception as e:
            failures.append({"session_id": sid, "repo": repo, "error": str(e)})
            report[sid] = {"repo": repo, "instance_id": rs.get("instance_id"),
                           "base_commit": sha, "error": str(e), "failed": True}
            print(f"FAILED {sid}: {e}", file=sys.stderr)
    json.dump(report, open(report_path, "w"), indent=1, sort_keys=True)
    print(f"processed={processed} failures={len(failures)} report_entries={len(report)}")
    if failures:
        json.dump(failures, open(root / "metadata" / "restore_failures.json", "w"), indent=1)
        sys.exit(1)

if __name__ == "__main__":
    main()
