from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class LabTestCatalog(models.Model):
    CATEGORY_CHOICES = [
        ('HEMATOLOGY', 'Hematology'),
        ('PARASITOLOGY', 'Parasitology'),
        ('BIOCHEMISTRY', 'Biochemistry'),
        ('URINALYSIS', 'Urinalysis'),
        ('MICROBIOLOGY', 'Microbiology'),
        ('SEROLOGY', 'Serology'),
        ('OTHER', 'Other'),
    ]
    SAMPLE_TYPE_CHOICES = [
        ('BLOOD', 'Blood'),
        ('URINE', 'Urine'),
        ('STOOL', 'Stool'),
        ('SWAB', 'Swab'),
    ]

    name = models.CharField(max_length=150)
    code = models.CharField(max_length=30, unique=True)
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    sample_type = models.CharField(max_length=20, choices=SAMPLE_TYPE_CHOICES)
    reference_range = models.TextField(blank=True)
    unit = models.CharField(max_length=50, blank=True)

    class Meta:
        ordering = ['category', 'name']

    def __str__(self):
        return f'{self.name} ({self.code})'


class LabOrder(models.Model):
    PENDING_PAYMENT = 'PENDING_PAYMENT'
    PAID = 'PAID'
    SAMPLE_COLLECTED = 'SAMPLE_COLLECTED'
    IN_PROGRESS = 'IN_PROGRESS'
    COMPLETED = 'COMPLETED'
    CANCELLED = 'CANCELLED'
    STATUS_CHOICES = [
        (PENDING_PAYMENT, 'Pending Payment'),
        (PAID, 'Paid'),
        (SAMPLE_COLLECTED, 'Sample Collected'),
        (IN_PROGRESS, 'In Progress'),
        (COMPLETED, 'Completed'),
        (CANCELLED, 'Cancelled'),
    ]

    patient = models.ForeignKey('patient.Patient', on_delete=models.PROTECT, related_name='lab_orders')
    appointment = models.ForeignKey(
        'appointment.Appointment', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='lab_orders',
    )
    admission = models.ForeignKey(
        'patient.PatientAdmission', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='lab_orders',
    )
    ordered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='lab_orders_placed',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING_PAYMENT)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    doctor_reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reviewed_lab_orders',
    )
    doctor_reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Lab order #{self.pk} - {self.patient}'


class LabOrderItem(models.Model):
    lab_order = models.ForeignKey(LabOrder, on_delete=models.CASCADE, related_name='items')
    test = models.ForeignKey(LabTestCatalog, on_delete=models.PROTECT, related_name='order_items')
    price_at_order = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])

    class Meta:
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['lab_order', 'test'], name='unique_lab_test_per_order'),
        ]

    def __str__(self):
        return f'{self.test.name} - order #{self.lab_order_id}'


class LabResult(models.Model):
    NORMAL = 'NORMAL'
    HIGH = 'HIGH'
    LOW = 'LOW'
    POSITIVE = 'POSITIVE'
    NEGATIVE = 'NEGATIVE'
    ABNORMAL_FLAG_CHOICES = [
        (NORMAL, 'Normal'),
        (HIGH, 'High'),
        (LOW, 'Low'),
        (POSITIVE, 'Positive'),
        (NEGATIVE, 'Negative'),
    ]

    lab_order_item = models.OneToOneField(
        LabOrderItem, on_delete=models.CASCADE, related_name='result',
    )
    result_value = models.TextField()
    abnormal_flag = models.CharField(max_length=10, choices=ABNORMAL_FLAG_CHOICES, default=NORMAL)
    technician_notes = models.TextField(blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='verified_lab_results',
    )
    verified_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['verified_at']

    def __str__(self):
        return f'Result for {self.lab_order_item}'
