"""Offline tests. No provider, user session or tailnet required."""
from datetime import datetime, timezone
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

mac = runpy.run_path(str(Path(__file__).parents[1] / 'dot_local/bin/executable_brontes-mac'))
run = mac['cycle'].__globals__
STOP = mac['Stop']
HOST = 'brontes-mac-123456abcdef'
AGENT = mac['URL'] + '/bc-' + '01234567-0000-0000-0000-0123456789ab'


class Rotation(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target = Path(tmp.name) / 'mac.json'
        self.old = dict(node='old', user='lume', url=AGENT, due=150)
        self.cfg = dict(current=self.old, env='pickforge-mac')
        target.write_text(json.dumps(self.old))
        self.panel = Mock()
        self.panel.current.return_value = AGENT[:-1] + 'c'
        self.panel.sid, self.panel.page = 'session', 10
        self.panel.send.side_effect = lambda snap, prompt, before: before()
        self.peer = dict(ID='old', Online=False)
        self.peers = [self.peer]
        self.testtime = Mock()
        self.testtime.time.return_value = 10000
        self.testtime.monotonic.side_effect = [0, 300]
        overrides = dict(CLIENT=Path(tmp.name) / "oauth", STATE=Path(tmp.name) / 'state', DEFAULT=target,
                         peer_list=lambda: self.peers, Panel=Mock(return_value=self.panel),
                         time=self.testtime, lab=Mock(), secrets=Mock(token_hex=lambda n: HOST[-12:]))
        patches = patch.dict(run, overrides)
        patches.start()
        self.addCleanup(patches.stop)

    def restart(self):
        self.cfg = json.loads(run['STATE'].read_text())

    def start(self):
        run['cycle'](self.cfg)
        self.restart()
        self.peers.append(dict(ID='new', HostName=HOST, Online=True,
                               Created=datetime.fromtimestamp(10002, timezone.utc).isoformat()))
        self.panel.wait.return_value = f'\npickforge-mac\nBRONTES_READY {HOST} new\n'
        run['lab'].return_value = dict(ok=True, sdk='27', runtimes=['27'], devices=[1])

    def test_expired_old_node_does_not_block_replacement(self):
        self.peers.clear()
        self.start()
        self.assertIn("old", self.cfg["pending"]["baseline"])
        self.panel.send.assert_called_once()

    def test_tailscale_online_before_ssh(self):
        self.peer['Online'] = True
        self.testtime.monotonic.side_effect = [0, 2]
        run['lab'].side_effect = [STOP("SSH unavailable"), dict(ok=True, runtimes=["27"])]
        self.assertTrue(run["wake"](self.cfg)["ok"])
        run["Panel"].assert_not_called()

    def test_uncertain_creation_never_replays(self):
        def lost(snap, message, reserve):
            reserve()
            raise STOP('connection lost')
        self.panel.send.side_effect = lost
        with self.assertRaises(STOP):
            run['cycle'](self.cfg)
        self.restart()
        with self.assertRaises(STOP):
            run['cycle'](self.cfg)
        self.panel.send.assert_called_once()
        for bad in (AGENT, AGENT + '/foo', AGENT.replace('cursor.com', 'cursor.com.invalid')):
            with self.assertRaises(STOP):
                run['bind'](self.cfg, bad)

    def test_do_not_select_unconfirmed_peer_or_broken_xcode(self):
        self.start()
        self.panel.wait.return_value = 'BRONTES_READY wrong'
        with self.assertRaises(STOP):
            run['cycle'](self.cfg)
        run['lab'].assert_not_called()
        self.panel.wait.return_value = f'\npickforge-mac\nBRONTES_READY {HOST} new\n'
        run['lab'].return_value = dict(ok=True, runtimes=[])
        with self.assertRaises(STOP):
            run['cycle'](self.cfg)
        self.assertEqual([c.args[1] for c in run['lab'].call_args_list], ['doctor'])
        self.assertEqual(self.cfg['current'], self.old)
        self.panel.send.assert_called_once()

    def test_reconcile_crash_during_switch(self):
        self.start()
        def invoke(*args):
            if args[1] == 'use':
                run['DEFAULT'].write_text(json.dumps(dict(node='new', user='lume')))
                raise STOP('lost receipt')
            return dict(ok=True, sdk='27', runtimes=['27'], devices=[1])
        run['lab'].side_effect = invoke
        with self.assertRaises(STOP):
            run['cycle'](self.cfg)
        self.restart()
        run['cycle'](self.cfg)
        self.restart()
        self.assertEqual(self.cfg['current']['node'], 'new')
        self.assertEqual(self.cfg['previous'], self.old)
        self.assertEqual(self.cfg['current']['due'], 10000 + 604800)
        self.assertNotIn('pending', self.cfg)
        self.panel.send.assert_called_once()
        self.assertEqual(sum(c.args[1] == 'use' for c in run['lab'].call_args_list), 1)

    def test_online_and_wake_throttle(self):
        self.peer['Online'] = True
        self.old['due'] = 20000
        run['lab'].return_value = dict(ok=True, runtimes=['27'])
        run['wake'](self.cfg)
        run['Panel'].assert_not_called()
        self.peer['Online'] = False
        self.panel.composer.return_value = 'region "Chat transcript"\npickforge-mac\n'
        self.testtime.monotonic.side_effect = [0, 300, 0, 300]
        for _ in range(2):
            with self.assertRaises(STOP):
                run['wake'](self.cfg)
            self.restart()
        self.panel.send.assert_called_once()

    def wake_on(self, *pages, recheck=None):
        """Wake through a real Panel whose snapshots come from pages. The last one repeats."""
        self.old['due'], self.old['sent'] = 20000, 0
        clock = iter(range(0, 100000, 5))
        self.testtime.monotonic.side_effect = lambda: next(clock)
        panel = object.__new__(mac['Panel'])
        left = list(pages)
        panel.open = Mock()
        panel.snapshot = Mock(side_effect=lambda: left.pop(0) if len(left) > 1 else left[0])
        panel.send = Mock(side_effect=lambda snap, prompt, before: before())
        with patch.dict(run, Panel=Mock(return_value=panel)), self.assertRaises(STOP) as stop:
            run['wake'](self.cfg, recheck)
        return panel, str(stop.exception)

    def test_wake_waits_for_a_page_that_is_still_loading(self):
        shell = 'button "Automations"\ntextbox "Prompt"\n'
        chat = shell + 'region "Chat transcript"\n'
        full = chat + 'pickforge-mac\n'
        for recheck in (None, Mock()):
            first = [] if recheck is None else [full, full]  # Only the second check meets a cold page.
            panel, _ = self.wake_on(*first, shell, shell, chat, full, recheck=recheck)
            panel.send.assert_called_once()
            self.assertEqual(panel.send.call_args.args[0], full)

    def test_wake_needs_the_whole_chat_in_one_snapshot_before_one_deadline(self):
        shell = 'button "Automations"\ntextbox "Prompt"\n'
        chat = shell + 'region "Chat transcript"\n'
        full = chat + 'pickforge-mac\n'
        panel, _ = self.wake_on(shell, shell, chat, shell + 'pickforge-mac\n', full)  # The transcript flickers.
        panel.send.assert_called_once()
        self.assertEqual(panel.send.call_args.args[0], full)
        panel, message = self.wake_on(shell, shell, shell, shell, chat)  # The label never comes.
        panel.send.assert_not_called()
        self.assertEqual(message, 'O ambiente do chat mudou.')
        self.assertEqual(panel.snapshot.call_count, 5)  # Two for the composer and one 12 s wait.

    def test_wake_never_prompts_a_different_environment(self):
        shell = 'button "Automations"\ntextbox "Prompt"\n'
        full = shell + 'region "Chat transcript"\npickforge-mac\n'
        others = (shell, shell + 'pickforge-mac\n', full.replace('pickforge-mac', 'other-mac'),
                  full.replace('pickforge-mac', 'pickforge-mac-2'))
        for other in others:
            for first, recheck in (([], None), ([full, full], Mock())):
                with self.subTest(other=other, recheck=bool(recheck)):
                    panel, message = self.wake_on(*first, other, recheck=recheck)
                    panel.send.assert_not_called()
                    self.assertEqual(message, 'O ambiente do chat mudou.')

    def test_current_main_failure_once_even_after_lost_receipt(self):
        self.old['due'] = 20000
        sha = 'a' * 40
        repo = {'full_name': run['REPO']}
        event = dict(id=8, run_attempt=1, path='.github/workflows/ci.yml', repository=repo,
                     head_repository=repo, status='completed', conclusion='failure',
                     event='push', head_branch='main', head_sha=sha, workflow_id=run['WORKFLOW'],
                     updated_at='1970-01-01T02:46:41+00:00')
        result = dict(workflow_runs=[event])
        self.panel.composer.return_value = 'region "Chat transcript"\npickforge-mac\n'
        def github(url):
            return {'object': {'sha': sha}} if url.startswith('git/') else result
        with patch.dict(run, github=github):
            for patchdata in (dict(conclusion='success'), dict(status='queued'), dict(conclusion='cancelled'),
                              dict(updated_at='1970-01-01T00:00:00Z')):
                with patch.dict(event, patchdata):
                    run['check_ci'](self.cfg)
            for field in ('head_branch', 'head_sha', 'event', 'workflow_id', 'repository', 'path'):
                with patch.dict(event, {field: {'full_name': 'fork'}}), self.assertRaises(STOP):
                    run['check_ci'](self.cfg)
            run['Panel'].assert_not_called()
            with patch.dict(run, latest_failure=Mock(side_effect=[[8, 1], None])), self.assertRaises(STOP):
                run['check_ci'](self.cfg)
            self.panel.send.assert_not_called()
            with self.assertRaises(STOP):
                run['check_ci'](self.cfg)
            self.restart()
            run['check_ci'](self.cfg)
            self.panel.send.assert_called_once()
            event['run_attempt'] = 2
            self.assertEqual(run['latest_failure'](10000), [8, 2])

    def test_refuse_broad_client_and_reusable_key(self):
        with patch.dict(run, ts_api=Mock()) as ctx:
            for scope in ('all', 'auth_keys oauth_keys:read', '', 'auth_keys:read'):
                ctx['ts_api'].return_value = dict(scope=scope, access_token='mock')
                with self.assertRaises(STOP):
                    run['access_token']('test-id\ntskey-client-fake')
            ctx['ts_api'].return_value = dict(scope='auth_keys', access_token='mock')
            self.assertEqual(run['access_token']('test-id\ntskey-client-fake'), 'mock')
            self.assertIn('tags=tag%3Abrontes-mac', ctx['ts_api'].call_args.args[1])
        created = dict(reusable=True, ephemeral=False, preauthorized=True, tags=[run['TAG']])
        reply = dict(created='2026-01-01T00:00:00Z', expires='2026-01-01T00:10:00Z',
                     key='tskey-auth-fake', capabilities=dict(devices=dict(create=created)))
        run['CLIENT'].touch()
        with patch.dict(run, seal=Mock(), ts_api=Mock(return_value=reply), credentials=Mock(),
                        access_token=Mock()), self.assertRaises(STOP):
            run['issue']('mock', Mock())

    def test_enrollment_recipient_and_one_shot(self):
        run['CLIENT'].touch()
        with patch.dict(run, credentials=Mock(), access_token=Mock()):
            run['cycle'](self.cfg)
        self.testtime.time.return_value += 300
        marker = f'BRONTES_ENROLL {HOST} age1' + 'q' * 58
        def snap(line, idle=True):
            self.panel.composer.return_value = f'region "Chat transcript"\npickforge-mac\n{line}\n'
            if idle:
                self.panel.composer.return_value += 'button "Start voice chat"'
        def deliver(dest, reserve):
            reserve()
            return 'ciphertext'
        with patch.dict(run, issue=Mock(side_effect=deliver)):
            snap(marker, False)
            run['cycle'](self.cfg)
            for invalid in (marker + '\n' + marker[:-1] + 'r', marker + ' trailing', marker.replace(HOST, 'other')):
                snap(invalid)
                try:
                    run['cycle'](self.cfg)
                except STOP:
                    pass
                run['issue'].assert_not_called()
            snap(marker + "\n" + marker)
            with patch.dict(run, issue=Mock(side_effect=STOP('preflight failed'))), self.assertRaises(STOP):
                run['cycle'](self.cfg)
            self.restart()
            self.assertNotIn('issued', self.cfg['pending'])
            self.panel.send.side_effect = STOP('receipt lost')
            with self.assertRaises(STOP):
                run['cycle'](self.cfg)
            self.restart()
            run['cycle'](self.cfg)
            run['issue'].assert_called_once()
            self.assertNotIn('ciphertext', run['STATE'].read_text())
            self.assertNotIn(marker, run['STATE'].read_text())


if __name__ == '__main__':
    unittest.main()
