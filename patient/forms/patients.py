from django import forms
from django.db import IntegrityError, transaction
import uuid

from patient.models import Patient, MedicalRecord, Room, Bed, Nurse, PatientAdmission, AdmissionRequest
from django.utils import timezone
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Submit, Row, Column, Field, Div
from datetime import datetime
from users.models import User
from patient.normalization import find_possible_duplicates, normalize_phone, normalize_whitespace


class PatientRegistrationForm(forms.ModelForm):
    """Form for registering new patients"""
    registration_key = forms.UUIDField(required=False, widget=forms.HiddenInput())
    confirm_possible_duplicate = forms.BooleanField(required=False, widget=forms.HiddenInput())
    
    # Override date field to use a date picker widget
    date_of_birth = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
    )
    
    # Add profile picture field
    profile_picture = forms.ImageField(required=False)
    
    # Add medical_conditions field (instead of chronic_diseases)
    medical_conditions = forms.CharField(
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        required=False
    )
    
    class Meta:
        model = Patient
        exclude = ['patient_id', 'registration_date', 'last_updated']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'gender': forms.Select(attrs={'class': 'form-select'}),
            'age_group': forms.Select(attrs={'class': 'form-select'}),
            'blood_group': forms.Select(attrs={'class': 'form-select'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'phone': forms.TextInput(attrs={'class': 'form-control'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'emergency_contact_name': forms.TextInput(attrs={'class': 'form-control'}),
            'emergency_contact_phone': forms.TextInput(attrs={'class': 'form-control'}),
            'emergency_contact_relation': forms.TextInput(attrs={'class': 'form-control'}),
            'allergies': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'chronic_diseases': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.possible_duplicates = []
        self.duplicate_submission = False
        self.fields['registration_key'].required = not bool(self.instance.pk)

        registration_key = self.instance.registration_key
        if self.is_bound:
            submitted_key = self.data.get('registration_key')
            try:
                registration_key = uuid.UUID(str(submitted_key)) if submitted_key else registration_key
            except (TypeError, ValueError, AttributeError):
                pass
        if not registration_key:
            registration_key = uuid.uuid4()
        self.registration_key_value = registration_key
        if not self.is_bound:
            self.initial.setdefault('registration_key', registration_key)
            self.initial.setdefault('confirm_possible_duplicate', False)

    def clean_first_name(self):
        return normalize_whitespace(self.cleaned_data['first_name'])

    def clean_last_name(self):
        return normalize_whitespace(self.cleaned_data['last_name'])

    def clean_emergency_contact_name(self):
        return normalize_whitespace(self.cleaned_data['emergency_contact_name'])

    def clean_emergency_contact_relation(self):
        return normalize_whitespace(self.cleaned_data['emergency_contact_relation'])

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data['phone'])
        if not phone:
            raise forms.ValidationError('Enter a valid phone number.')
        return phone

    def clean_emergency_contact_phone(self):
        value = self.cleaned_data['emergency_contact_phone']
        if not value.strip():
            return ''
        phone = normalize_phone(value)
        if not phone:
            raise forms.ValidationError('Enter a valid phone number.')
        return phone

    def clean(self):
        cleaned_data = super().clean()
        if not self.instance.pk:
            self.possible_duplicates = find_possible_duplicates(
                first_name=cleaned_data.get('first_name', ''),
                last_name=cleaned_data.get('last_name', ''),
                phone=cleaned_data.get('phone', ''),
                date_of_birth=cleaned_data.get('date_of_birth'),
            )
        return cleaned_data

    def get_existing_registration(self):
        if self.instance.pk:
            return None
        registration_key = (
            self.cleaned_data.get('registration_key')
            if hasattr(self, 'cleaned_data')
            else None
        ) or self.registration_key_value
        return Patient.objects.filter(registration_key=registration_key).first()
    
    def save(self, commit=True):
        instance = super().save(commit=False)
        
        # Map medical_conditions to chronic_diseases if the field exists
        if 'medical_conditions' in self.cleaned_data and hasattr(instance, 'chronic_diseases'):
            instance.chronic_diseases = self.cleaned_data['medical_conditions']
        
        if not instance.pk:
            registration_key = self.cleaned_data.get('registration_key') or self.registration_key_value
            existing = Patient.objects.filter(registration_key=registration_key).first()
            if existing:
                self.duplicate_submission = True
                self.instance = existing
                return existing
            instance.registration_key = registration_key

        if commit:
            try:
                with transaction.atomic():
                    instance.save()
            except IntegrityError:
                existing = Patient.objects.filter(
                    registration_key=instance.registration_key,
                ).first()
                if not existing:
                    raise
                self.duplicate_submission = True
                self.instance = existing
                return existing
            self.save_m2m()
        return instance


class PatientSearchForm(forms.Form):
    """Form for searching patients"""
    query = forms.CharField(
        label="Search Patients",
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Search by name, ID, or phone number',
        })
    )
