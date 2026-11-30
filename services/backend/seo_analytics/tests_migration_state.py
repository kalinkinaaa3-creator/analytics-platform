import importlib
from pathlib import Path

from django.apps import apps
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.state import ProjectState
from django.test import SimpleTestCase


class MigrationStateTests(SimpleTestCase):
    def test_analytics_migrations_match_models(self):
        current = ProjectState.from_apps(apps)
        historical = current.clone()
        for key in list(historical.models):
            if key[0] in {"seo_analytics", "context_analytics"}:
                historical.remove_model(*key)
        for app in ("seo_analytics", "context_analytics"):
            folder = Path(importlib.import_module(app).__file__).parent / "migrations"
            for path in sorted(folder.glob("[0-9]*.py")):
                migration = importlib.import_module(f"{app}.migrations.{path.stem}").Migration(path.stem, app)
                historical = migration.mutate_state(historical)
        changes = MigrationAutodetector(historical, current)._detect_changes()
        self.assertEqual(changes, {})
