import json
import logging
import smtplib

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from appointment.models import Appointment
from patient.models import Patient, PatientAdmission
from users.models import User

from .models import LabOrder, LabOrderItem, LabResult, LabTestCatalog

logger = logging.getLogger(__name__)


def _is_reception(user):
    return user.is_admin or user.is_receptionist


def _is_lab_staff(user):
    return user.is_admin or user.is_lab_technician


def _json_body(request):
    try:
        data = json.loads(request.body or '{}')
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _request_data(request):
    if request.content_type == 'application/json':
        return _json_body(request)
    return request.POST


def _catalog_value(data, field, optional=False, numeric=False):
    value = data.get(field, '')
    if optional and value is None:
        return ''
    if isinstance(value, str):
        return value.strip()
    if numeric and isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    expected = 'a number or text' if numeric else 'text'
    raise ValueError(f'{field.replace("_", " ").capitalize()} must be {expected}.')


def _create_catalog_test(data):
    test = LabTestCatalog(
        name=_catalog_value(data, 'name'),
        code=_catalog_value(data, 'code').upper(),
        category=_catalog_value(data, 'category'),
        price=_catalog_value(data, 'price', numeric=True),
        sample_type=_catalog_value(data, 'sample_type'),
        reference_range=_catalog_value(data, 'reference_range', optional=True),
        unit=_catalog_value(data, 'unit', optional=True),
    )
    try:
        test.full_clean()
        test.save()
    except (ValidationError, IntegrityError, ValueError) as exc:
        raise ValueError(str(exc)) from exc
    return test


def _notify_order_complete(order):
    recipients = set()
    if order.ordered_by and order.ordered_by.email:
        recipients.add(order.ordered_by.email)
    recipients.update(User.objects.filter(role=User.RECEPTIONIST).exclude(email='').values_list('email', flat=True))
    if not recipients:
        logger.warning('No email recipients are configured for lab order %s completion', order.pk)
        return False
    try:
        send_mail(
            f'Lab order #{order.pk} completed',
            f'Laboratory results for {order.patient.full_name} are complete.',
            None,
            list(recipients),
            fail_silently=False,
        )
    except (smtplib.SMTPException, OSError, ValueError):
        logger.exception('Could not send completion notification for lab order %s', order.pk)
        return False
    return True


def _order_json(order):
    return {
        'id': order.pk,
        'patient': {'id': order.patient_id, 'name': order.patient.full_name, 'patient_id': order.patient.patient_id},
        'appointment_id': order.appointment_id,
        'admission_id': order.admission_id,
        'ordered_by': order.ordered_by.get_full_name() if order.ordered_by else None,
        'status': order.status,
        'doctor_reviewed_at': order.doctor_reviewed_at.isoformat() if order.doctor_reviewed_at else None,
        'notes': order.notes,
        'created_at': order.created_at.isoformat(),
        'items': [{
            'id': item.pk,
            'test': item.test.name,
            'code': item.test.code,
            'unit': item.test.unit,
            'price_at_order': str(item.price_at_order),
            'result': {
                'value': item.result.result_value,
                'flag': item.result.abnormal_flag,
                'technician_notes': item.result.technician_notes,
            } if hasattr(item, 'result') else None,
        } for item in order.items.select_related('test').all()],
    }


def _create_order(patient, test_ids, ordered_by, appointment=None, admission=None, notes=''):
    if not isinstance(test_ids, list) or not test_ids:
        raise ValueError('Select at least one test.')
    try:
        selected_ids = {int(test_id) for test_id in test_ids}
    except (TypeError, ValueError):
        raise ValueError('One or more selected tests are invalid.')
    if not selected_ids or any(test_id < 1 for test_id in selected_ids):
        raise ValueError('One or more selected tests are invalid.')
    if notes is None:
        notes = ''
    elif not isinstance(notes, str):
        raise ValueError('Order notes must be text.')
    tests = list(LabTestCatalog.objects.filter(pk__in=selected_ids))
    if len(tests) != len(selected_ids):
        raise ValueError('One or more selected tests are unavailable.')
    with transaction.atomic():
        order = LabOrder.objects.create(
            patient=patient, appointment=appointment, admission=admission,
            ordered_by=ordered_by, notes=notes,
        )
        LabOrderItem.objects.bulk_create([
            LabOrderItem(lab_order=order, test=test, price_at_order=test.price)
            for test in tests
        ])
    return order


