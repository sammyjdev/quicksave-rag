"""Entry door: the security policy, the contributing page, the README links to both, and the Dependabot file with only
the actions of the workflows."""
import re, unittest
from tests.test_docs import RAIZ, LINK, _ler

T1 = """# Security policy

This is a small showcase kept by one person, and only the current `main` is looked at. There is no promised time for an answer and no reward. What the lab does and does not hold is in [threat-model.md](threat-model.md).

## How to report

On the page of this repository, open the "Security and quality" tab and click "Report a vulnerability". The report is private. If the button is not there, open an issue that only asks for a private channel, with no detail of the problem. Please do not put the problem, a key or personal data in a public issue.
"""

T2 = """# Contributing

This repository is a showcase of how one person decides and records results. Pull requests are not accepted: the code and the numbers are tied to dated records.

Found a wrong number, a broken link or an unclear sentence? Open an issue with the file and the line. There is no promised time for an answer. For a vulnerability, follow [SECURITY.md](SECURITY.md) instead.
"""

T3 = """version: 2
updates:
  - package-ecosystem: "github-actions"
    directory: "/"
    schedule:
      interval: "monthly"
    open-pull-requests-limit: 1
"""

TELEFONE = re.compile(r"\+?\d[\d ().-]{6,}\d")
PRAZO = re.compile(r"(?i)\b\d+\s*(?:business\s+|working\s+)?(?:days?|hours?|h|dias?|horas?)\b")


def problemas_porta(texto):
    """A page of the entry door: no "@" (e-mail or handle), no phone number and no number of days or hours."""
    p = []
    if "@" in texto:
        p.append("@")
    if TELEFONE.search(texto):
        p.append("telefone")
    if PRAZO.search(texto):
        p.append("prazo")
    return p


class TestPortaDeEntrada(unittest.TestCase):
    def test_AJ_c7_textos_t1_t2_e_readme(self):
        """Criterion 7: SECURITY.md and CONTRIBUTING.md hold T1 and T2 word for word, and the README links to both"""
        self.assertEqual(_ler("SECURITY.md"), T1)
        self.assertEqual(_ler("CONTRIBUTING.md"), T2)
        alvos = LINK.findall(_ler("README.md"))
        for alvo in ("SECURITY.md", "CONTRIBUTING.md"):
            self.assertIn(alvo, alvos)

    def test_AJ08_sem_contato_nem_prazo(self):
        """T-AJ-08: an "@", a phone number or a number of days or hours in either page is caught; the 2 pages have none"""
        for nome in ("SECURITY.md", "CONTRIBUTING.md"):
            with self.subTest(nome=nome):
                self.assertEqual(problemas_porta(_ler(nome)), [])
        self.assertEqual(problemas_porta(T1), [])
        self.assertEqual(problemas_porta(T1 + "Write to someone@example.invalid.\n"), ["@"])
        self.assertEqual(problemas_porta(T1 + "Call +1 555 010 0199.\n"), ["telefone"])
        self.assertEqual(problemas_porta(T2.replace("no promised time", "an answer within 7 days")), ["prazo"])
        self.assertEqual(problemas_porta(T2 + "Expect a reply in 48 hours.\n"), ["prazo"])

    def test_AJ09_dependabot_so_actions(self):
        """T-AJ-09: the Dependabot file is T3: 1 ecosystem, github-actions, monthly, at most 1 open pull request and 0 pip entries"""
        t = _ler(".github/dependabot.yml")
        self.assertEqual(t, T3)
        self.assertEqual(re.findall(r"package-ecosystem:\s*\"?([\w-]+)\"?", t), ["github-actions"])
        self.assertNotIn("pip", t)


if __name__ == "__main__":
    unittest.main()
