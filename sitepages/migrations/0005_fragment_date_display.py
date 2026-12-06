from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sitepages", "0004_schema_align_post_and_related"),
    ]

    operations = [
        migrations.AddField(
            model_name="fragment",
            name="date_display",
            field=models.CharField(
                blank=True,
                help_text="Human-facing date label shown with the fragment image.",
                max_length=64,
            ),
        ),
    ]
