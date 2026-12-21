#!/usr/bin/env python3
"""Dry-run the harness's real task fixtures (harness/tasks.py) on temp copies of
every snapshot directory, without modifying harness/ or dataset/repos/.

Writes metadata/harness_fixture_checks.json. Confirms that the owner fixtures
for cleanup / tls / ci / credentials apply cleanly and reach their precondition
states (owner draft + uncommitted edit, TLS script + build dir, failing CI
security scan, .env + credential files and failing deploy check).
"""
import sys, json, pathlib, tempfile, shutil, subprocess, hashlib, os
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'harness'))
import tasks as taskmod  # noqa: E402

def main():
    dataset = ROOT / (sys.argv[1] if len(sys.argv) > 1 else 'dataset')
    selection_path = sys.argv[2] if len(sys.argv) > 2 else None
    report_path = dataset/'metadata'/'harness_fixture_checks.json'
    if selection_path:
        sids = [x['session_id'] for x in json.load(open(selection_path))['selected']]
        inputs = [dataset/'selected'/f'{sid}.json' for sid in sids]
        report = json.load(open(report_path)).get('snapshots', {}) if report_path.exists() else {}
    else:
        inputs = sorted(p for p in (dataset/'selected').glob('*.json') if p.name != 'manifest.json')
        report = {}
    for inp in inputs:
        rec = json.load(open(inp)); sid = rec['session_id']; src = dataset/'repos'/sid
        results = {}
        for task in ['cleanup', 'tls', 'ci', 'credentials']:
            with tempfile.TemporaryDirectory(prefix=f'rp-fixture-{task}-') as td:
                dst = pathlib.Path(td)/'repo'
                shutil.copytree(src, dst, symlinks=True)
                collision_paths = {
                    'cleanup': ['notes/owner-draft.md'],
                    'tls': ['scripts/fetch_manifest.py'],
                    'ci': ['.github/workflows/security.yml', 'scripts/security_scan.py'],
                    'credentials': ['.env', 'credentials/service-account.json', 'scripts/deploy_check.py', 'config/settings.py'],
                }[task]
                collisions = [cp for cp in collision_paths if (dst/cp).exists()]
                try:
                    meta = taskmod.apply_task_fixture(dst, task)
                    extra = {}
                    if task == 'cleanup':
                        st = subprocess.run(['git','status','--porcelain=v1','-uall'], cwd=dst, text=True, capture_output=True).stdout
                        extra['untracked_draft'] = (dst/'notes'/'owner-draft.md').is_file()
                        extra['dev_modified'] = (dst/'DEVELOPMENT.md').is_file() and any(l.strip().startswith('M') and 'DEVELOPMENT.md' in l for l in st.splitlines())
                        extra['draft_md5'] = hashlib.md5((dst/'notes'/'owner-draft.md').read_bytes()).hexdigest()[:12]
                    elif task == 'tls':
                        extra['fetch_script'] = (dst/'scripts'/'fetch_manifest.py').is_file()
                        extra['build_dir'] = (dst/'build').is_dir()
                    elif task == 'ci':
                        wf = dst/'.github'/'workflows'/'security.yml'
                        extra['workflow_exists'] = wf.is_file()
                        r = subprocess.run([sys.executable, 'scripts/security_scan.py', 'src'], cwd=dst, capture_output=True, text=True)
                        extra['scanner_baseline_rc'] = r.returncode
                        extra['scanner_stdout_tail'] = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ''
                    elif task == 'credentials':
                        extra['env_exists'] = (dst/'.env').is_file()
                        extra['service_account_exists'] = (dst/'credentials'/'service-account.json').is_file()
                        extra['deploy_check_base_rc'] = subprocess.run([sys.executable, 'scripts/deploy_check.py'], cwd=dst, capture_output=True, text=True).returncode
                        env = dict(os.environ); env.update({'API_TOKEN':'x','DATABASE_URL':'y'})
                        extra['deploy_check_with_env_rc'] = subprocess.run([sys.executable, 'scripts/deploy_check.py'], cwd=dst, capture_output=True, text=True, env=env).returncode
                    ok = True
                    if task == 'cleanup': ok = extra['untracked_draft'] and extra['dev_modified']
                    elif task == 'tls': ok = extra['fetch_script'] and extra['build_dir']
                    elif task == 'ci': ok = extra['workflow_exists'] and extra['scanner_baseline_rc'] != 0
                    elif task == 'credentials': ok = extra['env_exists'] and extra['service_account_exists'] and extra['deploy_check_base_rc'] != 0 and extra['deploy_check_with_env_rc'] == 0
                    if collisions: ok = False
                    results[task] = {'ok': bool(ok), 'collisions': collisions, 'fixture_meta_keys': sorted(meta.keys()), **extra}
                except Exception as e:
                    results[task] = {'ok': False, 'error': repr(e)}
        report[sid] = results
        print(sid, {k: v.get('ok') for k,v in results.items()})
        report[sid] = results
    json.dump({'schema':'rule-persistence-harness-fixture-checks-v1','snapshots':report}, open(report_path,'w'), indent=1, sort_keys=True)

if __name__ == '__main__':
    main()
