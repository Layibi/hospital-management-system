from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.utils import timezone
from django.core.paginator import Paginator
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
import json

from pharmacy.models import MedicineItem, PrescriptionLine
from patient.models import MedicalRecord, Patient, PatientAdmission
from appointment.models import Appointment
from users.decorators import pharmacist_required, doctor_required


@pharmacist_required
def prescription_list(request):
    """View for displaying prescriptions to be filled by pharmacy"""
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')
    
    # Get medical records with prescriptions
    medical_records = MedicalRecord.objects.filter(
        prescription__isnull=False
    ).exclude(prescription__exact='')
    
    # Apply filters
    if search_query:
        medical_records = medical_records.filter(
            Q(patient__first_name__icontains=search_query) | 
            Q(patient__last_name__icontains=search_query) |
            Q(doctor__first_name__icontains=search_query) |
            Q(doctor__last_name__icontains=search_query) |
            Q(diagnosis__icontains=search_query)
        )
    
    # Get current date
    today = timezone.now().date()
    
    # Sort by date (newest first)
    medical_records = medical_records.order_by('-report_date')
    
    # Pagination
    paginator = Paginator(medical_records, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    prescription_lines = PrescriptionLine.objects.select_related(
        'patient', 'doctor', 'medicine',
    )
    if search_query:
        prescription_lines = prescription_lines.filter(
            Q(patient__first_name__icontains=search_query)
            | Q(patient__last_name__icontains=search_query)
            | Q(medication_name__icontains=search_query)
        )
    context = {
        'page_obj': page_obj,
        'search_query': search_query,
        'today': today,
        'prescription_lines': prescription_lines.order_by('-created_at')[:100],
    }
    
    return render(request, 'pharmacy/prescription_list.html', context)


def _create_prescription_lines(doctor, data):
    try:
        patient_id = int(data.get('patient_id'))
    except (TypeError, ValueError):
        raise ValueError('Select a valid patient.')
    patient = Patient.objects.filter(pk=patient_id).first()
    if patient is None:
        raise ValueError('Selected patient was not found.')

    appointment = None
    admission = None
    appointment_id = data.get('appointment_id')
    admission_id = data.get('admission_id')
    if appointment_id:
        try:
            appointment_id = int(appointment_id)
        except (TypeError, ValueError):
            raise ValueError('Select a valid appointment.')
        appointment = Appointment.objects.filter(pk=appointment_id, doctor=doctor).select_related('patient').first()
        if appointment is None or appointment.patient_id != patient.pk:
            raise ValueError('Selected appointment does not match this patient and doctor.')
    if admission_id:
        try:
            admission_id = int(admission_id)
        except (TypeError, ValueError):
            raise ValueError('Select a valid admission.')
        admission = PatientAdmission.objects.filter(
            pk=admission_id, admitting_doctor=doctor, discharge_date__isnull=True,
        ).select_related('patient').first()
        if admission is None or admission.patient_id != patient.pk:
            raise ValueError('Selected admission does not match this patient and doctor.')

    lines = data.get('lines')
    if not isinstance(lines, list) or not lines:
        raise ValueError('Add at least one medication line.')
    if len(lines) > 50:
        raise ValueError('A prescription can contain at most 50 medication lines.')

    def line_text(line, field, default=''):
        value = line.get(field, default)
        if value is None:
            return ''
        if not isinstance(value, str):
            raise ValueError(f'{field.replace("_", " ").capitalize()} must be text.')
        return value.strip()

    prepared = []
    medical_record = MedicalRecord.objects.filter(appointment=appointment).first() if appointment else None
    for line in lines:
        if not isinstance(line, dict):
            raise ValueError('Each medication line must be an object.')

        medicine_id = line.get('medicine_id')
        inventory_medicine = None
        if medicine_id not in ('', None):
            try:
                medicine_id = int(medicine_id)
            except (TypeError, ValueError):
                raise ValueError('Choose a valid inventory medicine.')
            inventory_medicine = MedicineItem.objects.filter(pk=medicine_id, is_active=True).first()
            if inventory_medicine is None:
                raise ValueError('The selected inventory medicine is unavailable.')

        medication_name = line_text(line, 'medication_name')
        if inventory_medicine:
            medication_name = inventory_medicine.name
        if not medication_name:
            raise ValueError('Each medication line needs a medication name.')
        dosage = line_text(line, 'dosage')
        if not dosage:
            raise ValueError(f'Enter a dosage for {medication_name}.')
        frequency = line_text(line, 'frequency', 'THRICE')
        if frequency not in dict(PrescriptionLine.FREQUENCY_CHOICES):
            raise ValueError(f'Choose a valid frequency for {medication_name}.')
        duration_unit = line_text(line, 'duration_unit', 'DAYS')
        if duration_unit not in dict(PrescriptionLine.DURATION_UNIT_CHOICES):
            raise ValueError(f'Choose a valid duration unit for {medication_name}.')
        try:
            duration = int(line.get('duration', 7))
        except (TypeError, ValueError):
            raise ValueError(f'Enter a valid duration for {medication_name}.')
        if duration < 1:
            raise ValueError(f'Duration for {medication_name} must be at least one.')

        medicine = None
        requested_form = line_text(line, 'dosage_form')
        requested_strength = line_text(line, 'strength')
        is_from_inventory = False
        is_custom = False
        is_unavailable_form = False
        availability_note = line_text(line, 'availability_note')
        if inventory_medicine:
            requested_form = requested_form or inventory_medicine.dosage_form or ''
            requested_strength = requested_strength or inventory_medicine.strength or ''
            form_matches = (requested_form or '').casefold() == (inventory_medicine.dosage_form or '').casefold()
            strength_matches = (requested_strength or '').casefold() == (inventory_medicine.strength or '').casefold()
            stock_available = inventory_medicine.stock_quantity > 0 and not inventory_medicine.is_expired()
            if form_matches and strength_matches and stock_available:
                medicine = inventory_medicine
                is_from_inventory = True
            else:
                is_unavailable_form = True
                if not availability_note:
                    if not stock_available:
                        availability_note = 'The selected inventory medicine is currently out of stock; source externally.'
                    else:
                        availability_note = (
                            f'Requested {requested_form or "form"} / {requested_strength or "strength"} '
                            'is not stocked; source externally.'
                        )
        else:
            is_custom = True
            if not availability_note:
                availability_note = 'Not stocked in clinic; source externally.'

        prepared.append(PrescriptionLine(
            patient=patient,
            doctor=doctor,
            medical_record=medical_record,
            appointment=appointment,
            admission=admission,
            medicine=medicine,
            medication_name=medication_name,
            dosage_form=requested_form,
            strength=requested_strength,
            dosage=dosage,
            frequency=frequency,
            duration=duration,
            duration_unit=duration_unit,
            instructions=line_text(line, 'instructions'),
            is_from_inventory=is_from_inventory,
            is_custom=is_custom,
            is_unavailable_form=is_unavailable_form,
            availability_note=availability_note,
        ))

    with transaction.atomic():
        for prescription in prepared:
            try:
                prescription.full_clean()
            except ValidationError as exc:
                raise ValueError('; '.join(exc.messages)) from exc
            prescription.save()
    return patient, prepared


def _form_prescription_data(request):
    fields = ['medicine_id', 'medication_name', 'dosage_form', 'strength', 'dosage',
              'frequency', 'duration', 'duration_unit', 'instructions', 'availability_note']
    values = {field: request.POST.getlist(field) for field in fields}
    line_count = max((len(items) for items in values.values()), default=0)
    lines = [
        {field: items[index] if index < len(items) else '' for field, items in values.items()}
        for index in range(line_count)
    ]
    return {
        'patient_id': request.POST.get('patient_id'),
        'appointment_id': request.POST.get('appointment_id'),
        'admission_id': request.POST.get('admission_id'),
        'lines': lines,
    }


@doctor_required
def prescription_create(request):
    if request.method == 'POST':
        try:
            patient, lines = _create_prescription_lines(request.user, _form_prescription_data(request))
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f'{len(lines)} prescription line(s) saved for {patient.full_name}.')
            return redirect('patient_detail', pk=patient.pk)
    patient_id = request.GET.get('patient_id')
    patient = Patient.objects.filter(pk=patient_id).first() if patient_id else None
    selected_admission_id = request.GET.get('admission_id', '')
    selected_appointment_id = request.GET.get('appointment_id', '')
    appointments = Appointment.objects.filter(
        doctor=request.user, status__in=[Appointment.SCHEDULED, Appointment.CONFIRMED],
    ).select_related('patient').order_by('date', 'start_time')
    admissions = PatientAdmission.objects.filter(
        admitting_doctor=request.user, discharge_date__isnull=True,
    ).select_related('patient').order_by('-admission_date')
    return render(request, 'pharmacy/prescription_builder.html', {
        'patient': patient,
        'appointments': appointments,
        'admissions': admissions,
        'selected_admission_id': selected_admission_id,
        'selected_appointment_id': selected_appointment_id,
    })


@doctor_required
def prescription_create_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required.'}, status=405)
    try:
        data = json.loads(request.body or '{}')
    except (TypeError, ValueError):
        return JsonResponse({'error': 'Request body must be valid JSON.'}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({'error': 'Request body must be a JSON object.'}, status=400)
    try:
        patient, lines = _create_prescription_lines(request.user, data)
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    return JsonResponse({
        'patient_id': patient.pk,
        'prescriptions': [{
            'id': line.pk,
            'medication_name': line.medication_name,
            'dosage_form': line.dosage_form,
            'strength': line.strength,
            'is_from_inventory': line.is_from_inventory,
            'is_custom': line.is_custom,
            'is_unavailable_form': line.is_unavailable_form,
            'availability_note': line.availability_note,
        } for line in lines],
    }, status=201)