@login_required
def lab_dashboard(request):
    if not (request.user.is_lab_technician or request.user.is_admin):
        messages.error(request, 'Only laboratory technicians can access the lab dashboard.')
        return redirect('dashboard')
    orders = LabOrder.objects.select_related(
        'patient', 'ordered_by', 'appointment', 'admission',
    ).prefetch_related(
        'items__test', 'items__result',
    )
    context = {
        'paid_orders': orders.filter(status=LabOrder.PAID),
        'sampled_orders': orders.filter(status__in=[LabOrder.SAMPLE_COLLECTED, LabOrder.IN_PROGRESS]),
        'completed_orders': orders.filter(status=LabOrder.COMPLETED)[:30],
        'catalog': LabTestCatalog.objects.all(),
    }
    return render(request, 'lab/dashboard.html', context)


@login_required
def reception_queue(request):
    if not request.user.has_payment_access:
        messages.error(request, 'You do not have permission to confirm lab payments.')
        return redirect('dashboard')
    context = {
        'orders': LabOrder.objects.filter(status=LabOrder.PENDING_PAYMENT)
        .select_related('patient', 'ordered_by', 'appointment')
        .prefetch_related('items__test')
        .annotate(total_amount=Sum('items__price_at_order')),
        'patients': Patient.objects.order_by('first_name', 'last_name'),
        'catalog': LabTestCatalog.objects.all(),
    }
    return render(request, 'lab/reception_queue.html', context)


@login_required
@require_http_methods(['GET', 'POST'])
def catalog_api(request):
    if request.method == 'POST':
        if not _is_lab_staff(request.user):
            return JsonResponse({'error': 'Only laboratory staff can manage the catalog.'}, status=403)
        data = _json_body(request)
        if data is None:
            return JsonResponse({'error': 'Request body must be valid JSON.'}, status=400)
        try:
            test = _create_catalog_test(data)
        except ValueError as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        return JsonResponse({
            'id': test.pk, 'name': test.name, 'code': test.code, 'category': test.category,
            'price': str(test.price), 'sample_type': test.sample_type,
            'reference_range': test.reference_range, 'unit': test.unit,
        }, status=201)
    tests = LabTestCatalog.objects.all()
    category = request.GET.get('category')
    search = request.GET.get('q', '').strip()
    if category:
        tests = tests.filter(category=category)
    if search:
        from django.db.models import Q
        tests = tests.filter(Q(name__icontains=search) | Q(code__icontains=search))
    return JsonResponse({'results': [{
        'id': test.pk, 'name': test.name, 'code': test.code, 'category': test.category,
        'category_label': test.get_category_display(), 'price': str(test.price),
        'sample_type': test.sample_type, 'sample_type_label': test.get_sample_type_display(),
        'reference_range': test.reference_range, 'unit': test.unit,
    } for test in tests]})


