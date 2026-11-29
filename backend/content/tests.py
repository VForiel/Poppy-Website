from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase, override_settings

from .models import Project, Publication

SEED = Path(settings.CONTENT_SEED_DIR)


class ExportTests(TestCase):
    def test_project_matches_astro_entry(self):
        Project.objects.create(slug="lumos", locale="fr", title="LUMOS", description="Simulateur",
                               start_date="2026-10-16", tags="Simulation\nPhysique\n", body="Texte")
        entry = self.client.get("/api/content/projects/").json()[0]
        self.assertEqual(entry["id"], "lumosfr")
        self.assertEqual(entry["data"]["start-date"], "2026-10-16")
        self.assertEqual(entry["data"]["tags"], ["Simulation", "Physique"])
        # Champs vides absents (Astro refuse null pour un champ optionnel)
        self.assertNotIn("end-date", entry["data"])
        self.assertNotIn("url", entry["data"])
        self.assertEqual(entry["body"], "Texte")

    @override_settings(CONTENT_COLLECTIONS=["publications"])
    def test_publication_has_no_body(self):
        Publication.objects.create(slug="2025-witso", type="talk", venue="WITSO", date="2025-10")
        entry = self.client.get("/api/content/publications/").json()[0]
        self.assertEqual(entry, {"id": "2025-witso", "data": {"type": "talk", "venue": "WITSO", "date": "2025-10", "authors": []}, "body": None})

    @override_settings(CONTENT_COLLECTIONS=["projects"])
    def test_disabled_collection_is_404(self):
        self.assertEqual(self.client.get("/api/content/publications/").status_code, 404)

    def test_version_changes_with_content(self):
        before = self.client.get("/api/content/version/").content
        Project.objects.create(slug="x", locale="en", title="X", description="X")
        self.assertNotEqual(before, self.client.get("/api/content/version/").content)

    def test_admin_requires_login(self):
        self.assertEqual(self.client.get("/gestion/").status_code, 302)


class ImportTests(TestCase):
    def test_import_seed_twice_is_idempotent(self):
        if not SEED.is_dir():
            self.skipTest("pas de contenu de départ")
        call_command("import_content", verbosity=0)
        count = Project.objects.count()
        self.assertGreater(count, 0)
        call_command("import_content", verbosity=0)
        self.assertEqual(Project.objects.count(), count)
        call_command("import_content", "--if-empty", verbosity=0)
        self.assertEqual(Project.objects.count(), count)


class RebuildTests(TestCase):
    @override_settings(GITHUB_REPOSITORY="VForiel/Poppy-Website", GITHUB_DISPATCH_TOKEN="token")
    def test_save_requests_one_rebuild(self):
        with mock.patch("content.signals.dispatch_rebuild") as dispatch, \
                mock.patch("content.signals.threading.Thread") as thread:
            thread.side_effect = lambda target, daemon: mock.Mock(start=target)
            with self.captureOnCommitCallbacks(execute=True):
                Project.objects.create(slug="a", locale="fr", title="A", description="A")
                Project.objects.create(slug="b", locale="fr", title="B", description="B")
            self.assertEqual(dispatch.call_count, 1)
