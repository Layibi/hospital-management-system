"""
Hospital-wide analytics for the admin dashboard.

Aggregates metrics across all apps. Imports app models lazily inside the
function to avoid import-time circular dependencies.
"""
from datetime import date, timedelta
from decimal import Decimal


def hospital_analytics():
    from django.db.models import Sum, F
    from django.utils import timezone

    from core.constants import FLOOR_DEPARTMENT_MAP
    from users.models import User
    from patient.models import Patient, PatientAdmission, Bed, AdmissionRequest, MedicalRecord
    from appointment.models import Appointment, DoctorLeaveRequest
    from pharmacy.models import MedicineItem, InventoryItem, Sale, DrugRequest
    from website.models import ContactInquiry, AppointmentInquiry

    today = timezone.now().date()
    month_ago = timezone.now() - timedelta(days=30)

    # --- Staff ---------------------------------------------------------
    staff_by_role = [
        {'role': label, 'count': User.objects.filter(role=value).count()}
        for value, label in User.ROLE_CHOICES
    ]
    total_staff = User.objects.count()

    # --- Patients & care ----------------------------------------------
    patients_total = Patient.objects.count()
    patients_new_30d = Patient.objects.filter(registration_date__gte=month_ago).count()
    medical_records_total = MedicalRecord.objects.count()

    # --- Appointments --------------------------------------------------
    appts = Appointment.objects
    appointments_by_status = [
        {'status': label, 'count': appts.filter(status=value).count()}
        for value, label in Appointment.STATUS_CHOICES
    ]
    appointments = {
        'total': appts.count(),
        'today': appts.filter(date=today).count(),
        'upcoming': appts.filter(date__gte=today,
                                 status__in=[Appointment.SCHEDULED, Appointment.CONFIRMED]).count(),
        'by_status': appointments_by_status,
    }

    # --- Beds & admissions --------------------------------------------
    beds_total = Bed.objects.count()
    beds_occupied = Bed.objects.filter(is_occupied=True).count()
    occupancy_rate = round(beds_occupied / beds_total * 100) if beds_total else 0
    floor_occupancy = []
    for floor in range(1, 7):
        beds_f = Bed.objects.filter(room__floor=floor)
        total = beds_f.count()
        occ = beds_f.filter(is_occupied=True).count()
        floor_occupancy.append({
            'floor': floor,
            'department': FLOOR_DEPARTMENT_MAP.get(floor, '').replace('_', ' ').title(),
            'total': total,
            'occupied': occ,
            'available': total - occ,
            'rate': round(occ / total * 100) if total else 0,
        })
    admissions = {
        'active': PatientAdmission.objects.filter(discharge_date__isnull=True).count(),
        'beds_total': beds_total,
        'beds_occupied': beds_occupied,
        'beds_available': beds_total - beds_occupied,
        'occupancy_rate': occupancy_rate,
        'requests_pending': AdmissionRequest.objects.filter(status=AdmissionRequest.PENDING).count(),
        'by_floor': floor_occupancy,
    }

    # --- Pharmacy & inventory -----------------------------------------
    pharmacy = {
        'medicines_total': MedicineItem.objects.filter(is_active=True).count(),
        'low_stock': MedicineItem.objects.filter(is_active=True,
                                                 stock_quantity__lte=F('reorder_level')).count(),
        'expired': MedicineItem.objects.filter(is_active=True, expiry_date__lte=today).count(),
        'inventory_total': InventoryItem.objects.filter(is_active=True).count(),
        'inventory_low_stock': InventoryItem.objects.filter(is_active=True,
                                                            stock_quantity__lte=F('reorder_level')).count(),
        'sales_count': Sale.objects.count(),
        'revenue_total': Sale.objects.aggregate(t=Sum('total'))['t'] or 0,
        'revenue_30d': Sale.objects.filter(sale_date__gte=month_ago).aggregate(t=Sum('total'))['t'] or 0,
        'drug_requests_pending': DrugRequest.objects.filter(status=DrugRequest.PENDING).count(),
        'drug_requests_dispensed': DrugRequest.objects.filter(status=DrugRequest.DISPENSED).count(),
    }

    # --- Front desk / website -----------------------------------------
    front_desk = {
        'contact_inquiries_pending': ContactInquiry.objects.filter(status='PENDING').count(),
        'appointment_inquiries_pending': AppointmentInquiry.objects.filter(status='PENDING').count(),
        'leave_requests_pending': DoctorLeaveRequest.objects.filter(status=DoctorLeaveRequest.PENDING).count(),
    }

    # --- Recent activity ----------------------------------------------
    recent_admissions = (PatientAdmission.objects
                         .select_related('patient', 'bed', 'bed__room')
                         .order_by('-admission_date')[:5])
    recent_sales = Sale.objects.select_related('patient').order_by('-sale_date')[:5]

    return {
        'total_staff': total_staff,
        'staff_by_role': staff_by_role,
        'patients_total': patients_total,
        'patients_new_30d': patients_new_30d,
        'medical_records_total': medical_records_total,
        'appointments': appointments,
        'admissions': admissions,
        'pharmacy': pharmacy,
        'front_desk': front_desk,
        'recent_admissions': recent_admissions,
        'recent_sales': recent_sales,
        'finance': financial_analytics(),
    }