@login_required
@require_POST
def order_create_api(request):
    data = _json_body(request)
    if data is None:
        return JsonResponse({'error': 'Request body must be valid JSON.'}, status=400)
    appointment = None
    admission = None
    appointment_id = data.get('appointment_id')
    admission_id = data.get('admission_id')
    patient_id = data.get('patient_id')
    is_doctor_or_admin = request.user.is_doctor or request.user.is_admin
    if not (is_doctor_or_admin or request.user.is_receptionist):
        return JsonResponse({'error': 'Only doctors, reception, and administrators can create lab orders.'}, status=403)
    if request.user.is_receptionist and (appointment_id or admission_id):
        return JsonResponse({'error': 'Reception can create walk-in orders only.'}, status=403)
    if appointment_id:
        try:
            appointment_id = int(appointment_id)
        except (TypeError, ValueError):
            return JsonResponse({'error': 'A valid appointment_id is required.'}, status=400)
        appointment = get_object_or_404(Appointment.objects.select_related('patient', 'doctor'), pk=appointment_id)
        if not (request.user.is_admin or appointment.doctor_id == request.user.pk):
            return JsonResponse({'error': 'You cannot order tests for this appointment.'}, status=403)
        if patient_id and str(patient_id) != str(appointment.patient_id):
            return JsonResponse({'error': 'Patient does not match the appointment.'}, status=400)
        patient_id = appointment.patient_id
    if admission_id:
        try:
            admission_id = int(admission_id)
        except (TypeError, ValueError):
            return JsonResponse({'error': 'A valid admission_id is required.'}, status=400)
        admission = get_object_or_404(
            PatientAdmission.objects.select_related('patient', 'admitting_doctor'),
            pk=admission_id,
        )
        if not (request.user.is_admin or admission.admitting_doctor_id == request.user.pk):
            return JsonResponse({'error': 'You cannot order tests for this admission.'}, status=403)
        if patient_id and str(patient_id) != str(admission.patient_id):
            return JsonResponse({'error': 'Patient does not match the admission.'}, status=400)
        patient_id = admission.patient_id
    if not patient_id:
        return JsonResponse({'error': 'patient_id is required.'}, status=400)
    try:
        patient_id = int(patient_id)
    except (TypeError, ValueError):
        return JsonResponse({'error': 'A valid patient_id is required.'}, status=400)
    patient = get_object_or_404(Patient, pk=patient_id)
    ordered_by = request.user if is_doctor_or_admin else None
    try:
        order = _create_order(
            patient, data.get('test_ids'), ordered_by,
            appointment=appointment, admission=admission, notes=data.get('notes', ''),
        )
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    return JsonResponse(_order_json(order), status=201)


@login_required
@require_GET
def order_detail_api(request, order_id):
    order = get_object_or_404(
        LabOrder.objects.select_related(
            'patient', 'ordered_by', 'appointment__doctor', 'admission__admitting_doctor',
        ).prefetch_related('items__test', 'items__result'),
        pk=order_id,
    )
    if not (request.user.is_admin or request.user.is_receptionist or request.user.is_lab_technician
            or _doctor_can_access_order(request.user, order)):
        return JsonResponse({'error': 'You cannot view this order.'}, status=403)
    return JsonResponse(_order_json(order))


def _doctor_can_access_order(user, order):
    return user.is_doctor and (
        order.ordered_by_id == user.pk
        or (order.appointment_id and order.appointment.doctor_id == user.pk)
        or (order.admission_id and order.admission.admitting_doctor_id == user.pk)
    )


@login_required
@require_POST
def review_order_api(request, order_id):
    if not request.user.is_doctor:
        return JsonResponse({'error': 'Only doctors can review lab results.'}, status=403)
    order = get_object_or_404(
        LabOrder.objects.select_related('appointment__doctor', 'admission__admitting_doctor'),
        pk=order_id,
    )
    if not _doctor_can_access_order(request.user, order):
        return JsonResponse({'error': 'You cannot review this lab order.'}, status=403)
    if order.status != LabOrder.COMPLETED:
        return JsonResponse({'error': 'Only completed lab orders can be reviewed.'}, status=409)
    if order.doctor_reviewed_at is None:
        order.doctor_reviewed_by = request.user
        order.doctor_reviewed_at = timezone.now()
        order.save(update_fields=['doctor_reviewed_by', 'doctor_reviewed_at', 'updated_at'])
    return JsonResponse(_order_json(order))


