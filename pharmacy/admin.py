from django.contrib import admin

from pharmacy.models import Category, Manufacturer, PrescriptionLine, Supplier


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'type', 'updated_at')
    list_filter = ('type',)
    search_fields = ('name', 'description')


@admin.register(Manufacturer)
class ManufacturerAdmin(admin.ModelAdmin):
    list_display = ('name', 'country', 'is_active', 'updated_at')
    list_filter = ('country', 'is_active')
    search_fields = ('name', 'country')


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ('name', 'country', 'phone', 'is_active')
    list_filter = ('country', 'is_active')
    search_fields = ('name', 'contact_person', 'email', 'phone')


@admin.register(PrescriptionLine)
class PrescriptionLineAdmin(admin.ModelAdmin):
    list_display = (
        'medication_name', 'patient', 'doctor', 'is_from_inventory',
        'is_custom', 'is_unavailable_form', 'created_at',
    )
    list_filter = ('is_from_inventory', 'is_custom', 'is_unavailable_form', 'created_at')
    search_fields = ('medication_name', 'patient__first_name', 'patient__last_name')
