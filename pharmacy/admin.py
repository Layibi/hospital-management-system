from django.contrib import admin

from pharmacy.models import Category, Manufacturer, Supplier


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