@login_required
@require_POST
def review_order(request, order_id):
    order = get_object_or_404(
        LabOrder.objects.select_related('appointment__doctor', 'admission__admitting_doctor'),
        pk=order_id,
    )
    if not _doctor_can_access_order(request.user, order):
        messages.error(request, 'You cannot review this lab order.')
    elif order.status != LabOrder.COMPLETED:
        messages.error(request, 'Only completed lab orders can be reviewed.')
    else:
        order.doctor_reviewed_by = request.user
        order.doctor_reviewed_at = timezone.now()
        order.save(update_fields=['doctor_reviewed_by', 'doctor_reviewed_at', 'updated_at'])
        messages.success(request, f'Lab order #{order.pk} marked as reviewed.')
    return redirect('doctor_dashboard')


@login_required
@require_POST
def order_status_api(request, order_id):
    order = get_object_or_404(LabOrder, pk=order_id)
    data = _json_body(request)
    if data is None:
        return JsonResponse({'error': 'Request body must be valid JSON.'}, status=400)
    new_status = data.get('status')
    if new_status == LabOrder.PAID:
        if not request.user.has_payment_access:
            return JsonResponse({'error': 'Payment confirmation is not enabled for this account.'}, status=403)
        allowed = order.status == LabOrder.PENDING_PAYMENT
    elif new_status == LabOrder.SAMPLE_COLLECTED:
        if not _is_lab_staff(request.user):
            return JsonResponse({'error': 'Only lab technicians can collect samples.'}, status=403)
        allowed = order.status == LabOrder.PAID
    elif new_status == LabOrder.IN_PROGRESS:
        if not _is_lab_staff(request.user):
            return JsonResponse({'error': 'Only lab technicians can update this order.'}, status=403)
        allowed = order.status == LabOrder.SAMPLE_COLLECTED
    elif new_status == LabOrder.COMPLETED:
        if not _is_lab_staff(request.user):
            return JsonResponse({'error': 'Only lab technicians can complete an order.'}, status=403)
        if order.status != LabOrder.IN_PROGRESS or not order.items.exists() or order.items.filter(result__isnull=True).exists():
            return JsonResponse({'error': 'Enter a result for every test before completing this order.'}, status=409)
        allowed = True
    elif new_status == LabOrder.CANCELLED:
        if not _is_reception(request.user):
            return JsonResponse({'error': 'Only reception can cancel an order.'}, status=403)
        allowed = order.status == LabOrder.PENDING_PAYMENT
    else:
        return JsonResponse({'error': 'Unsupported status transition.'}, status=400)
    if not allowed:
        return JsonResponse({'error': f'Order cannot transition from {order.status} to {new_status}.'}, status=409)
    order.status = new_status
    order.save(update_fields=['status', 'updated_at'])
    if new_status == LabOrder.COMPLETED and not _notify_order_complete(order):
        response = _order_json(order)
        response['notification_warning'] = 'Order completed, but the notification email could not be sent.'
        return JsonResponse(response)
    return JsonResponse(_order_json(order))


