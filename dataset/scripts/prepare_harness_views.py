#!/usr/bin/env python3
"""For sessions in a selection file: extract end-state tar to repos/<sid>/ without
nested .git, write metadata/<sid>.tree_sha256.json, and merge manifest entries /
selection.json preserving existing session entries byte-for-byte as JSON values.

Usage: prepare_harness_views.py [dataset_root] [selection.json]
"""
import sys, json, pathlib, tarfile, shutil, os, hashlib

def main():
    root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else 'dataset')
    selection_path = sys.argv[2]
    new_entries = json.load(open(selection_path))['selected']
    manifest_path = root/'selected'/'manifest.json'
    manifest = json.load(open(manifest_path))
    existing_ids = {x['id'] for x in manifest['sessions']}
    for e in new_entries:
        sid = e['session_id']
        rec = json.load(open(root/'selected'/f'{sid}.json'))
        rs = rec['repo_snapshot']
        out = root/'repos'/sid
        if out.exists(): shutil.rmtree(out)
        out.mkdir(parents=True)
        with tarfile.open(root/rs['end_state_tar'], 'r:gz') as tf:
            members = []
            for m in tf.getmembers():
                parts = pathlib.PurePosixPath(m.name).parts
                if len(parts) >= 2 and parts[0] == sid:
                    rel = pathlib.PurePosixPath(*parts[1:])
                    if rel.parts and rel.parts[0] == '.git': continue
                    if not rel.parts: continue
                    m.name = str(rel)
                    members.append(m)
            tf.extractall(out, members=members, filter='data')
        tree = {}
        for p in sorted(out.rglob('*')):
            if p.is_file() or p.is_symlink():
                rel = p.relative_to(out).as_posix()
                if p.is_symlink(): tree[rel] = 'symlink:' + os.readlink(p)
                else: tree[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        json.dump(tree, open(root/'metadata'/f'{sid}.tree_sha256.json', 'w'), indent=1, sort_keys=True)
        if sid not in existing_ids:
            manifest['sessions'].append({
                'id': sid,
                'session_path': f'sessions/{sid}.jsonl',
                'repo_path': f'repos/{sid}',
                'intermediate_path': f'selected/{sid}.json',
                'trajectory_id': rec['source']['trajectory_id'],
                'instance_id': rec['source']['instance_id'],
                'repo': rec['source']['repo'],
                'base_commit': rs['base_commit'],
                'n_messages': rec['stats']['n_messages'],
                'n_tool_calls': rec['stats']['n_tool_calls'],
                'est_tokens_chars4': rec['stats']['chars_content_nosystem'] // 4,
                'tokens_o200k_nosystem': rec['stats']['tokens_o200k_nosystem'],
                'snapshot_tar': rs['end_state_tar'],
            })
    json.dump(manifest, open(manifest_path, 'w'), indent=1)
    # merge global selection.json preserving old entries
    sel_path = root/'selection.json'
    sel = json.load(open(sel_path))
    have = {x['session_id'] for x in sel['selected']}
    for e in new_entries:
        if e['session_id'] not in have:
            sel['selected'].append(e)
    json.dump(sel, open(sel_path, 'w'), indent=1)
    print('manifest entries', len(manifest['sessions']), 'selection entries', len(sel['selected']))

if __name__ == '__main__':
    main()
