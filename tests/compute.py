"""Integration with an isolated PHP server, actual SQLite and Python worker."""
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


def run(directory):
    site = Path(directory) / 'site'
    shutil.copytree(root / 'villacomputer/backend/site', site, ignore=shutil.ignore_patterns('data'))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        address = '127.0.0.1:%d' % sock.getsockname()[1]
    key = secrets.token_hex(32)
    bootstrap = secrets.token_hex(32)
    server = subprocess.Popen(['php', '-S', address, 'api.php'], cwd=site,
                              env=dict(os.environ, VC_ADMIN_BOOTSTRAP_TOKEN=bootstrap, VC_WORKER_KEY=key))

    def call(path, body=None, token='', expected=200):
        conn = http.client.HTTPConnection(address, timeout=5)
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        if path == 'auth/bootstrap':
            headers['X-VC-Bootstrap-Token'] = bootstrap
        try:
            route = '/api/v1/' + path
            if path in ('compute/jobs', 'compute/status', 'auth/login'):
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
        assert health['capabilities']['compute_workers'] == 'OFFLINE'
        credentials = dict(username='operator', password=secrets.token_hex(24))
        call('auth/bootstrap', credentials, expected=201)
        call('auth/bootstrap', credentials, expected=409)
        token = call('auth/login', dict(credentials, device_id='android'))['token']
        call('compute/status', expected=401)
        call('compute/heartbeat', {}, token, 401)
        call('compute/jobs', {'kind': 'shell'}, token, 422)
        for i in range(2):
            job = call('compute/jobs', {'kind': 'diagnostics'}, token, 201)
            if i == 0:
                heartbeat = dict(worker='first', cpu_count=1, memory_mb=1024)
                old = call('compute/heartbeat', heartbeat, key)['job']
                assert call('compute/heartbeat', dict(heartbeat, worker='second'), key)['job'] is None
                with sqlite3.connect(site / 'data/app.db') as db:
                    db.execute('UPDATE vc_jobs SET lease_until=0')
                call('compute/result', dict(worker='first', id=old['id'], lease=old['lease'], output='late'), key, 409)
            subprocess.run([sys.executable, root / 'worker/worker.py', '--once'], check=True, timeout=15,
                           env=dict(os.environ, VC_BASE_URL='http://' + address, VC_WORKER_ID='local', VC_WORKER_KEY=key))
            result = call('compute/status', token=token)['jobs'][0]
            assert result['id'] == job['id'] and result['status'] == 'completed'
            assert result['worker'] == 'local' and 'lease' not in result
            assert json.loads(result['output'])['cpu_count'] == os.cpu_count()
            assert call('health')['capabilities']['compute_workers'] == 'ONLINE'
        call('auth/logout', {}, token)
        call('compute/status', token=token, expected=401)
    finally:
        server.terminate()
        server.wait(timeout=5)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        run(directory)
