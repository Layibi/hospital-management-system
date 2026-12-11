from django.db import migrations, models
import django.db.models.deletion


def copy_manufacturer_names(apps, schema_editor):
    database = schema_editor.connection.alias
    MedicineItem = apps.get_model('pharmacy', 'MedicineItem')
    Manufacturer = apps.get_model('pharmacy', 'Manufacturer')

    for medicine in MedicineItem.objects.using(database).exclude(
        manufacturer_name__isnull=True
    ).exclude(manufacturer_name='').iterator():
        manufacturer, _ = Manufacturer.objects.using(database).get_or_create(
            name=medicine.manufacturer_name,
        )
        MedicineItem.objects.using(database).filter(pk=medicine.pk).update(
            manufacturer_id=manufacturer.pk,
        )


def restore_manufacturer_names(apps, schema_editor):
    database = schema_editor.connection.alias
    MedicineItem = apps.get_model('pharmacy', 'MedicineItem')

    for medicine in MedicineItem.objects.using(database).select_related(
        'manufacturer'
    ).iterator():
        if medicine.manufacturer_id:
            MedicineItem.objects.using(database).filter(pk=medicine.pk).update(
                manufacturer_name=medicine.manufacturer.name,
            )


class Migration(migrations.Migration):

    dependencies = [
        ('pharmacy', '0004_remove_drugrequest_sale'),
    ]

    operations = [
        migrations.CreateModel(
            name='Manufacturer',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=150, unique=True)),
                ('country', models.CharField(blank=True, max_length=100)),
                ('website', models.URLField(blank=True)),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'ordering': ['name'],
            },
        ),
        migrations.RenameField(
            model_name='medicineitem',
            old_name='manufacturer',
            new_name='manufacturer_name',
        ),
        migrations.AddField(
            model_name='medicineitem',
            name='manufacturer',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='medicines',
                to='pharmacy.manufacturer',
            ),
        ),
        migrations.RunPython(copy_manufacturer_names, restore_manufacturer_names),
        migrations.RemoveField(
            model_name='medicineitem',
            name='manufacturer_name',
        ),
    ]
