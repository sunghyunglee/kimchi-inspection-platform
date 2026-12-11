from django.db import migrations, models


class Migration(migrations.Migration):
    """
    A-3 1/3: 요청 행에 사진 경로·촬영 시각·시작 시각 칸 추가
    이미 있는 행 때문에 먼저 빈 칸 허용으로 추가 → 0005 채우기 → 0006 NOT NULL
    """

    dependencies = [
        ("inspections", "0003_result_tables"),
    ]

    operations = [
        migrations.AddField(
            model_name="inspectionjob",
            name="frame_ref",
            field=models.CharField(
                max_length=255, null=True, verbose_name="프레임경로"
            ),
        ),
        migrations.AddField(
            model_name="inspectionjob",
            name="captured_at",
            field=models.DateTimeField(null=True, verbose_name="촬영일시"),
        ),
        migrations.AddField(
            model_name="inspectionjob",
            name="started_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="시작일시"),
        ),
    ]
