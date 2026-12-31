import json, unittest
from tests import test_s4_vetor as v


class TestAvaliarSemGasto(v.TestEndToEnd):
    def caso_C15_AC16_17_indexar_e_avaliar_nao_criam_gasto_e_pontuam_so_o_split_dev(self):
        """C15: `indexar` + `avaliar --split dev` with fake key and fake embedder write no `gasto.jsonl` and score only dev"""
        self.preparar()
        self.assertEqual(self.run_lab("indexar", "--chunk", "pagina", "--busca", "vetor")[0], 0)
        rc, _, err = self.run_lab("avaliar", "--split", "dev", "--busca", "vetor", "--chunk", "pagina")
        self.assertEqual(rc, 0, err)
        self.assertEqual(list(self.base.rglob("gasto.jsonl")), [])
        d = json.loads((self.ev / "s4-dev.json").read_text(encoding="utf-8"))
        self.assertIn("pagina|vetor", json.dumps(d))

    def caso_C16_AC17_sem_final(self):
        """C16: `avaliar --split dev` never writes a final report"""
        self.preparar()
        self.run_lab("indexar", "--chunk", "pagina", "--busca", "vetor")
        self.run_lab("avaliar", "--split", "dev", "--busca", "vetor", "--chunk", "pagina")
        self.assertEqual([p.name for p in self.ev.glob("*final*")], [])


# inheriting TestEndToEnd would rerun its tests; the loader only wants C15/C16
for _n in [n for n in dir(TestAvaliarSemGasto) if n.startswith("test_T")]:
    setattr(TestAvaliarSemGasto, _n, None)

if __name__ == "__main__":
    unittest.main()
