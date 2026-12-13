from django import forms
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.db.models import Q
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
import datetime
import json
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
import logging
from django.core.paginator import Paginator
from django.core.mail import send_mail, EmailMultiAlternatives
from django.template.loader import render_to_string
from django.conf import settings

from appointment.models import Appointment, DoctorAvailability, DoctorLeaveRequest
from appointment.forms import AppointmentForm, TimeSlotForm, DoctorAvailabilityForm, AppointmentStatusForm, DoctorLeaveRequestForm, LeaveRequestReviewForm
from patient.forms import PatientRegistrationForm
from patient.models import Patient, PatientAdmission
from patient.normalization import normalize_whitespace, patient_name_search_filter, phone_search_key
from users.models import User
from lab.models import LabOrder
from users.decorators import doctor_required, receptionist_required, nurse_required, pharmacist_required, admin_required, role_required
from website.models import AppointmentInquiry, ContactInquiry


@login_required
def doctor_dashboard(request):
    """Dashboard view for doctors"""
    # Check if the user is a doctor
    if request.user.role != 'DOCTOR':
        # Redirect non-doctors to appropriate dashboard
        if request.user.role == 'RECEPTIONIST':
            return redirect('receptionist_dashboard')
        elif request.user.role == 'NURSE':
            return redirect('nurse_dashboard')
        elif request.user.role == 'ADMIN':
            return redirect('/admin/')
        else:
            return redirect('home')
    
    today = timezone.now().date()
    
    # Get today's appointments
    today_appointments = Appointment.objects.filter(
        doctor=request.user,
        date=today
    ).order_by('start_time')
    
    # Get upcoming appointments (limited to 10)
    upcoming_appointments = Appointment.objects.filter(
        doctor=request.user,
        date__gt=today
    ).order_by('date', 'start_time')[:10]
    appointments_needing_followup = Appointment.objects.filter(
        Q(doctor__isnull=True) | Q(doctor=request.user, date__isnull=True),
        status__in=[Appointment.SCHEDULED, Appointment.CONFIRMED],
    ).select_related('patient').order_by('date', 'start_time')[:10]

    active_admissions = PatientAdmission.objects.filter(
        admitting_doctor=request.user,
        discharge_date__isnull=True,
    ).select_related('patient', 'bed__room').order_by('-admission_date')
    active_admitted_patients_count = active_admissions.count()
    pending_lab_results = LabOrder.objects.filter(
        status=LabOrder.COMPLETED,
        doctor_reviewed_at__isnull=True,
    ).filter(
        Q(ordered_by=request.user)
        | Q(appointment__doctor=request.user)
        | Q(admission__admitting_doctor=request.user)
    ).select_related('patient', 'appointment', 'admission').prefetch_related(
        'items__test', 'items__result',
    ).distinct()
    
    # Get recent medical records created by this doctor
    recent_medical_records = []
    try:
        from patient.models import MedicalRecord
        recent_medical_records = MedicalRecord.objects.filter(
            doctor=request.user
        ).order_by('-report_date')[:5]
    except ImportError:
        pass
    
    # Get blog statistics
    published_blogs_count = 0
    try:
        from website.models import Blog
        published_blogs_count = Blog.objects.filter(
            author=request.user,
            status='PUBLISHED'
        ).count()
    except ImportError:
        pass
    
    context = {
        'today_appointments': today_appointments,
        'upcoming_appointments': upcoming_appointments,
        'appointments_needing_followup': appointments_needing_followup,
        'recent_medical_records': recent_medical_records,
        'todays_appointments': today_appointments,  # Alias for template compatibility
        'published_blogs_count': published_blogs_count,
        'active_admissions': active_admissions[:10],
        'active_admitted_patients_count': active_admitted_patients_count,
        'pending_lab_results': pending_lab_results,
        'pending_lab_results_count': pending_lab_results.count(),
    }
    
    return render(request, 'appointment/doctor_dashboard.html', context)


