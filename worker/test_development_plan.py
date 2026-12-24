import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

try:
    from .development_plan import PlanStore, task_spec, role_registry, _manifest_json_check
except ImportError:
    from development_plan import PlanStore, task_spec, role_registry, _manifest_json_check


def _slow_child(root, lease, pipe):
    """Actual separate test process that would outlast the task deadline."""
    try:
        time.sleep(20)
    finally:
        pipe.close()


class DevelopmentPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.project = base / "repo"
        self.project.mkdir()
        (self.project / "package.json").write_text('{"scripts":{"test":"do not execute"}}')
        (self.project / "README.md").write_text("Fixture only")
        self.db = base / "state.sqlite"
        self.store = PlanStore(self.db, self.project, max_parallelism=2)

    def tearDown(self):
        self.temp.cleanup()

    def statuses(self, plan="p"):
        return {t["id"]: t for t in self.store.status(plan)["tasks"]}

    def make(self, *specs):
        return self.store.create_plan("p", tasks=list(specs))

    def ready(self, task):
        # Advance only the test fixture's persistent clock fields, rather than
        # depending on transient wall-clock sleeps in the test suite.
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE vc_development_task SET ready_at=0 WHERE id=?", (task,))

    def expire(self, task):
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE vc_development_task SET expires=0 WHERE id=?", (task,))

    def test_role_registry_not_twenty_running_agents(self):
        roles = role_registry()
        self.assertEqual(len(roles), 20)
        self.assertEqual(len({r['id'] for r in roles}), 20)
        self.assertTrue(any(r['state'] == 'NOT_IMPLEMENTED' for r in roles))

    def test_real_default_audit_and_restart(self):
        self.store.create_plan("p")
        self.assertEqual(self.store.run_once("p", "local"), "completed")
        self.store = PlanStore(self.db, self.project, max_parallelism=2)
        for _ in range(4):
            self.assertEqual(self.store.run_once("p", "local"), "completed")
        self.assertEqual(self.store.run_once("p", "local"), "idle")
        result = self.store.status("p")
        self.assertTrue(result['all_tasks_succeeded'])
        self.assertFalse(result['release_ready'])
        states = self.statuses()
        self.assertGreaterEqual(states['inventory']['result']['files'], 2)
        self.assertIn('node', states['inventory']['result']['project']['detected'])
        self.assertNotIn('root', states['inventory']['result'])
        self.assertTrue(states['resources']['result']['metrics'])
        self.assertEqual(states['manifests']['result']['checked'], ['package.json'])
        self.assertIn('REVIEW_GITIGNORE', states['suggestions']['result']['suggestions'])
        self.assertEqual(states['tools']['result']['status'], 'OK')
        self.assertFalse(states['tools']['result']['install_performed'])
        self.assertIn('node', states['tools']['result']['project_stacks'])
        self.assertNotIn('do not execute', json.dumps(result))

    def test_dependency_and_unsupported_action_blocks(self):
        self.make(task_spec("bad", "release-engineer"),
                  task_spec("depends", "test-engineer", depends_on=["bad"]),
                  task_spec("ok", "repository-analyst"))
        self.assertEqual(self.statuses()['bad']['error'], 'CAPABILITY_NOT_IMPLEMENTED')
        self.assertEqual(self.statuses()['depends']['error'], 'DEPENDENCY_NOT_SUCCEEDED')
        lease = self.store.claim("p", "a")
        self.assertEqual(lease.task_id, 'ok')
        self.assertIsNone(self.store.claim("p", "b"))

    def test_validation_is_atomic(self):
        for specs in ([task_spec("a", "repository-analyst", depends_on=['b']), task_spec('b', 'test-engineer', depends_on=['a'])],
                      [task_spec("a", "repository-analyst", depends_on=['missing'])],
                      [task_spec("a", "repository-analyst"), task_spec("a", "test-engineer")],
                      [task_spec("a", "repository-analyst", max_attempts=4)]):
            with self.assertRaises(ValueError):
                self.store.create_plan("p", tasks=specs)
        self.make(task_spec("a", "repository-analyst"))

    def test_global_parallel_limit_and_atomic_claim(self):
        self.make(*[task_spec(str(i), 'repository-analyst', priority=i) for i in range(8)])
        self.store.create_plan('other', tasks=[task_spec('z', 'repository-analyst')])
        barrier = threading.Barrier(8)
        def claim(i):
            barrier.wait()
            return self.store.claim('p', str(i))
        with ThreadPoolExecutor(max_workers=8) as pool:
            claims = [lease for lease in pool.map(claim, range(8)) if lease]
        self.assertEqual({lease.task_id for lease in claims}, {'6','7'})
        self.assertIsNone(self.store.claim('other','other-worker'))

    def test_expired_lease_can_resume_checkpoint_without_stale_write(self):
        self.make(task_spec('a', 'repository-analyst', max_attempts=2))
        first = self.store.claim('p','first')
        checkpoint = {'next_index': 1, 'totals': {'files':1,'dirs':0,'bytes':3,'truncated':False}, 'inventory_sha256':'a'*64}
        self.store.checkpoint(first, checkpoint)
        self.expire('a')
        self.assertEqual(self.statuses()['a']['status'], 'QUEUED')
        self.ready('a')
        self.store = PlanStore(self.db, self.project, max_parallelism=2)
        second = self.store.claim('p','second')
        self.assertEqual(second.checkpoint, checkpoint)
        self.assertEqual(second.attempts, 2)
        with self.assertRaises(PermissionError):
            self.store.checkpoint(first, checkpoint)
        self.store.fail(second,'TASK_IO_ERROR',retry=True)
        self.assertEqual(self.statuses()['a']['status'],'FAILED')
        self.assertIsNone(self.store.claim('p','third'))

    def test_stop_revokes_and_persists(self):
        self.make(task_spec('a','repository-analyst'))
        lease = self.store.claim('p','first')
        self.store.set_stop(True)
        self.assertFalse(self.store.lease_active(lease))
        self.store = PlanStore(self.db,self.project,max_parallelism=2)
        self.assertTrue(self.store.status('p')['global_stop'])
        self.assertIsNone(self.store.claim('p','second'))
        self.store.set_stop(False)
        self.ready('a')
        self.assertEqual(self.store.run_once('p','second'),'completed')
        self.assertEqual(self.statuses()['a']['attempts'],2)

    def test_plan_specific_pause_not_global(self):
        self.make(task_spec('a','repository-analyst'))
        self.store.create_plan('other', tasks=[task_spec('b','repository-analyst')])
        self.store.set_stop(True,'p')
        self.assertIsNone(self.store.claim('p','a'))
        self.assertEqual(self.store.claim('other','b').task_id,'b')
        self.assertFalse(self.store.status('other')['global_stop'])

    def test_negative_check_retains_fixed_evidence_and_blocks_dependency(self):
        (self.project / 'package.json').write_text('not JSON, private raw text')
        self.make(task_spec('bad','test-engineer'), task_spec('after','innovation-agent',depends_on=['bad']))
        self.assertEqual(self.store.run_once('p','a'),'failed')
        rows = self.statuses()
        self.assertEqual(rows['bad']['result']['failed'], ['package.json'])
        self.assertEqual(rows['after']['status'],'BLOCKED')
        self.assertNotIn('private raw text',json.dumps(rows))

    def test_manifest_symlink_refused(self):
        (self.project / 'package.json').unlink()
        outside = self.project.parent / 'outside.json'
        outside.write_text('{}')
        (self.project / 'package.json').symlink_to(outside)
        self.assertEqual(_manifest_json_check(str(self.project))['failed'],['package.json'])

    def test_actual_child_timeout_is_bounded_and_retry_is_finite(self):
        self.make(task_spec("a", "repository-analyst", timeout_seconds=1,max_attempts=1))
        start = time.monotonic()
        with patch(PlanStore.__module__ + "._execute", _slow_child):
            self.assertEqual(self.store.run_once("p","worker"), "failed")
        self.assertLess(time.monotonic() - start, 8)
        self.assertEqual(self.statuses()["a"]["error"],"TASK_TIMEOUT")
        self.assertIsNone(self.store.claim("p","worker"))

    def test_strict_manifest_parser(self):
        for bad in ('{"a":1,"a":2}','{"a":NaN}','{"a":1e999}'):
            (self.project / "package.json").write_text(bad)
            self.assertEqual(_manifest_json_check(str(self.project))["failed"],["package.json"])

    def test_cycle_is_finite(self):
        self.store.create_plan("p")
        run = self.store.run_cycle("p","worker",max_steps=2)
        self.assertEqual(run["executed_steps"],2)
        self.assertFalse(run["plan"]["all_tasks_succeeded"])
        run = self.store.run_cycle("p","worker",max_steps=10)
        self.assertEqual(run["executed_steps"],3)
        self.assertTrue(run["plan"]["all_tasks_succeeded"])

    def test_cycle_does_not_spend_attempt_if_wall_budget_too_small(self):
        self.make(task_spec("a","repository-analyst",timeout_seconds=30))
        r=self.store.run_cycle("p","worker",max_steps=20,wall_seconds=5)
        self.assertEqual(r["executed_steps"],0)
        self.assertEqual(self.statuses()["a"]["attempts"],0)
        with self.assertRaises(ValueError):
            self.store.run_cycle("p","worker",max_steps=21)

    def test_workspace_path_and_db_identity(self):
        (self.project / 'escape').symlink_to(self.project.parent,target_is_directory=True)
        for path in ('..','escape',str(self.project.parent)):
            with self.assertRaises(ValueError):
                self.store.create_plan('p',path)
        with self.assertRaises(ValueError):
            PlanStore(self.db,self.project.parent,max_parallelism=2)
        os.chmod(self.db,0o644)
        with self.assertRaises(ValueError):
            PlanStore(self.db,self.project,max_parallelism=2)

    def test_no_manifest_is_not_a_pass(self):
        (self.project / 'package.json').unlink()
        self.make(task_spec('a','test-engineer'))
        self.assertEqual(self.store.run_once('p','test'),'failed')
        self.assertEqual(self.statuses()['a']['error'],'CHECK_INCOMPLETE')


if __name__ == '__main__':
    unittest.main()