def financial_analytics(days=30):
    """Return recorded billing, pharmacy collection, and restock figures."""
    from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum
    from django.utils import timezone

    from billing.models import Bill, BillItem, Payment
    from pharmacy.models import Purchase, Sale, SaleItem

    today = timezone.localdate()
    period_start = financial_period_start(today, days)
    zero = Decimal('0')

    def total(queryset, field):
        return queryset.aggregate(value=Sum(field))['value'] or zero

    paid_sales = Sale.objects.filter(payment_status__iexact='paid')
    recent_payments = Payment.objects.filter(
        payment_date__date__gte=period_start,
        payment_date__date__lte=today,
    )
    recent_paid_sales = paid_sales.filter(
        sale_date__date__gte=period_start,
        sale_date__date__lte=today,
    )
    billable = Bill.objects.exclude(status=Bill.CANCELLED)
    recent_bills = billable.filter(bill_date__gte=period_start, bill_date__lte=today)
    bill_net_amount = ExpressionWrapper(
        F('total_amount') - F('discount'),
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )
    bill_balance = ExpressionWrapper(
        F('total_amount') - F('discount') - F('paid_amount') - F('insurance_coverage_amount'),
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )

    payment_method_labels = {
        Bill.CASH: 'Cash',
        Bill.CARD: 'Card',
        Bill.BANK_TRANSFER: 'Bank transfer',
        Bill.INSURANCE: 'Insurance / corporate',
        Bill.MOBILE_PAYMENT: 'Mobile money',
        Sale.MOBILE_PAYMENT: 'Mobile money',
    }


