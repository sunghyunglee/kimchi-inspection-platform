from django.db import IntegrityError, transaction
from django.test import TestCase

from .models import AIModel


class AIModelConstraintTest(TestCase):
    def test_two_active_models_rejected(self):
        # CK-04
        AIModel.objects.create(
            model_key="model-a",
            model_name="YOLO 이물 검출",
            model_version="v1.0",
            weight_path="weights/a.pt",
            is_active=True,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            AIModel.objects.create(
                model_key="model-b",
                model_name="YOLO 이물 검출",
                model_version="v1.1",
                weight_path="weights/b.pt",
                is_active=True,
            )
