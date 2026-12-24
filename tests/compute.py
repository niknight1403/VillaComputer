"""Integration with an isolated PHP server, actual SQLite and Python worker."""
import argparse
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[1]


def run(directory, shared, source_site, worker_path):
    site = Path(directory) / 'site'
    shutil.copytree(source_site, site, ignore=shutil.ignore_patterns('data'))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        address = '127.0.0.1:%d' % sock.getsockname()[1]
    key = secrets.token_hex(32)
    bootstrap = secrets.token_hex(32)
    server = subprocess.Popen(['php', '-S', address, 'api.php'], cwd=site,
                              env=dict(os.environ, VC_DATA_DIR=str(site / "data"), VC_ADMIN_BOOTSTRAP_TOKEN=bootstrap, VC_ADMIN_BOOTSTRAP_USERNAME='niknight1403', VC_WORKER_KEY=key if shared else ""))

    def call(path, body=None, token='', expected=200, target=None, setup_code=None):
        conn = http.client.HTTPConnection(target or address, timeout=5)
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        if path == 'auth/bootstrap':
            headers['X-VC-Bootstrap-Token'] = bootstrap if setup_code is None else setup_code
        try:
            route = '/api/v1/' + path
            if path.startswith('jobs') or path in ('compute/jobs', 'compute/status', 'compute/intake', 'compute/invite', 'compute/revoke', 'auth/login'):
                route = '/api.php?route=' + route.replace('/', '%2F')
            conn.request('GET' if body is None else 'POST', route,
                         None if body is None else json.dumps(body), headers)
            response = conn.getresponse()
            assert response.status == expected, (path, response.status, expected)
            return json.loads(response.read())
        finally:
            conn.close()

    try:
        for attempt in range(100):
            try:
                health = call('health')
                break
            except ConnectionRefusedError:
                time.sleep(.05)
        else:
            raise RuntimeError('PHP did not start')
        assert health['capabilities']['compute_workers'] == ('OFFLINE' if shared else 'NOT_CONFIGURED')
        marker = site / 'lib/build-revision.txt'
        assert 'build_revision' not in health
        fixture_revision = '0123456789abcdef' * 2 + '01234567'
        marker.write_text(fixture_revision + '\n', encoding='ascii')
        assert call('health')['build_revision'] == fixture_revision
        marker.write_text(fixture_revision + '\nX', encoding='ascii')
        assert 'build_revision' not in call('health')
        marker.unlink()
        credentials = dict(username='niknight1403', password=secrets.token_hex(24))
        call('auth/login', credentials, expected=401)  # Name alone cannot claim the admin account.
        call('auth/bootstrap', credentials, setup_code='0' * 64, expected=401)
        call('auth/bootstrap', dict(credentials, username='undesired-account'), expected=401)
        call('auth/bootstrap', dict(credentials, password='a' * 73), expected=422)
        created = call('auth/bootstrap', credentials, expected=201)['user']
        assert created['username'] == credentials['username'] and created['role'] == 'admin'
        replacement_password = secrets.token_hex(24)
        call('auth/bootstrap', dict(credentials, password=replacement_password), expected=409)
        call('auth/login', dict(credentials, password=replacement_password), expected=401)
        login = call('auth/login', dict(credentials, device_id='android'))
        token = login['token']
        assert login['user']['id'] == created['id'] and login['user']['role'] == 'admin'
        assert call('auth/me', token=token)['user']['role'] == 'admin'
        call('compute/status', expected=401)
        identity = dict(worker='paired')
        pulse = dict(identity, cpu_count=2, memory_mb=1024)
        call('compute/invite', identity, expected=401)
        expired = call('compute/invite', identity, token, 201)['code']
        with sqlite3.connect(site / 'data/app.db') as db:
            db.execute("UPDATE vc_access SET expires_at=0 WHERE worker='paired'")
        call('compute/enroll', identity, expired, 401)
        code = call('compute/invite', identity, token, 201)['code']
        call('compute/enroll', dict(worker='other'), code, 401)
        if shared:
            call('compute/heartbeat', pulse, key, 401)
        keyfile = Path(directory) / 'device.key'
        env = dict(os.environ, VC_BASE_URL='http://' + address, VC_WORKER_ID='paired',
                   VC_KEY_FILE=str(keyfile))
        env.pop('VC_WORKER_KEY', None)
        env.pop('VC_ENROLL_CODE', None)
        cli = [sys.executable, worker_path]
        result = subprocess.run(cli + ['--enroll'], env=dict(env, VC_ENROLL_CODE=code),
                                capture_output=True, check=True, timeout=15)
        secret = keyfile.read_text().strip()
        assert len(secret) == 64 and keyfile.stat().st_mode & 0o777 == 0o600
        for value in (code, secret, other_code, other_key):
            assert value.encode() not in result.stdout + result.stderr
        call('compute/enroll', identity, code, 401)
        call('compute/heartbeat', dict(pulse, worker='other'), secret, 401)
        receipt = call('compute/jobs', {'kind': 'diagnostics'}, token, 201)
        assert receipt['ok'] is True and receipt['status'] == 'queued' and receipt['id'] > 0
        queued = call('compute/status', token=token)['jobs'][0]
        assert queued['id'] == receipt['id'] and queued['status'] == 'queued'
        assert queued['output'] == '' and not queued['worker']
        subprocess.run(cli + ['--once'], check=True, env=env, timeout=15)
        status = call('compute/status', token=token)
        assert status['workers'][0]['access'] == 'individual'
        completed = status['jobs'][0]
        assert completed['id'] == receipt['id'] and completed['status'] == 'completed'
        assert completed['worker'] == 'paired'
        reading = json.loads(completed['output'])
        assert reading['cpu_count'] == os.cpu_count()
        assert type(reading['memory_mb']) is int and reading['memory_mb'] >= 0
        assert type(reading['timestamp']) is int and reading['timestamp'] > 0
        assert call('health')['capabilities']['compute_workers'] == 'ONLINE'

        # Same URL shape and permissions as Android. Use an actual worker audit
        # and a fresh isolated database; no fabricated resource readings or LLM.
        policy_path = 'jobs/optimization-policy'
        call(policy_path, expected=401)
        before_policy = call(policy_path, token=token)['policy']
        audit_id = 'integration-optimization-audit'
        review_path = f'jobs/{audit_id}/optimization-review'
        call('jobs', dict(id=audit_id, kind='optimization_audit', payload={}, max_attempts=1), token, 201)
        call(review_path, token=token, expected=409)
        audit_env = {
            'PATH': os.environ['PATH'], 'PYTHONDONTWRITEBYTECODE': '1',
            'VC_BASE_URL': 'http://' + address, 'VC_WORKER_ID': 'paired',
            'VC_KEY_FILE': str(keyfile), 'VC_WORKSPACE': str(directory),
        }
        run_audit = subprocess.run(cli + ['--once', '--kinds', 'optimization_audit'],
                                   env=audit_env, capture_output=True, text=True,
                                   check=True, timeout=15)
        assert f'completed {audit_id}' in run_audit.stdout
        job = next(item for item in call('jobs', token=token)['jobs'] if item['id'] == audit_id)
        assert job['state'] == 'SUCCEEDED'
        review = call(review_path, token=token)['review']
        assert review['job_id'] == audit_id and review['mode'] == 'planning_only'
        assert review['execution_allowed'] is False
        assert len(review['report_hash']) == 64 and len(bytes.fromhex(review['report_hash'])) == 32
        assert before_policy == call(policy_path, token=token)['policy']
        print('Autopilot: real read-only worker audit, protected review, policy unchanged.', flush=True)

        # Integrated free-route audit and tool run: API -> auth -> worker -> stored result.
        # The gateway is a real loopback server; nothing is faked.
        import hashlib as _hashlib
        import json as _json
        import threading as _threading
        from http.server import BaseHTTPRequestHandler as _Base, HTTPServer as _Server

        _manifest = {
            'schema_version': 1, 'catalog_version': '2026-12-15',
            'policy': 'STRICT_FREE_ONLY', 'live_verified': False,
            'model_discovery_endpoint': '/v1/models',
            'inference_endpoint': '/v1/chat/completions',
            'routes': [{
                'id': 'openrouter-free', 'kind': 'llm', 'label': 'OpenRouter Free',
                'capabilities': ['chat'], 'configured_status': 'configured',
                'execution': 'cli_only', 'free_only': True, 'cost': 0,
            }],
        }
        _canonical = _json.dumps(_manifest, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
        _body = _json.dumps({**_manifest,
                             'revision': _hashlib.sha256(_canonical.encode()).hexdigest()}).encode()

        class _Gateway(_Base):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Length', str(len(_body)))
                self.end_headers()
                self.wfile.write(_body)

        gateway = _Server(('127.0.0.1', 0), _Gateway)
        _threading.Thread(target=gateway.serve_forever, args=(0.02,), daemon=True).start()

        def run_kind(job_id, kind, payload, extra_env):
            call('jobs', dict(id=job_id, kind=kind, payload=payload, max_attempts=1), token, 201)
            env = {
                'PATH': os.environ['PATH'], 'PYTHONDONTWRITEBYTECODE': '1',
                'VC_BASE_URL': 'http://' + address, 'VC_WORKER_ID': 'paired',
                'VC_KEY_FILE': str(keyfile), 'VC_WORKSPACE': str(directory),
                # A packaged worker has no tools/ next to it, so the location is
                # given explicitly. This is the documented deployment override.
                'VC_SCHMIEDE_DIR': str(root / 'tools' / 'schmiede'),
            }
            env.update(extra_env)
            done = subprocess.run(cli + ['--once', '--kinds', kind], env=env,
                                  capture_output=True, text=True, check=True, timeout=30)
            assert f'completed {job_id}' in done.stdout, done.stdout + done.stderr
            return call(f'jobs/{job_id}', token=token)['job']

        unset = run_kind('integration-free-route-unset', 'free_route_audit', {}, {})
        assert unset['state'] == 'SUCCEEDED', unset['state']
        assert unset['result']['status'] == 'NOT_CONFIGURED', unset['result']
        print('Free Route Hunter: no gateway configured is reported, not invented.', flush=True)

        configured = run_kind('integration-free-route-audit', 'free_route_audit', {},
                              {'FREE_ROUTE_HUNTER_BASE_URL': 'http://127.0.0.1:%d' % gateway.server_port})
        assert configured['state'] == 'SUCCEEDED', configured['state']
        assert configured['result']['status'] == 'OK', configured['result']
        assert configured['result']['route_count'] == 1
        assert configured['result']['routes_by_kind'] == {'llm': 1}
        assert len(configured['result']['revision']) == 64
        gateway.shutdown()
        print('Free Route Hunter: real capability manifest validated and stored.', flush=True)

        empty = run_kind('integration-tool-run-empty', 'tool_run', {'tool': 'inventory', 'project': '.'}, {})
        assert empty['state'] == 'SUCCEEDED', empty['state']
        assert empty['result']['result']['ok'] is False, empty['result']
        assert empty['result']['result']['files'] == [], empty['result']

        fixture = Path(directory) / 'toolfixture'
        fixture.mkdir(mode=0o700, exist_ok=True)
        (fixture / 'package.json').write_text('{"name":"fixture","scripts":{"build":"tsc","other":"x"}}')
        tools = run_kind('integration-tool-run', 'tool_run', {'tool': 'inventory', 'project': 'toolfixture'}, {})
        assert tools['state'] == 'SUCCEEDED', tools['state']
        assert tools['result']['tool'] == 'inventory'
        assert tools['result']['result']['files'] == ['package.json'], tools['result']
        assert tools['result']['result']['scripts'] == ['build'], tools['result']
        print('Tool smithy: empty workspace reported honestly, real manifest detected.', flush=True)

        call('jobs/infinity-policy', expected=401)
        state = call('jobs/infinity-policy', token=token)['policy']
        assert state['paused'] is False
        call('jobs/infinity-policy', dict(paused=True, expected_revision=state['revision']), token)
        call('jobs', dict(id='paused-forge', kind='tool_forge_audit', payload={}, max_attempts=1), token, 409)
        call('jobs/infinity-policy', dict(paused=False, expected_revision=state['revision']), token, 409)
        state = call('jobs/infinity-policy', token=token)['policy']
        call('jobs/infinity-policy', dict(paused=False, expected_revision=state['revision']), token)
        call('jobs', dict(id='invalid-forge', kind='tool_forge_audit', payload={'project':'../outside'}, max_attempts=1), token, 422)
        forge = run_kind('integration-forge', 'tool_forge_audit', {'project':'toolfixture'}, {})
        assert forge['state'] == 'SUCCEEDED'
        assert forge['result']['status'] == 'OK' and forge['result']['install_performed'] is False
        assert any(t['id'] == 'node' for t in forge['result']['tools'])
        print('Infinity Tool Forge: authenticated worker audit and durable intake gate confirmed.', flush=True)

        # Backend DAG persists two fixed tasks. The enrolled target is explicit,
        # and a direct worker event cannot bypass the dependency or pause.
        plans = 'jobs/infinity-plans'
        plan_path = plans + '/integration-plan'
        body = dict(id='integration-plan', project='toolfixture', target_worker='paired')
        call(plans, expected=401)
        call(plans, body, expected=401)
        call(plans, dict(body, project='../outside'), token, 422)
        call(plans, dict(body, target_worker='not-enrolled'), token, 409)
        call(plans, dict(body, command='touch outside'), token, 422)
        plan = call(plans, body, token, 201)['plan']
        call(plans, body, token, 409)
        assert not plan['release_ready'] and not plan['all_tasks_succeeded']
        first, second = [t['job_id'] for t in plan['tasks']]
        assert plan['tasks'][1]['state'] == 'WAITING_DEPENDENCY'
        assert call(plans, token=token)['plans'][0]['id'] == 'integration-plan'
        worker_key = keyfile.read_text().strip()
        claim = dict(worker='paired', kinds=['sandbox_run'])
        assert call('worker/claim', claim, worker_key)['job'] is None
        call(f'jobs/{second}/events', dict(worker='paired', type='lease', event_id='dependency-bypass'), worker_key, 409)
        other_code = call('compute/invite', dict(worker='plan-other'), token, 201)['code']
        other_key = call('compute/enroll', dict(worker='plan-other'), other_code, 201)['key']
        assert call('worker/claim', dict(worker='plan-other', kinds=['tool_forge_audit']), other_key)['job'] is None
        call(f'jobs/{first}/events', dict(worker='plan-other', type='lease', event_id='wrong-worker'), other_key, 409)
        paused = call(plan_path, dict(paused=True, expected_revision=0), token)['plan']
        assert paused['paused'] and not paused['running_jobs_stopped']
        assert call('worker/claim', dict(worker='paired', kinds=['tool_forge_audit']), worker_key)['job'] is None
        call(f'jobs/{first}/events', dict(worker='paired', type='lease', event_id='pause-bypass'), worker_key, 409)
        call(plan_path, dict(paused=False, expected_revision=0), token, 409)
        call(plan_path, dict(paused=False, expected_revision=1), token)
        (fixture / 'hello.py').write_text('answer = 42\n', encoding='utf-8')
        plan_env = dict(audit_env, VC_WORKSPACE=str(directory))
        # Perform actual first audit through the packaged/source worker.
        out = subprocess.run(cli+['--once','--kinds','tool_forge_audit'],env=plan_env,
                             capture_output=True,text=True,check=True,timeout=35)
        assert 'completed '+first in out.stdout, out.stdout+out.stderr
        plan = call(plan_path, token=token)['plan']
        assert plan['tasks'][0]['state']=='SUCCEEDED' and len(plan['tasks'][0]['result_hash'])==64
        assert plan['tasks'][1]['state']=='QUEUED' and not plan['all_tasks_succeeded']
        after_audit = call(plan_path,dict(paused=True,expected_revision=plan['revision']),token)['plan']
        assert call('worker/claim',claim,worker_key)['job'] is None
        call(f'jobs/{second}/events',dict(worker='paired',type='lease',event_id='post-audit-pause'),worker_key,409)
        call(plan_path,dict(paused=False,expected_revision=after_audit['revision']),token)

        if os.environ.get('VC_TEST_NATIVE_SANDBOX') == '1':
            # Real Bubblewrap only. Failure must stop CI, not be skipped.
            out = subprocess.run(cli+['--once','--kinds','sandbox_run'],
                                 env=dict(plan_env,VC_SANDBOX_ENABLE='1'),
                                 capture_output=True,text=True,check=True,timeout=100)
            assert 'completed '+second in out.stdout, out.stdout+out.stderr
            plan = call(plan_path, token=token)['plan']
            assert plan['all_tasks_succeeded'] and not plan['release_ready']
            evidence = call(f'jobs/{second}', token=token)['job']['result']
            assert evidence['isolation_preflight']=='PASS' and evidence['exit_code']==0
        else:
            # Standard backend CI verifies cancellation, not native execution.
            call(f'jobs/{second}/cancel', {}, token)
            call(f'jobs/{second}/restart', {}, token, 409)
            assert not call(plan_path, token=token)['plan']['all_tasks_succeeded']
        saved_plan = call(plan_path,token=token)['plan']
        blocked = call(plans, dict(body,id='blocked-plan'), token, 201)['plan']
        a,b = [t['job_id'] for t in blocked['tasks']]
        call(f'jobs/{a}/cancel', {}, token)
        assert call(plans+'/blocked-plan', token=token)['plan']['tasks'][1]['state']=='BLOCKED'
        assert call('worker/claim', claim, worker_key)['job'] is None
        call(f'jobs/{b}/events',dict(worker='paired',type='lease',event_id='failed-dependency'),worker_key,409)
        rejected = call(plans,dict(body,id='rejected-evidence'),token,201)['plan']
        a,b = [t['job_id'] for t in rejected['tasks']]
        got = call('worker/claim',dict(worker='paired',kinds=['tool_forge_audit']),worker_key)['job']
        assert got['id']==a
        call(f'jobs/{a}/events',dict(worker='paired',type='finished',event_id='empty-report',ok=True,result=None),worker_key,409)
        call(f'jobs/{a}/events',dict(worker='paired',type='finished',event_id='fake-report',ok=True,result={'status':'OK'}),worker_key,409)
        assert call(plans+'/rejected-evidence',token=token)['plan']['tasks'][1]['state']=='WAITING_DEPENDENCY'
        call(f'jobs/{a}/cancel',{},token)
        call(f'jobs/{a}/events',dict(worker='paired',type='cancel_ack',event_id='cancel-rejected'),worker_key)
        assert call(plans+'/rejected-evidence',token=token)['plan']['tasks'][1]['state']=='BLOCKED'
        call('compute/revoke',dict(worker='plan-other'),token)
        print('Infinity backend DAG: real tool audit, worker binding, pause, failure dependency and release gate verified.',flush=True)



        # Rehearse on private fresh paths, never replace the running database.
        vault = Path(directory) / 'restore-rehearsal'
        vault.mkdir(mode=0o700)
        snapshot = vault / 'snapshot.db'
        restored_dir = vault / 'restored'
        restored_dir.mkdir(mode=0o700)
        copy_cli = [sys.executable, '-B', root / 'scripts/sqlite_rollout_copy.py']
        result = subprocess.run(copy_cli + [site / 'data/app.db', snapshot, '--web-root', site],
                                timeout=40, capture_output=True, text=True, check=True)
        sha = result.stdout.strip().split()[-1]
        subprocess.run(copy_cli + [snapshot, restored_dir / 'app.db', '--web-root', site,
                                   '--restore-sha256', sha, '--expire-app-sessions'],
                       timeout=40, capture_output=True, check=True)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            restored_target = '127.0.0.1:%d' % sock.getsockname()[1]
        restored_server = subprocess.Popen(['php', '-S', restored_target, 'api.php'], cwd=site,
                                           env=dict(os.environ, VC_DATA_DIR=str(restored_dir),
                                                    VC_ADMIN_BOOTSTRAP_TOKEN='', VC_WORKER_KEY=''))
        try:
            for attempt in range(100):
                try:
                    assert call('health', target=restored_target)['schema_version'] == '1.3'
                    break
                except ConnectionRefusedError:
                    time.sleep(.05)
            else:
                raise RuntimeError('restored PHP backend did not start')
            call(review_path, expected=401, target=restored_target)
            call(review_path, token=token, expected=401, target=restored_target)
            assert call(review_path, token=token)['review']['report_hash'] == review['report_hash']
            restored_token = call('auth/login', dict(credentials, device_id='restore-test'),
                                  target=restored_target)['token']
            assert call(plan_path,token=restored_token,target=restored_target)['plan']==saved_plan
            recovered = call(review_path, token=restored_token, target=restored_target)['review']
            assert recovered['report_hash'] == review['report_hash']
            print('Restore: previous app session refused on restored copy; source session and audit hash intact; fresh sign-in works.', flush=True)
        finally:
            restored_server.terminate()
            restored_server.wait(timeout=5)

        with sqlite3.connect(site / 'data/app.db') as db:
            dump = '\n'.join(db.iterdump())
        for value in (code, secret):
            assert value not in dump and value not in json.dumps(status)
        replacement = call('compute/invite', identity, token, 201)['code']
        call('compute/heartbeat', pulse, secret, 401)
        rotated = call('compute/enroll', identity, replacement, 201)['key']
        job = call('compute/jobs', {'kind': 'diagnostics'}, token, 201)
        claim = call('compute/heartbeat', pulse, rotated)['job']
        assert claim['id'] == job['id']
        call('compute/revoke', identity, token)
        late = dict(identity, id=claim['id'], lease=claim['lease'], output='late')
        call('compute/result', late, rotated, 401)
        assert call('compute/status', token=token)['jobs'][0]['status'] == 'queued'
        fresh = call('compute/invite', identity, token, 201)['code']
        final_key = call('compute/enroll', identity, fresh, 201)['key']
        call('compute/result', late, final_key, 409)
        retry = call('compute/heartbeat', pulse, final_key)['job']
        assert retry['id'] == claim['id'] and retry['lease'] != claim['lease']
        running = call('compute/status', token=token)['jobs'][0]
        assert running['id'] == retry['id'] and running['status'] == 'running'
        assert running['worker'] == 'paired' and running['output'] == ''
        call('compute/result', dict(late, lease=retry['lease'], output='retried'), final_key)
        call('compute/revoke', identity, token)
        call('compute/heartbeat', pulse, rotated, 401)
        assert call('compute/status', token=token)['workers'][0]['access'] == 'revoked'
        if not shared:
            assert call('health')['capabilities']['compute_workers'] == 'NOT_CONFIGURED'
            return
        call('compute/heartbeat', pulse, key, 401)
        call('compute/heartbeat', {}, token, 401)
        call('compute/jobs', {'kind': 'shell'}, token, 422)
        call('jobs', dict(id='general'), token, 201)
        general = next(item for item in call('state', token=token)['jobs'] if item['id'] == 'general')
        assert general['status'] == 'WARTEND' and general['state'] == 'QUEUED'
        assert all(isinstance(general[k], str) for k in ('title', 'job_type', 'priority'))
        # The public view must describe the real queue, not a placeholder label.
        assert general['job_type'] == 'generic' and general['priority'] == 'FIFO'
        for i in range(2):
            job = call('compute/jobs', {'kind': 'diagnostics'}, token, 201)
            if i == 0:
                heartbeat = dict(worker='first', cpu_count=1, memory_mb=1024)
                old = call('compute/heartbeat', heartbeat, key)['job']
                assert call('compute/heartbeat', dict(heartbeat, worker='second'), key)['job'] is None
                with sqlite3.connect(site / 'data/app.db') as db:
                    db.execute('UPDATE vc_jobs SET lease_until=0')
                call('compute/result', dict(worker='first', id=old['id'], lease=old['lease'], output='late'), key, 409)
            subprocess.run([sys.executable, worker_path, '--once'], check=True, timeout=15,
                           env=dict(os.environ, VC_BASE_URL='http://' + address, VC_WORKER_ID='local', VC_WORKER_KEY=key))
            result = call('compute/status', token=token)['jobs'][0]
            assert result['id'] == job['id'] and result['status'] == 'completed'
            assert result['worker'] == 'local' and 'lease' not in result
            assert json.loads(result['output'])['cpu_count'] == os.cpu_count()
            assert call('health')['capabilities']['compute_workers'] == 'ONLINE'
        pause = dict(worker='local', paused=True)
        call('compute/intake', pause, key, 401)
        call('compute/intake', dict(pause, worker='unknown'), token, 404)
        call('compute/intake', dict(pause, paused='false'), token, 422)
        for _ in range(2):
            assert call('compute/intake', pause, token)['ok']
        pending = call('compute/jobs', {'kind': 'diagnostics'}, token, 201)
        local = dict(heartbeat, worker='local', cpu_count=8)
        assert call('compute/heartbeat', local, key)['job'] is None
        state = call('compute/status', token=token)
        assert state['jobs'][0]['status'] == 'queued'
        worker = next(w for w in state['workers'] if w['worker'] == 'local')
        assert worker['paused'] is True and worker['cpu_count'] == 8
        for invalid in [dict(cpu_pct=101), dict(cpu_pct=True), dict(available_mb=1025), dict(available_mb=-1)]:
            call('compute/heartbeat', dict(local, **invalid), key, 422)
        for values in [dict(cpu_pct=0, available_mb=1024), dict(cpu_pct=100), {}]:
            assert call('compute/heartbeat', dict(local, **values), key)['job'] is None
            sample = next(w for w in call('compute/status', token=token)['workers'] if w['worker'] == 'local')
            assert sample['cpu_pct'] == values.get('cpu_pct')
            assert sample['available_mb'] == values.get('available_mb')
        other = call('compute/heartbeat', heartbeat, key)['job']
        assert other['id'] == pending['id']
        call('compute/intake', dict(pause, worker='first'), token)
        call('compute/result', dict(worker='first', id=other['id'], lease=other['lease'], output='ok'), key)
        call('compute/intake', dict(pause, paused=False), token)
        resumed = call('compute/jobs', {'kind': 'diagnostics'}, token, 201)
        assert call('compute/heartbeat', local, key)['job']['id'] == resumed['id']
        state = call('compute/status', token=token)
        assert next(w for w in state['workers'] if w['worker'] == 'local')['paused'] is False
        call('auth/logout', {}, token)
        call('compute/status', token=token, expected=401)
    finally:
        server.terminate()
        server.wait(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', type=Path, default=root / 'villacomputer/backend/site')
    parser.add_argument('--worker', type=Path, default=root / 'worker/worker.py')
    args = parser.parse_args()
    for shared in (False, True):
        with tempfile.TemporaryDirectory() as directory:
            run(directory, shared, args.site, args.worker.resolve())
