from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Count
from django.http import HttpResponse, Http404, JsonResponse
from django.utils import timezone
from django.template.loader import get_template
from xhtml2pdf import pisa
from django.core.paginator import Paginator
import re
from collections import Counter
from datetime import datetime, timedelta
from django import forms
import os
import uuid
import base64
import binascii
from django.conf import settings

from patient.models import Patient, MedicalRecord, Room, Bed, Nurse, PatientAdmission, AdmissionRequest
from patient.forms import (
    PatientRegistrationForm, PatientSearchForm, MedicalRecordForm, 
    MedicalRecordFilterForm, RoomForm, BedForm, NurseAssignmentForm,
    PatientAdmissionForm, EmergencyAdmissionForm, AdmissionRequestForm
)
from users.decorators import receptionist_required, doctor_required, admin_required, nurse_required
from users.models import User
from appointment.models import Appointment



def find_available_nurse(floor):
    """Find an on-duty nurse assigned to this floor, preferring one with capacity."""
    floor_number = getattr(floor, 'floor', floor)
    if floor_number is None or isinstance(floor_number, bool):
        return None
    try:
        floor_number = int(floor_number)
    except (TypeError, ValueError):
        return None

    assigned_nurses = []
    for nurse in Nurse.objects.filter(is_on_duty=True):
        assigned_floors = nurse.assigned_floors
        if not isinstance(assigned_floors, list):
            continue
        for assigned_floor in assigned_floors:
            try:
                matches_floor = int(assigned_floor) == floor_number
            except (TypeError, ValueError):
                matches_floor = False
            if matches_floor:
                assigned_nurses.append(nurse)
                break

    for nurse in assigned_nurses:
        if nurse.is_available:
            return nurse

    if assigned_nurses:
        return min(assigned_nurses, key=lambda nurse: nurse.current_patients_count)

    return None


def find_available_doctor(specialty=None):
    """Find an available doctor matching the specialty"""
    doctors_query = User.objects.filter(
        role=User.DOCTOR,
        is_available=True
    )
    
    if specialty:
        # First try to find a doctor with matching specialty
        specialty_doctors = doctors_query.filter(department=specialty)
        if specialty_doctors.exists():
            return specialty_doctors.first()
    
    # If no specialty match or no specialty provided, get any available doctor
    if doctors_query.exists():
        return doctors_query.first()
    
    return None
