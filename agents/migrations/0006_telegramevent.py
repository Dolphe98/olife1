import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("agents", "0005_telegram_notify_and_confirm"),
    ]

    operations = [
        migrations.CreateModel(
            name="TelegramEvent",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("telegram_user_id", models.BigIntegerField(db_index=True)),
                (
                    "telegram_username",
                    models.CharField(blank=True, max_length=64, null=True),
                ),
                ("command", models.TextField()),
                (
                    "job_uuid",
                    models.UUIDField(blank=True, db_index=True, null=True),
                ),
                ("reply_summary", models.TextField(blank=True, default="")),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("RECEIVED", "Received"),
                            ("HANDLED", "Handled"),
                            ("REJECTED_AUTH", "Rejected auth"),
                            ("REJECTED_RATE", "Rejected rate"),
                            ("ERROR", "Error"),
                        ],
                        db_index=True,
                        default="RECEIVED",
                        max_length=16,
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
    ]
