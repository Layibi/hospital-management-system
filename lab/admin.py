from django.contrib import admin

from .models import LabOrder, LabOrderItem, LabResult, LabTestCatalog


@admin.register(LabTestCatalog)
class LabTestCatalogAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'category', 'price', 'sample_type')
    list_filter = ('category', 'sample_type')
    search_fields = ('name', 'code')


class LabOrderItemInline(admin.TabularInline):
    model = LabOrderItem
    extra = 0


@admin.register(LabOrder)
class LabOrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'patient', 'appointment', 'ordered_by', 'status', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('patient__first_name', 'patient__last_name', 'patient__patient_id')
    inlines = [LabOrderItemInline]


@admin.register(LabResult)
class LabResultAdmin(admin.ModelAdmin):
    list_display = ('lab_order_item', 'abnormal_flag', 'verified_by', 'verified_at')
    list_filter = ('abnormal_flag',)