@login_required
def receptionist_dashboard(request):
    """Front-desk workspace for patient lookup, registration, and appointments."""
    if not (request.user.is_receptionist or request.user.is_admin):
        messages.error(request, 'Only receptionists and administrators can access this dashboard.')
        return redirect('dashboard')

    registration_form = PatientRegistrationForm()
    selected_patient_id = request.GET.get('patient_id', '')
    registration_form_open = False
    appointment_form = AppointmentForm(
        user=request.user,
        allow_unscheduled=True,
        initial={'patient': selected_patient_id} if selected_patient_id else None,
    )

    if request.method == 'POST':
        action = request.POST.get('front_desk_action')
        if action == 'register_patient':
            registration_form = PatientRegistrationForm(request.POST, request.FILES)
            existing = registration_form.get_existing_registration()
            if existing:
                messages.info(request, f'This patient was already registered with ID: {existing.patient_id}.')
                return redirect(
                    f'{reverse("receptionist_dashboard")}?patient_id={existing.pk}#appointment-booking'
                )
            if registration_form.is_valid():
                if (
                    registration_form.possible_duplicates
                    and not registration_form.cleaned_data.get('confirm_possible_duplicate')
                ):
                    messages.warning(request, 'Review the possible existing patient matches before registering a new profile.')
                    registration_form_open = True
                else:
                    try:
                        patient = registration_form.save()
                    except IntegrityError:
                        messages.error(request, 'The patient could not be saved because another registration is being processed. Please try again.')
                        registration_form_open = True
                    else:
                        if registration_form.duplicate_submission:
                            messages.info(request, f'This patient was already registered with ID: {patient.patient_id}.')
                        else:
                            messages.success(request, f'{patient.full_name} was registered.')
                        return redirect(
                            f'{reverse("receptionist_dashboard")}?patient_id={patient.pk}#appointment-booking'
                        )
            else:
                registration_form_open = True
        elif action == 'book_appointment':
            selected_patient_id = request.POST.get('patient', '')
            appointment_form = AppointmentForm(
                request.POST,
                user=request.user,
                allow_unscheduled=True,
            )
            existing_appointment = appointment_form.get_existing_booking()
            if existing_appointment:
                messages.info(request, 'This appointment was already booked.')
                return redirect(
                    f'{reverse("receptionist_dashboard")}?patient_id={existing_appointment.patient_id}#appointment-booking'
                )
            if appointment_form.is_valid():
                appointment = appointment_form.save(commit=False)
                if appointment_form.duplicate_submission:
                    messages.info(request, 'This appointment was already booked.')
                    return redirect(
                        f'{reverse("receptionist_dashboard")}?patient_id={appointment.patient_id}#appointment-booking'
                    )
                appointment.status = Appointment.SCHEDULED
                appointment.created_by = request.user
                if appointment_form.cleaned_data.get('is_emergency'):
                    appointment.appointment_type = Appointment.EMERGENCY
                try:
                    appointment.save()
                except ValidationError as error:
                    existing_appointment = appointment_form.get_existing_booking()
                    if existing_appointment:
                        messages.info(request, 'This appointment was already booked.')
                        return redirect(
                            f'{reverse("receptionist_dashboard")}?patient_id={existing_appointment.patient_id}#appointment-booking'
                        )
                    appointment_form.add_error(None, error)
                except IntegrityError:
                    existing_appointment = appointment_form.get_existing_booking()
                    if existing_appointment:
                        messages.info(request, 'This appointment was already booked.')
                        return redirect(
                            f'{reverse("receptionist_dashboard")}?patient_id={existing_appointment.patient_id}#appointment-booking'
                        )
                    appointment_form.add_error(
                        None,
                        'The appointment could not be saved because a conflicting booking is being processed.',
                    )
                else:
                    messages.success(request, f'Appointment booked for {appointment.patient.full_name}.')
                    return redirect(
                        f'{reverse("receptionist_dashboard")}?patient_id={appointment.patient_id}#appointment-booking'
                    )
            else:
                existing_appointment = appointment_form.get_existing_booking()
                if existing_appointment:
                    messages.info(request, 'This appointment was already booked.')
                    return redirect(
                        f'{reverse("receptionist_dashboard")}?patient_id={existing_appointment.patient_id}#appointment-booking'
                    )

    selected_patient = (
        Patient.objects.filter(pk=selected_patient_id).first()
        if selected_patient_id.isdigit()
        else None
    )
    if selected_patient:
        appointment_form.fields['patient'].widget = forms.HiddenInput()
        appointment_form.initial['patient'] = selected_patient

    patient_search = normalize_whitespace(request.GET.get('patient_search', ''))
    patient_results = Patient.objects.none()
    if patient_search:
        patient_filters = (
            patient_name_search_filter(patient_search)
            | Q(patient_id__icontains=patient_search)
        )
        phone_key = phone_search_key(patient_search)
        if phone_key:
            patient_filters |= Q(phone_normalized__icontains=phone_key)
        patient_results = Patient.objects.filter(patient_filters).order_by('first_name', 'last_name')[:10]

    today = timezone.now().date()
    today_appointments = Appointment.objects.filter(
        date=today,
    ).exclude(status=Appointment.CANCELLED).select_related(
        'patient', 'doctor',
    ).order_by('start_time')[:10]
    pending_appointment_inquiries = AppointmentInquiry.objects.filter(
        status='PENDING', notification_seen=False,
    ).count()
    pending_contact_inquiries = ContactInquiry.objects.filter(
        status='PENDING', notification_seen=False,
    ).count()
    from website.models import EmailReply
    unread_email_replies = EmailReply.objects.filter(is_seen_by_staff=False).count()
    pending_inquiries_count = (
        pending_appointment_inquiries + pending_contact_inquiries + unread_email_replies
    )

    context = {
        'available_doctors_count': User.objects.filter(role=User.DOCTOR, is_available=True).count(),
        'patient_search': patient_search,
        'patient_results': patient_results,
        'selected_patient': selected_patient,
        'registration_form': registration_form,
        'registration_form_open': registration_form_open,
        'appointment_form': appointment_form,
        'today_appointments': today_appointments,
        'today_appointments_count': Appointment.objects.filter(
            date=today, status__in=[Appointment.SCHEDULED, Appointment.CONFIRMED],
        ).count(),
        'pending_inquiries_count': pending_inquiries_count,
        'unread_email_replies': unread_email_replies,
    }
    return render(request, 'appointment/receptionist_dashboard.html', context)


