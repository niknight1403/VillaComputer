import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
try:
    from worker import public_repository_import as importer, repository_checkout as checkout
except ImportError:
    import public_repository_import as importer
    import repository_checkout as checkout

class PublicImportTest(unittest.TestCase):
    def test_exact_allowlist_and_opt_in_before_network(self):
        repo,pin=next(iter(importer.APPROVED.items()))
        with patch.object(checkout,'_trusted_git') as trusted:
            with patch.dict(os.environ,{'VC_PUBLIC_IMPORT_ENABLE':'0'}):
                self.assertEqual(importer.import_pinned(repo,pin)['reason'],'BLOCKED_OPT_IN')
            with patch.dict(os.environ,{'VC_PUBLIC_IMPORT_ENABLE':'1'}):
                for name,oid in [('other/repo',pin),(repo,'main'),(repo,'0'*40),(repo+'?evil',pin)]:
                    self.assertEqual(importer.import_pinned(name,oid)['reason'],'PIN_NOT_AUTHORIZED')
            trusted.assert_not_called()

    def test_fixed_https_command_and_environment(self):
        repo,pin=next(iter(importer.APPROVED.items()))
        cmd=importer._fetch_command('/usr/bin/git','/tmp/fixture',repo,pin)
        self.assertEqual(cmd[-2:],['https://github.com/niknight1403/VillaComputer.git',pin])
        for item in ('http.followRedirects=false','http.sslVerify=true','credential.helper=','--no-recurse-submodules','--depth=1'):
            self.assertIn(item,cmd)
        env=importer._environment('/usr/lib/git-core')
        self.assertEqual(env['GIT_ALLOW_PROTOCOL'],'https')
        self.assertNotIn('HTTPS_PROXY',env)
        self.assertNotIn('GITHUB_TOKEN',env)

    def test_limits_and_literal_route_path(self):
        self.assertEqual(checkout._parts('app/icons/[size]/route.tsx',source_tree=True),['app','icons','[size]','route.tsx'])
        for path in ('../evil','app/[../evil]','app/[size]foo','app/.git','app/[a.b]'):
            with self.assertRaises(checkout.CheckoutError): checkout._parts(path,source_tree=True)
        with self.assertRaises(checkout.CheckoutError): checkout._parts('[size]')
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp,'file')
            path.write_bytes(b'1234')
            with patch.object(importer,'MAX_FILE',3):
                with self.assertRaisesRegex(checkout.CheckoutError,'DISK_LIMIT'): importer._measure(temp)
            path.unlink()
            path.symlink_to('/etc/passwd')
            with self.assertRaisesRegex(checkout.CheckoutError,'UNSAFE_DOWNLOAD_LAYOUT'): importer._measure(temp)

    @unittest.skipUnless(os.environ.get('VC_TEST_PUBLIC_IMPORT')=='1','mandatory only in authorized native import gate')
    def test_real_approved_pinned_public_import(self):
        repo,pin=next(iter(importer.APPROVED.items()))
        with patch.dict(os.environ,{'VC_PUBLIC_IMPORT_ENABLE':'1'}):
            result=importer.import_pinned(repo,pin)
        self.assertEqual(result['status'],'OK',result)
        self.assertEqual(result['commit'],pin)
        self.assertEqual(result['tree'],'f2d23206b0eefdb5637fdfe03f358025267ebc96')
        self.assertEqual(result['files'],220)
        self.assertFalse(result['remote_mutation'])
        self.assertFalse(result['source_executed'])
