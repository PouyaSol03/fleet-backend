from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('missions', '0003_missionrequest'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='mission',
            name='dropoff_points',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name='mission',
            name='passengers',
            field=models.ManyToManyField(blank=True, related_name='assigned_missions', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='mission',
            name='pickup_points',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name='missionrequest',
            name='dropoff_points',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name='missionrequest',
            name='passengers',
            field=models.ManyToManyField(blank=True, related_name='mission_request_passengers', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='missionrequest',
            name='pickup_points',
            field=models.JSONField(blank=True, default=list),
        ),
    ]
