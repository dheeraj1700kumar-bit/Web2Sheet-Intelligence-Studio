import contextlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from api import create_app
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import install_studio

class FriendReleaseTests(unittest.TestCase):
    def test_fresh_db_and_reinstall_keeps_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            db=install_studio.create_or_reuse_local_database(root)
            self.assertEqual(db,root/'data'/'research.sqlite')
            with contextlib.closing(sqlite3.connect(db)) as c:
                self.assertEqual(c.execute('SELECT COUNT(*) FROM observations').fetchone()[0],0)
                c.execute('CREATE TABLE sentinel (value TEXT)')
                c.execute("INSERT INTO sentinel VALUES ('existing research')")
                c.commit()
            self.assertEqual(install_studio.create_or_reuse_local_database(root),db)
            with contextlib.closing(sqlite3.connect(db)) as c:
                self.assertEqual(c.execute('SELECT value FROM sentinel').fetchone()[0],'existing research')
    def test_incompatible_db_not_replaced(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);db=root/'data'/'research.sqlite';db.parent.mkdir()
            with contextlib.closing(sqlite3.connect(db)) as c:
                c.execute('CREATE TABLE other (value TEXT)');c.commit()
            with self.assertRaises(ValueError):
                install_studio.create_or_reuse_local_database(root)
            with contextlib.closing(sqlite3.connect(db)) as c:
                self.assertIsNotNone(c.execute("SELECT name FROM sqlite_master WHERE name='other'").fetchone())
    def test_assets_routes(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);db=install_studio.create_or_reuse_local_database(root)
            app=create_app(db,root/'data'/'backend',api_key='synthetic-test-key')
            with TestClient(app,base_url='http://127.0.0.1:8787') as client:
                html=client.get('/')
                self.assertIn('/favicon.ico',html.text)
                self.assertIn('/branding/web2sheet-logo.svg',html.text)
                self.assertEqual(client.get('/favicon.ico').status_code,200)
                self.assertTrue(client.get('/favicon.ico').content.startswith(b'\x00\x00\x01\x00'))
                self.assertIn('image/svg+xml',client.get('/branding/web2sheet-logo.svg').headers['content-type'])
                self.assertIn('image/png',client.get('/branding/web2sheet-icon-512.png').headers['content-type'])
                self.assertNotEqual(client.get('/branding/private.key').status_code,200)
if __name__=='__main__':unittest.main()
