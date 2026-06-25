from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("web", "0012_maintenanceattachment"),
    ]

    operations = [
        migrations.AddField(
            model_name="maintenancenote",
            name="staff",
            field=models.CharField(blank=True, default="", max_length=200),
        ),
    ]
