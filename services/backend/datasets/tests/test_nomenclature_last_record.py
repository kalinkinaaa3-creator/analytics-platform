from unittest.mock import patch

from django.test import TestCase

from datasets.models import Nomenclature
from datasets.services.external_api import nomenclature_api_loader as loader


class NomenclatureReloadTests(TestCase):
    @patch("sales_calculator.refresh.source_updated")
    @patch.object(loader, "fetch_nomenclature_api_rows")
    def test_last_normalized_code_replaces_whole_row(self, fetch, updated):
        fetch.return_value = [
            {"nom_code": "0012", "nom": "First", "production_location": "Azov"},
            {"nom_code": "13", "nom": "Other", "production_location": "Moscow"},
            {"nom_code": "12", "nom": "Last", "production_location": ""},
        ]
        for _ in range(2):
            result = loader.load_nomenclature_from_api()
            self.assertEqual((result["received"], result["saved"]), (3, 2))
            self.assertEqual(list(Nomenclature.objects.order_by("nom_code").values_list(
                "nom_code", "nom", "production_location"
            )), [(12, "Last", ""), (13, "Other", "Moscow")])