@login_required
@require_POST
def result_api(request, item_id):
    if not _is_lab_staff(request.user):
        return JsonResponse({'error': 'Only laboratory technicians can enter results.'}, status=403)
    item = get_object_or_404(LabOrderItem.objects.select_related('lab_order'), pk=item_id)
    order = item.lab_order
    if order.status not in [LabOrder.SAMPLE_COLLECTED, LabOrder.IN_PROGRESS]:
        return JsonResponse({'error': 'Results can only be entered after sample collection.'}, status=409)
    data = _request_data(request)
    if data is None:
        return JsonResponse({'error': 'Request body must be valid JSON.'}, status=400)
    flag = data.get('abnormal_flag', LabResult.NORMAL)
    if flag not in dict(LabResult.ABNORMAL_FLAG_CHOICES):
        return JsonResponse({'error': 'Invalid abnormal flag.'}, status=400)
    value = data.get('result_value', '')
    if not isinstance(value, str) or not value.strip():
        return JsonResponse({'error': 'A result value is required.'}, status=400)
    technician_notes = data.get('technician_notes', '')
    if not isinstance(technician_notes, str):
        return JsonResponse({'error': 'Technician notes must be text.'}, status=400)
    result, _ = LabResult.objects.update_or_create(
        lab_order_item=item,
        defaults={
            'result_value': value.strip(), 'abnormal_flag': flag,
            'technician_notes': technician_notes,
            'verified_by': request.user,
        },
    )
    if order.status == LabOrder.SAMPLE_COLLECTED:
        order.status = LabOrder.IN_PROGRESS
        order.save(update_fields=['status', 'updated_at'])
    if request.content_type != 'application/json':
        messages.success(request, f'Result recorded for {item.test.name}.')
        return redirect('lab:dashboard')
    return JsonResponse({
        'item_id': item.pk, 'result_value': result.result_value,
        'abnormal_flag': result.abnormal_flag, 'verified_at': result.verified_at.isoformat(),
    })


@login_required
@require_POST
def request_order(request, appointment_id):
    appointment = get_object_or_404(Appointment.objects.select_related('patient'), pk=appointment_id)
    if not (request.user.is_admin or request.user == appointment.doctor):
        messages.error(request, 'Only the assigned doctor can request tests for this appointment.')
        return redirect('appointment_detail', pk=appointment.pk)
    test_ids = request.POST.getlist('test_ids')
    try:
        _create_order(
            appointment.patient, test_ids, request.user,
            appointment=appointment, notes=request.POST.get('notes', ''),
        )
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, 'Lab order submitted. Reception must confirm payment before sample collection.')
    return redirect('appointment_detail', pk=appointment.pk)


@login_required
def doctor_order_create(request):
    if not request.user.is_doctor:
        messages.error(request, 'Only doctors can request lab tests.')
        return redirect('dashboard')
    if request.method == 'POST':
        try:
            patient = Patient.objects.get(pk=request.POST.get('patient_id'))
            appointment = None
            admission = None
            appointment_id = request.POST.get('appointment_id')
            admission_id = request.POST.get('admission_id')
            if appointment_id:
                appointment = get_object_or_404(
                    Appointment.objects.select_related('patient', 'doctor'),
                    pk=appointment_id,
                )
                if appointment.doctor_id != request.user.pk or appointment.patient_id != patient.pk:
                    raise ValueError('Selected appointment does not match this patient and doctor.')
            if admission_id:
                admission = get_object_or_404(
                    PatientAdmission.objects.select_related('patient', 'admitting_doctor'),
                    pk=admission_id,
                )
                if admission.admitting_doctor_id != request.user.pk or admission.patient_id != patient.pk:
                    raise ValueError('Selected admission does not match this patient and doctor.')
            _create_order(
                patient, request.POST.getlist('test_ids'), request.user,
                appointment=appointment, admission=admission,
                notes=request.POST.get('notes', ''),
            )
        except (Patient.DoesNotExist, ValueError) as exc:
            messages.error(request, str(exc) or 'Select a valid patient.')
        else:
            messages.success(request, 'Lab order submitted to reception for payment.')
            return redirect('patient_detail', pk=patient.pk)
    else:
        patient = None
        patient_id = request.GET.get('patient_id')
        if patient_id:
            patient = get_object_or_404(Patient, pk=patient_id)
        appointment_id = request.GET.get('appointment_id')
        admission_id = request.GET.get('admission_id')
        appointments = Appointment.objects.filter(
            doctor=request.user, status__in=[Appointment.SCHEDULED, Appointment.CONFIRMED],
        ).select_related('patient').order_by('date', 'start_time')
        admissions = PatientAdmission.objects.filter(
            admitting_doctor=request.user, discharge_date__isnull=True,
        ).select_related('patient').order_by('-admission_date')
        context = {
            'patient': patient,
            'appointments': appointments,
            'admissions': admissions,
            'selected_appointment_id': appointment_id,
            'selected_admission_id': admission_id,
            'catalog': LabTestCatalog.objects.all(),
        }
        return render(request, 'lab/doctor_order_form.html', context)
    return redirect('lab:doctor_order_create')