@nurse_required
def nurse_dashboard(request):
    """Dashboard view for nurses"""
    today = timezone.now().date()
    
    # Today's appointments
    today_appointments = Appointment.objects.filter(
        date=today
    ).order_by('start_time')
    
    # Count statistics
    today_appointments_count = today_appointments.count()
    
    # Get count of registered patients
    try:
        from patient.models import Patient, MedicalRecord
        patients_count = Patient.objects.count()
        records_count = MedicalRecord.objects.count()
    except ImportError:
        patients_count = 0
        records_count = 0
    
    # Count doctors
    doctors_count = User.objects.filter(role='DOCTOR').count()
    
    context = {
        'today_appointments': today_appointments,
        'today_appointments_count': today_appointments_count,
        'patients_count': patients_count,
        'doctors_count': doctors_count,
        'records_count': records_count,
    }
    
    return render(request, 'appointment/nurse_dashboard.html', context)


@pharmacist_required
def pharmacy_dashboard(request):
    """Dashboard view for pharmacists"""
    today = timezone.now().date()
    
    # Placeholder data for dashboard statistics
    context = {
        'today_prescriptions_count': 0,
        'medicines_count': 0,
        'pending_orders_count': 0,
        'low_stock_count': 0,
        'recent_prescriptions': []
    }
    
    return render(request, 'appointment/pharmacy_dashboard.html', context)
