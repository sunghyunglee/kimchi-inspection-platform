from django.db import models


class AIModel(models.Model):
    """
    AI 모델
    """

    model_key = models.CharField("모델키", max_length=50, unique=True)
    model_name = models.CharField("모델명", max_length=100)
    model_version = models.CharField("모델버전", max_length=30)
    weight_path = models.CharField("가중치경로", max_length=255)
    is_active = models.BooleanField("사용여부", default=False)
    created_at = models.DateTimeField("생성일시", auto_now_add=True)
    updated_at = models.DateTimeField("수정일시", auto_now=True)

    class Meta:
        db_table = "ai_model"
        constraints = [
            # CK-04
            models.UniqueConstraint(
                fields=["is_active"],
                condition=models.Q(is_active=True),
                name="uq_ai_model_active",
            ),
        ]

    def __str__(self):
        return self.model_key
