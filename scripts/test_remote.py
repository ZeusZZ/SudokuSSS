"""Exercise SSH transport with a fake client and real shell commands in temporary folders."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SITE = Path(__file__).resolve().parents[1]

SSH = r'''#!/usr/bin/env python3
import json, os, pathlib, subprocess, sys
a = sys.argv[1:]
root = pathlib.Path(os.environ['FAKE_SSH'])
with (root/'calls').open('a') as out:
    out.write(json.dumps(a) + '\n')
if '-G' in a:
    print('kexalgorithms mlkem768x25519-sha256,other')
    sys.exit(0)
if '-V' in a:
    sys.exit(0)
if '-S' not in a:
    assert 'sshd -T' in a[-1] and 'restart' not in a[-1] and 'reload' not in a[-1]
    sys.exit(0)
sock = pathlib.Path(a[a.index('-S')+1])
if '-fN' in a:
    assert (sock.parent.stat().st_mode & 0o777) == 0o700
    if os.getenv('FAIL') == 'login':
        sys.exit(255)
    sock.touch()
    sys.exit(0)
if '-O' in a:
    assert a[-2] in ('exit', 'check')
    sys.exit(0 if sock.exists() else 1)
assert sock.exists() and 'BatchMode=yes' in a and 'ProxyCommand=false' in a
if '-T' in a:
    if os.getenv('FAIL') == 'upload':
        sys.exit(17)
    # Run upload using a real local temporary directory; only the mock lives here.
    sys.exit(subprocess.run(['bash','-c',a[-1]]).returncode)
assert '-t' in a
# Substitute commands on the mock host; never invoke sudo or deployment Python.
mock = """
sha256sum() { shasum -a 256 "$@"; }
id() { echo 0; }
python3() { printf '%s\\n' "$@" > "$FAKE_SSH/args"; cat site.run > "$FAKE_SSH/package"; cat > "$FAKE_SSH/input"; return ${REMOTE_STATUS:-0}; }
"""
script = a[-1]
if os.getenv('FAIL') == 'checksum':
    script = script.replace('echo ', 'echo x', 1)
sys.exit(subprocess.run(['bash','-c',mock + script]).returncode)
'''


class RemoteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        ssh = self.root / 'ssh'
        ssh.write_text(SSH)
        ssh.chmod(0o700)
        self.env = dict(os.environ, PATH=str(self.root) + ':' + os.environ['PATH'],
                        FAKE_SSH=str(self.root))
        self.package = self.root / 'payload space'
        self.package.write_bytes(bytes(range(256)) * 1024)

    def invoke(self, script, *args, **env):
        return subprocess.run(['bash', 'scripts/' + script + '.sh', 'user@alias', *args],
                              cwd=SITE, input=b'interactive input', capture_output=True,
                              env=dict(self.env, **env), timeout=30)

    def assert_closed(self):
        calls = [json.loads(line) for line in (self.root/'calls').read_text().splitlines()]
        self.assertEqual(sum('-fN' in c for c in calls), 1)
        self.assertEqual(calls[-1][-2], 'exit')
        sockets = {c[c.index('-S') + 1] for c in calls}
        self.assertEqual(len(sockets), 1)
        self.assertFalse(Path(sockets.pop()).parent.exists())
        self.assertNotIn('WarnWeakCrypto', str(calls))
        for call in calls:
            if '-t' in call:
                remote = Path(call[-1].split("'")[1])
                self.assertFalse(remote.exists())

    def test_payload_and_interactive_input(self):
        result = self.invoke('remote', self.package, '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root/'package').read_bytes(), self.package.read_bytes())
        self.assertEqual((self.root/'input').read_bytes(), b'interactive input')
        self.assert_closed()

    def test_entrypoints(self):
        for script, args in (('docstore', ['--restore-local', 'b'*24]),
                             ('family-schedule', ['--create-parent']),
                             ('publish', ['--dry-run']),
                             ('rollback', ['20261225-120000-abc', '--dry-run'])):
            with self.subTest(script=script):
                (self.root/'calls').unlink(missing_ok=True)
                result = self.invoke(script, *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                expected = (['--rollback'] if script == 'rollback' else []) + args
                self.assertEqual((self.root/'args').read_text().splitlines(),
                                 ['-I', 'site.run'] + expected)
                self.assert_closed()

    def test_login_upload_and_integrity_failures(self):
        for reason in ('login', 'upload', 'checksum'):
            with self.subTest(reason=reason):
                (self.root/'calls').unlink(missing_ok=True)
                result = self.invoke('remote', self.package, FAIL=reason)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.root/'args').exists())
                self.assert_closed()

    def test_remote_failure_propagates(self):
        result = self.invoke('remote', self.package, REMOTE_STATUS='27')
        self.assertEqual(result.returncode, 27, result.stderr)
        self.assert_closed()

    def test_bad_args_rejected_before_login(self):
        result = self.invoke('remote', self.package, 'a;exit')
        self.assertEqual(result.returncode, 2)
        self.assertFalse((self.root/'calls').exists())

    def test_config_check(self):
        result = self.invoke('check-ssh')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b'mlkem768x25519-sha256', result.stdout)
