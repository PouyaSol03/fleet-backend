from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0004_accessgroup_customuser_access_group'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='customuser',
            name='role',
        ),
    ]
