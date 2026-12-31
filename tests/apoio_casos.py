"""Runs the checks of one behaviour test.

Each check is a `caso_*` method of a class in tests/ (discovery does not collect them on their own).
A behaviour test lists its checks as "module:Class.caso_name" and calls `rodar`, which runs each one
on its own, reports its failure inside a subTest named after it, and ends with a skip if any check
skipped, so a skipped barrier is still visible to the CI summary (EXIGE_SANDBOX=1 turns it red).
"""
import importlib
import unittest


def rodar(teste, casos):
    pulos = []
    for alvo in casos:
        modulo, resto = alvo.split(":")
        classe, metodo = resto.split(".")
        with teste.subTest(caso=alvo):
            Classe = getattr(importlib.import_module("tests." + modulo), classe)
            resultado = unittest.TestResult()
            Classe(metodo).run(resultado)
            teste.assertEqual(resultado.testsRun, 1, alvo)
            for _, rastro in resultado.failures + resultado.errors:
                teste.fail(f"{alvo}\n{rastro}")
            pulos += [f"{alvo}: {motivo}" for _, motivo in resultado.skipped]
    if pulos:
        teste.skipTest("; ".join(pulos))
