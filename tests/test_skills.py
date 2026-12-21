import unittest

from artscope.skills_loader import discover_skills


class TestSkills(unittest.TestCase):
    def test_discovers_bundled_skills(self):
        skills = discover_skills()
        names = {s.name for s in skills}
        self.assertIn("market-watch", names)
        self.assertIn("valuation-brief", names)
        self.assertIn("provenance-audit", names)
        self.assertIn("art-history-note", names)
        self.assertIn("curator-discovery", names)

    def test_frontmatter_description_parsed(self):
        skills = {s.name: s for s in discover_skills()}
        s = skills["market-watch"]
        self.assertTrue(len(s.description) > 20)


if __name__ == "__main__":
    unittest.main()
