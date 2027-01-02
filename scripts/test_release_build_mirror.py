"""Check build-only source selection without downloading any packages."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / 'frontend'


class BuildMirrorTests(unittest.TestCase):
    def test_compose_passes_one_build_only_option(self):
        for name in ('docker-compose.yml', 'docker-compose.traefik.yml'):
            services = yaml.safe_load((ROOT / name).read_text())['services']
            for key in ('backend', 'frontend'):
                build = services[key]['build']
                self.assertEqual(build['args']['BOX_BUILD_MIRROR'], '${BOX_BUILD_MIRROR-official}')
                self.assertNotIn('BOX_BUILD_MIRROR', str(services[key].get('environment')))
                dockerfile = (ROOT / build['context'] / 'Dockerfile').read_text()
                self.assertIn('ARG BOX_BUILD_MIRROR=official\n', dockerfile)
                self.assertNotIn('ENV BOX_BUILD_MIRROR', dockerfile)

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.lock = (FRONTEND / 'yarn.lock').read_text()
        (self.root / 'package.json').write_text((FRONTEND / 'package.json').read_text())
        yarn = self.root / 'yarn'
        yarn.write_text('#!/bin/sh\nset -eu\ncp yarn.lock "$OUT/installed"\nprintf "%s\\n" "$@" > "$OUT/args"\n')
        yarn.chmod(0o755)

    def install(self, mode, lock):
        env = dict(os.environ, OUT=str(self.root), PATH=f"{self.root}:{os.environ['PATH']}")
        env.pop('BOX_BUILD_MIRROR', None)
        if mode is not None:
            env['BOX_BUILD_MIRROR'] = mode
        original = self.root / 'yarn.lock'
        original.write_text(lock)
        result = subprocess.run(['node', FRONTEND / 'scripts/install-build-deps.mjs'],
                                cwd=self.root, env=env, text=True, capture_output=True)
        self.assertEqual(original.read_text(), lock)
        return result

    def test_frozen_install_changes_only_download_host(self):
        for mode, host in [(None, 'registry.npmjs.org'), ('cn', 'registry.npmmirror.com'),
                           ('official', 'registry.npmjs.org')]:
            result = self.install(mode, self.lock)
            self.assertEqual(result.returncode, 0, result.stderr)
            expected = re.sub(r'(?<=resolved "https://)[^/]+', host, self.lock)
            self.assertEqual((self.root / 'installed').read_text(), expected)
            args = (self.root / 'args').read_text().splitlines()
            self.assertIn('--frozen-lockfile', args)
            self.assertIn('--production=false', args)
            self.assertEqual(args[args.index('--registry') + 1], f'https://{host}')
            self.assertEqual(Path(args[args.index('--modules-folder') + 1]).resolve(), self.root.resolve() / 'node_modules')

    def test_reject_invalid_mode_or_source_before_yarn(self):
        for mode, lock in [('', self.lock), ('CN', self.lock), ('https://other.invalid', self.lock),
                           ('cn', self.lock.replace('https://', 'http://', 1)),
                           ('official', self.lock.replace('https://', 'https://other.invalid/', 1)),
                           ('cn', self.lock.replace('integrity sha512-', 'integrity sha1-', 1))]:
            self.assertNotEqual(self.install(mode, lock).returncode, 0)
            self.assertFalse((self.root / 'installed').exists())

    def test_reject_misplaced_integrity_with_unchanged_global_count(self):
        lines = self.lock.splitlines(keepends=True)
        positions = [i for i, line in enumerate(lines) if line.startswith('  integrity sha512-')]
        first, second = positions[:2]
        # Remove one entry's integrity and duplicate it within another entry.
        lines.insert(second + 1, lines[first])
        del lines[first]
        result = self.install('official', ''.join(lines))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('per yarn.lock package entry', result.stderr)
        self.assertFalse((self.root / 'installed').exists())
