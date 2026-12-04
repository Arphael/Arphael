import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import generate
import publish

ROOT = Path(__file__).resolve().parents[1]


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "profile.json").read_text())
        self.data = json.loads((ROOT / "data/public-snapshot.json").read_text())

    def stage(self, path):
        return generate.generate(self.config, self.data, path, live_assets=path / "absent")

    def test_valid_themes_and_mobile_svg(self):
        with tempfile.TemporaryDirectory() as temp:
            files = self.stage(Path(temp))
            for name, svg in files.items():
                if name.endswith(".svg"):
                    self.assertEqual(ET.fromstring(svg).tag, publish.NS + "svg")
            self.assertIn("terminal-mobile-dark.svg", files["README.md"])
            self.assertIn("activity-mobile-dark.svg", files["README.md"])

    def test_personal_text_is_escaped_and_not_svg_markup(self):
        self.config["bio"] = '<script>alert("&")</script>'
        with tempfile.TemporaryDirectory() as temp:
            files = self.stage(Path(temp))
            svg = files["assets/terminal-dark.svg"]
            self.assertNotIn("<script>", svg)
            self.assertIn("&lt;script&gt;", svg)
            publish.safe_svg(svg)

    def test_empty_links_are_omitted_and_javascript_rejected(self):
        self.config["links"] = {"Website": "EDITAR", "Empty": ""}
        self.assertEqual(generate.contacts(self.config), [])
        self.config["links"] = {"Website": "javascript:alert(1)"}
        with self.assertRaises(ValueError):
            generate.contacts(self.config)
        self.config["links"] = {"Website": "https://example.com", "Correo": "mailto:me@example.com"}
        self.assertEqual(len(generate.contacts(self.config)), 2)

    def test_one_through_four_projects_and_no_empty_slots(self):
        for count in range(1, 5):
            self.config["projects"] = [{"repo": f"Arphael/Test{i}", "description": "Prueba & <texto>"} for i in range(count)]
            self.data["projects"] = [dict(self.data["projects"][0], full_name=p["repo"], name=p["repo"].split('/')[1]) for p in self.config["projects"]]
            with tempfile.TemporaryDirectory() as temp:
                files = self.stage(Path(temp))
                self.assertEqual(sum(name.startswith("assets/project-") for name in files), count * 4)
                self.assertNotIn(f"project-{count+1}-", files["README.md"])
        self.config["projects"] *= 2
        with self.assertRaises(ValueError):
            generate.validate_config(self.config)

    def test_identical_input_is_byte_identical_and_publish_is_noop(self):
        with tempfile.TemporaryDirectory() as temp:
            stage, dest = Path(temp) / "stage", Path(temp) / "dest"
            first = self.stage(stage)
            self.assertGreater(publish.publish(stage, dest, self.config), 0)
            second = self.stage(stage)
            self.assertEqual(first, second)
            self.assertEqual(publish.publish(stage, dest, self.config), 0)

    def test_incomplete_calendar_never_changes_existing_assets(self):
        with tempfile.TemporaryDirectory() as temp:
            stage, dest = Path(temp) / "stage", Path(temp) / "dest"
            self.stage(stage)
            publish.publish(stage, dest, self.config)
            before = {str(p.relative_to(dest)): p.read_bytes() for p in dest.rglob("*") if p.is_file()}
            (stage / "assets/project-1-dark.svg").unlink()
            with self.assertRaises(ValueError):
                publish.publish(stage, dest, self.config, require_calendar=True)
            after = {str(p.relative_to(dest)): p.read_bytes() for p in dest.rglob("*") if p.is_file()}
            self.assertEqual(before, after)

    def test_real_calendar_required_by_workflow(self):
        with tempfile.TemporaryDirectory() as temp:
            stage = Path(temp) / "stage"
            self.stage(stage)
            with self.assertRaises(ValueError):
                publish.publish(stage, Path(temp) / "dest", self.config, require_calendar=True)
            self.assertFalse((Path(temp) / "dest").exists())

    def test_failed_fetch_does_not_create_staging(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "stage"
            with patch.object(sys, "argv", ["generate.py", "--output", str(output)]), patch.object(generate, "api", side_effect=OSError("network unavailable")):
                with self.assertRaises(OSError):
                    generate.main()
            self.assertFalse(output.exists())

    def test_untrusted_svg_rejected(self):
        for payload in ['<script/>', '<image href="https://example.com/x"/>', '<rect onclick="evil()"/>']:
            with self.assertRaises(ValueError):
                publish.safe_svg(f'<svg xmlns="http://www.w3.org/2000/svg">{payload}</svg>')

    def test_language_colors_and_translation_stay_consistent(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg"><rect fill="#123456" class="stroke-bg"/><path class="stroke-bg" style="fill: #123456;"/><text>other</text></svg>'
        result = publish.normalize(svg, "dark")
        self.assertNotIn("#123456", result)
        self.assertIn("#BEF264", result)
        self.assertIn("other", result)

    def test_confirmed_identity_contact_and_public_project_only(self):
        with tempfile.TemporaryDirectory() as temp:
            files = self.stage(Path(temp))
            for theme in generate.THEMES:
                for variant in ("", "mobile-"):
                    self.assertIn("Alejandro Reyes | Arphael", files[f"assets/terminal-{variant}{theme}.svg"])
            self.assertFalse(any(name.startswith("assets/case-") for name in files))
            readme = files["README.md"]
            self.assertIn('href="mailto:githubalejandro@gmail.com"', readme)
            self.assertIn(generate.profile_body(self.config), readme)
            self.assertIn("Hands-on experience", readme)
            self.assertIn("CRUD features", readme)
            self.assertIn("Arphael/AtelieRoot", readme)
            self.assertNotIn("Private project", readme)
            self.assertNotIn("EDITAR", readme)

    def test_case_text_is_escaped_and_removed_cases_are_cleaned(self):
        self.config["case_studies"] = [{"name": "Test", "status": "Test", "summary": '<script>private & test</script>', "stack": [], "highlights": [], "outcome": "Test"}]
        with tempfile.TemporaryDirectory() as temp:
            stage, dest = Path(temp) / "stage", Path(temp) / "dest"
            files = self.stage(stage)
            self.assertIn("&lt;script&gt;", files["assets/case-1-dark.svg"])
            publish.publish(stage, dest, self.config)
            self.config["case_studies"] = []
            self.stage(stage)
            publish.publish(stage, dest, self.config)
            self.assertFalse((dest / "assets/case-1-dark.svg").exists())

    def test_snapshot_identity_must_match(self):
        self.data["user"]["login"] = "SomeoneElse"
        with tempfile.TemporaryDirectory() as temp, self.assertRaises(ValueError):
            self.stage(Path(temp))

    def test_translate_legacy_placeholders_and_preserve_real_activity(self):
        with tempfile.TemporaryDirectory() as temp:
            stage, live = Path(temp) / "stage", Path(temp) / "live"
            live.mkdir()
            for theme in generate.THEMES:
                for variant in ("", "mobile-"):
                    (live / f"activity-{variant}{theme}.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>Primera sincronizacion pendiente</text></svg>')
            files = generate.generate(self.config, self.data, stage, live_assets=live)
            for name, content in files.items():
                if name.startswith("assets/activity"):
                    self.assertIn("First sync pending", content)
                    self.assertNotIn("Primera", content)
            real = '<svg xmlns="http://www.w3.org/2000/svg"><text>42 contributions</text></svg>'
            (live / "activity-dark.svg").write_text(real)
            files = generate.generate(self.config, self.data, stage, live_assets=live)
            self.assertEqual(files["assets/activity-dark.svg"], real)


if __name__ == "__main__":
    unittest.main()
