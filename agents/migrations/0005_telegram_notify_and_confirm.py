from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("agents", "0004_agentjob_parent_job"),
    ]

    operations = [
        migrations.AddField(
            model_name="agentjob",
            name="notified_at",
            field=models.DateTimeField(blank=True, db_index=True, null=True),
        ),
        migrations.AddField(
            model_name="agentjob",
            name="telegram_chat_id",
            field=models.BigIntegerField(blank=True, db_index=True, null=True),
        ),
        migrations.AlterField(
            model_name="agentjob",
            name="created_by",
            field=models.CharField(db_index=True, default="cli", max_length=64),
        ),
        migrations.AlterField(
            model_name="agentjob",
            name="status",
            field=models.CharField(
                choices=[
                    ("PENDING", "Pending"),
                    ("PENDING_CONFIRM", "Pending confirm"),
                    ("RUNNING", "Running"),
                    ("PLANNED", "Planned"),
                    ("SUCCEEDED", "Succeeded"),
                    ("FAILED", "Failed"),
                    ("CANCELLED", "Cancelled"),
                ],
                db_index=True,
                default="PENDING",
                max_length=16,
            ),
        ),
    ]