@login_required
@require_POST
def create_walk_in_order(request):
    if not _is_reception(request.user):
        messages.error(request, 'Only reception can create walk-in lab orders.')
        return redirect('dashboard')
    try:
        patient = Patient.objects.get(pk=request.POST.get('patient_id'))
        _create_order(patient, request.POST.getlist('test_ids'), None, notes=request.POST.get('notes', ''))
    except (Patient.DoesNotExist, ValueError) as exc:
        messages.error(request, str(exc) or 'Select a valid patient.')
    else:
        messages.success(request, 'Walk-in lab order created and added to pending payments.')
    return redirect('lab:reception_queue')


@login_required
@require_POST
def confirm_payment(request, order_id):
    if not request.user.has_payment_access:
        messages.error(request, 'You do not have permission to confirm lab payments.')
        return redirect('dashboard')
    order = get_object_or_404(LabOrder, pk=order_id)
    if order.status != LabOrder.PENDING_PAYMENT:
        messages.error(request, 'Only pending lab orders can be paid.')
    else:
        order.status = LabOrder.PAID
        order.save(update_fields=['status', 'updated_at'])
        messages.success(request, f'Payment confirmed for lab order #{order.pk}.')
    if request.POST.get('return_to') == 'dashboard':
        return redirect('dashboard')
    return redirect('lab:reception_queue')


@login_required
@require_POST
def collect_sample(request, order_id):
    if not _is_lab_staff(request.user):
        messages.error(request, 'Only laboratory technicians can collect samples.')
        return redirect('dashboard')
    order = get_object_or_404(LabOrder, pk=order_id)
    if order.status != LabOrder.PAID:
        messages.error(request, 'Only paid orders can have samples collected.')
    else:
        order.status = LabOrder.SAMPLE_COLLECTED
        order.save(update_fields=['status', 'updated_at'])
        messages.success(request, f'Sample collected for lab order #{order.pk}.')
    return redirect('lab:dashboard')


@login_required
@require_POST
def complete_order(request, order_id):
    if not _is_lab_staff(request.user):
        messages.error(request, 'Only laboratory technicians can complete lab orders.')
        return redirect('dashboard')
    order = get_object_or_404(LabOrder.objects.select_related('ordered_by'), pk=order_id)
    if order.status != LabOrder.IN_PROGRESS or not order.items.exists() or order.items.filter(result__isnull=True).exists():
        messages.error(request, 'Enter a result for every test before completing this order.')
        return redirect('lab:dashboard')
    order.status = LabOrder.COMPLETED
    order.save(update_fields=['status', 'updated_at'])
    if not _notify_order_complete(order):
        messages.warning(request, 'Order completed, but the notification email could not be sent.')
    messages.success(request, f'Lab order #{order.pk} marked completed.')
    return redirect('lab:dashboard')


@login_required
def catalog_page(request):
    if not _is_lab_staff(request.user):
        messages.error(request, 'Only laboratory staff can access the catalog.')
        return redirect('dashboard')
    return render(request, 'lab/catalog.html', {'catalog': LabTestCatalog.objects.all()})


@login_required
@require_POST
def create_catalog_test(request):
    if not _is_lab_staff(request.user):
        messages.error(request, 'Only laboratory staff can manage the catalog.')
        return redirect('dashboard')
    try:
        test = _create_catalog_test(request.POST)
    except ValueError as exc:
        messages.error(request, f'Unable to add catalog test: {exc}')
    else:
        messages.success(request, f'{test.name} added to the catalog.')
    return redirect('lab:catalog')