def financial_period_start(today, days):
    if days == 365:
        month_index = today.year * 12 + today.month - 1 - 11
        return date(month_index // 12, month_index % 12 + 1, 1)
    return today - timedelta(days=days - 1)


def financial_chart_data(days=30):
    """Build paired income and procurement series grouped for the selected period."""
    from django.db.models import Sum
    from django.db.models.functions import TruncDate
    from django.utils import timezone

    from billing.models import Payment
    from pharmacy.models import Purchase, Sale

    today = timezone.localdate()
    period_start = financial_period_start(today, days)

    def daily_totals(queryset, date_field, amount_field):
        return {
            row['day']: float(row['amount'] or 0)
            for row in queryset.annotate(day=TruncDate(date_field))
            .values('day')
            .annotate(amount=Sum(amount_field))
        }

    billing_income = daily_totals(
        Payment.objects.filter(
            payment_date__date__gte=period_start,
            payment_date__date__lte=today,
        ),
        'payment_date',
        'amount',
    )
    pharmacy_income = daily_totals(
        Sale.objects.filter(
            payment_status__iexact='paid',
            sale_date__date__gte=period_start,
            sale_date__date__lte=today,
        ),
        'sale_date',
        'total',
    )
    purchases = {
        row['purchase_date']: float(row['amount'] or 0)
        for row in Purchase.objects.filter(
            status=Purchase.RECEIVED,
            purchase_date__gte=period_start,
            purchase_date__lte=today,
        ).values('purchase_date').annotate(amount=Sum('total_amount'))
    }

    income_by_day = {}
    for source in (billing_income, pharmacy_income):
        for day, amount in source.items():
            income_by_day[day] = income_by_day.get(day, 0) + amount

    if days == 365:
        buckets = []
        year, month = period_start.year, period_start.month
        for _ in range(12):
            bucket_start = date(year, month, 1)
            if month == 12:
                next_month = date(year + 1, 1, 1)
            else:
                next_month = date(year, month + 1, 1)
            bucket_end = min(today, next_month - timedelta(days=1))
            buckets.append((bucket_start, bucket_end, bucket_start.strftime('%b')))
            year, month = next_month.year, next_month.month
    else:
        step = 1 if days <= 30 else (7 if days == 90 else 30)
        buckets = []
        offset = 0
        while offset < days:
            bucket_start = period_start + timedelta(days=offset)
            bucket_end = min(today, bucket_start + timedelta(days=step - 1))
            if days == 7:
                label = bucket_start.strftime('%a %d')
            else:
                label = bucket_start.strftime('%d %b')
            buckets.append((bucket_start, bucket_end, label))
            offset += step

    return [
        {
            'label': label,
            'income': sum(
                amount for day, amount in income_by_day.items()
                if bucket_start <= day <= bucket_end
            ),
            'expense': sum(
                amount for day, amount in purchases.items()
                if bucket_start <= day <= bucket_end
            ),
        }
        for bucket_start, bucket_end, label in buckets
    ]
    method_totals = {
        label: zero
        for label in ('Cash', 'Mobile money', 'Card', 'Bank transfer', 'Insurance / corporate')
    }
    for row in recent_payments.values('payment_method').annotate(amount=Sum('amount')):
        label = payment_method_labels.get(row['payment_method'], 'Other')
        method_totals[label] = method_totals.get(label, zero) + row['amount']
    for row in recent_paid_sales.values('payment_method').annotate(amount=Sum('total')):
        label = payment_method_labels.get(row['payment_method'], 'Other')
        method_totals[label] = method_totals.get(label, zero) + row['amount']

    billing_collections_today = total(
        Payment.objects.filter(payment_date__date=today), 'amount',
    )
    pharmacy_collections_today = total(
        paid_sales.filter(sale_date__date=today), 'total',
    )
    billing_collections_30d = total(recent_payments, 'amount')
    pharmacy_collections_30d = total(recent_paid_sales, 'total')
    billing_collections_all = total(Payment.objects.all(), 'amount')
    pharmacy_collections_all = total(paid_sales, 'total')

    pending_bills = billable.filter(status__in=[Bill.PENDING, Bill.PARTIALLY_PAID])
    unpaid_bill_balance = pending_bills.annotate(balance=bill_balance).aggregate(
        value=Sum('balance'),
    )['value'] or zero
    unpaid_pharmacy_sales = Sale.objects.filter(
        payment_status__in=['Pending', 'Unpaid', 'Partially Paid'],
    )

    received_purchases = Purchase.objects.filter(status=Purchase.RECEIVED)
    recent_received_purchases = received_purchases.filter(
        purchase_date__gte=period_start,
        purchase_date__lte=today,
    )

    bill_discounts = total(recent_bills, 'discount')
    sale_discounts = total(
        Sale.objects.filter(
            sale_date__date__gte=period_start,
            sale_date__date__lte=today,
            discount__gt=0,
        ),
        'discount',
    )
    sale_item_discounts = total(
        SaleItem.objects.filter(
            sale__sale_date__date__gte=period_start,
            sale__sale_date__date__lte=today,
        ),
        'discount',
    )
    sale_discounts += sale_item_discounts
    recent_discount_items = []
    for bill in Bill.objects.filter(
        bill_date__gte=period_start,
        bill_date__lte=today,
        discount__gt=0,
    ).exclude(
        status=Bill.CANCELLED,
    ).select_related('patient').order_by('-bill_date')[:5]:
        recent_discount_items.append({
            'reference': bill.bill_number,
            'patient': bill.patient.full_name,
            'amount': bill.discount,
            'date': bill.bill_date,
            'source': 'Bill discount',
        })
    for sale in Sale.objects.filter(
        sale_date__date__gte=period_start,
        sale_date__date__lte=today,
    ).annotate(item_discounts=Sum('items__discount')).filter(
        Q(discount__gt=0) | Q(item_discounts__gt=0),
    ).select_related('patient').order_by('-sale_date')[:5]:
        recent_discount_items.append({
            'reference': sale.invoice_number or 'Pharmacy sale',
            'patient': sale.patient.full_name if sale.patient else 'Walk-in',
            'amount': sale.discount + (sale.item_discounts or zero),
            'date': sale.sale_date,
            'source': 'Pharmacy discount',
        })
    recent_discount_items.sort(key=lambda item: item['date'].isoformat(), reverse=True)

    transactions = []
    for payment in recent_payments.select_related('bill', 'bill__patient').order_by('-payment_date')[:5]:
        transactions.append({
            'category': 'income',
            'date': payment.payment_date,
            'kind': 'Bill payment',
            'reference': payment.receipt_number,
            'patient': payment.bill.patient.full_name,
            'method': payment.get_payment_method_display(),
            'amount': payment.amount,
        })
    for sale in recent_paid_sales.select_related('patient').order_by('-sale_date')[:5]:
        transactions.append({
            'category': 'income',
            'date': sale.sale_date,
            'kind': 'Pharmacy sale',
            'reference': sale.invoice_number or 'Sale',
            'patient': sale.patient.full_name if sale.patient else 'Walk-in',
            'method': sale.get_payment_method_display(),
            'status': sale.payment_status,
            'amount': sale.total,
        })
    for purchase in recent_received_purchases.select_related('supplier').order_by('-purchase_date')[:5]:
        transactions.append({
            'category': 'expense',
            'date': purchase.purchase_date,
            'kind': 'Received restock',
            'reference': purchase.invoice_number or 'Purchase',
            'patient': purchase.supplier.name,
            'method': purchase.payment_status,
            'amount': purchase.total_amount,
        })
    transactions.sort(key=lambda item: item['date'].isoformat(), reverse=True)

    item_type_labels = dict(BillItem.ITEM_TYPE_CHOICES)
    billed_by_service = [
        {
            'label': item_type_labels.get(row['item_type'], row['item_type']),
            'amount': row['amount'] or zero,
        }
        for row in BillItem.objects.filter(
            bill__bill_date__gte=period_start,
            bill__bill_date__lte=today,
        ).exclude(
            bill__status=Bill.CANCELLED,
        ).values('item_type').annotate(amount=Sum('total_price')).order_by('item_type')
    ]

    period_billing_collections = total(recent_payments, 'amount')
    period_pharmacy_collections = total(recent_paid_sales, 'total')
    period_restocks = total(recent_received_purchases, 'total_amount')
    period_paid_restocks = total(
        recent_received_purchases.filter(payment_status__iexact='paid'),
        'total_amount',
    )
    return {
        'period_days': days,
        'period_start': period_start,
        'period_end': today,
        'collections_today': billing_collections_today + pharmacy_collections_today,
        'collections_30d': period_billing_collections + period_pharmacy_collections,
        'collections_period': period_billing_collections + period_pharmacy_collections,
        'collections_all': billing_collections_all + pharmacy_collections_all,
        'billing_collections_30d': period_billing_collections,
        'pharmacy_collections_30d': period_pharmacy_collections,
        'billing_collections_period': period_billing_collections,
        'pharmacy_collections_period': period_pharmacy_collections,
        'billed_today': billable.filter(bill_date=today).aggregate(value=Sum(bill_net_amount))['value'] or zero,
        'billed_30d': recent_bills.aggregate(value=Sum(bill_net_amount))['value'] or zero,
        'unpaid_balances': unpaid_bill_balance + total(unpaid_pharmacy_sales, 'total'),
        'restock_received_30d': period_restocks,
        'restock_received_period': period_restocks,
        'restock_paid_period': period_paid_restocks,
        'restock_unpaid_period': total(
            recent_received_purchases.filter(payment_status__iexact='unpaid'),
            'total_amount',
        ),
        'restock_unpaid': total(received_purchases.filter(payment_status__iexact='unpaid'), 'total_amount'),
        'discounts_30d': bill_discounts + sale_discounts,
        'payment_methods': [
            {'label': label, 'amount': amount}
            for label, amount in method_totals.items()
        ],
        'billed_by_service': billed_by_service,
        'recent_transactions': transactions[:10],
        'income_transactions': [item for item in transactions if item['category'] == 'income'][:10],
        'expense_transactions': [item for item in transactions if item['category'] == 'expense'][:10],
        'recent_discounts': recent_discount_items[:8],
        'shift_tracking_available': False,
        'refund_tracking_available': False,
    }
