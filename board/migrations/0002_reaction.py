import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("board", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Reaction",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("heart", "Heart"), ("hug", "Hug"), ("hear", "I hear you")], max_length=10)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("rant", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="reactions", to="board.rant")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="reactions", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name="reaction",
            constraint=models.UniqueConstraint(fields=("rant", "user"), name="one_reaction_per_user_per_rant"),
        ),
    ]
