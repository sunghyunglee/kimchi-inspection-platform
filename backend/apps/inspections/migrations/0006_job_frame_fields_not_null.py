from django.db import migrations, models


class Migration(migrations.Migration):
    """
    A-3 3/3: 사진 경로·촬영 시각 NOT NULL, CK-07에 started_at 조건 2개
    """

    dependencies = [
        ("inspections", "0005_fill_job_frame_fields"),
    ]

    operations = [
        migrations.AlterField(
            model_name="inspectionjob",
            name="frame_ref",
            field=models.CharField(max_length=255, verbose_name="프레임경로"),
        ),
        migrations.AlterField(
            model_name="inspectionjob",
            name="captured_at",
            field=models.DateTimeField(verbose_name="촬영일시"),
        ),
        migrations.RemoveConstraint(
            model_name="inspectionjob",
            name="ck_inspection_job_status",
        ),
        migrations.AddConstraint(
            model_name="inspectionjob",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("status__in", ["PENDING", "RUNNING", "SUCCESS", "FAILED"]),
                    ("retry_count__range", (0, 3)),
                    models.Q(
                        models.Q(("status", "PENDING"), _negated=True),
                        ("started_at__isnull", True),
                        _connector="OR",
                    ),
                    models.Q(
                        models.Q(("status__in", ["RUNNING", "SUCCESS"]), _negated=True),
                        ("started_at__isnull", False),
                        _connector="OR",
                    ),
                ),
                name="ck_inspection_job_status",
            ),
        ),
    ]
