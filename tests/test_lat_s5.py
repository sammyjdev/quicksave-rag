"""Latency round: cache, measured separately. Fake sender, no network."""
import json, subprocess
from pathlib import Path
from tests.test_lat_s1 import BaseLat


class TestS5(BaseLat):
    def gravar(self, **d):
        self.evl.mkdir(parents=True, exist_ok=True)
        (self.evl / "dev-lat.json").write_text(json.dumps(d), encoding="utf-8")


    def caso_T147_AC20_cache_fora_do_git(self):
        """T-147: indices/ is git-ignored, so the cache stays outside git"""
        r = subprocess.run(["git", "check-ignore", "indices/cache-consulta/x.json"], cwd=Path(__file__).resolve().parent.parent, capture_output=True)
        self.assertEqual(r.returncode, 0)
