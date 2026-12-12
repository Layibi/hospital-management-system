from django.db import migrations, models


def enable_payment_access_for_admins(apps, schema_editor):
    User = apps.get_model('users', 'User')
    User.objects.filter(role='ADMIN').update(can_receive_payment=True)


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0013_user_can_view_finances'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='can_receive_payment',
            field=models.BooleanField(
                default=False,
                help_text='Allow this user to confirm payments and access the payment queue.',
            ),
        ),
        migrations.RunPython(enable_payment_access_for_admins, migrations.RunPython.noop),
    ]
