from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('vehicle', '0003_alter_vehicle_vehicle_related_name'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='vehicle',
            name='imei',
            field=models.CharField(blank=True, db_index=True, max_length=64, null=True),
        ),
        migrations.AddField(
            model_name='vehicle',
            name='traccar_device_id',
            field=models.BigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='vehicle',
            name='traccar_last_update',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='vehicletracking',
            name='ignition',
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='vehicletracking',
            name='motion',
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='vehicletracking',
            name='raw_payload',
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name='vehicletracking',
            name='source',
            field=models.CharField(choices=[('manual', 'Manual'), ('traccar', 'Traccar')], default='manual', max_length=16),
        ),
        migrations.CreateModel(
            name='TraccarConfig',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('api_url', models.URLField(blank=True)),
                ('username', models.CharField(blank=True, max_length=120)),
                ('password', models.CharField(blank=True, max_length=255)),
                ('is_active', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='vehicle_traccarconfig_updated', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Traccar configuration',
                'verbose_name_plural': 'Traccar configuration',
                'ordering': ['id'],
            },
        ),
    ]
