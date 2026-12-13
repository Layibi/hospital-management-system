from django import forms
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
import uuid

from appointment.models import Appointment, DoctorAvailability, DoctorLeaveRequest
from patient.models import Patient

User = get_user_model()


class TimeSlotForm(forms.Form):
    """Form for selecting timeslots"""
    date = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control', 'id': 'id_slot-date'}),
        initial=timezone.now().date()
    )
    doctor = forms.ModelChoiceField(
        queryset=User.objects.filter(role=User.DOCTOR),
        empty_label="Select a doctor",
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_slot-doctor'})
    )
    time_slot = forms.CharField(required=False, widget=forms.HiddenInput())


class AppointmentForm(forms.ModelForm):
    """Form for creating and editing appointments"""
    booking_key = forms.UUIDField(required=True, widget=forms.HiddenInput())
    doctor = forms.ModelChoiceField(
        queryset=User.objects.filter(role=User.DOCTOR),
        required=True,
        empty_label="Select a doctor",
        widget=forms.Select(attrs={'class': 'form-control', 'id': 'doctor-select'})
    )
    patient = forms.ModelChoiceField(
        queryset=Patient.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'form-control', 'id': 'patient-select'})
    )
    date = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control', 'id': 'date-select'}),
    )
    is_emergency = forms.BooleanField(
        required=False,
        initial=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'is-emergency'}),
        help_text="Check this box for emergency appointments (available 24/7)"
    )
    
    class Meta:
        model = Appointment
        fields = [
            'patient', 'doctor', 'date', 'start_time', 'end_time',
            'appointment_type', 'reason', 'is_emergency'
        ]
        widgets = {
            'start_time': forms.TimeInput(attrs={'type': 'time', 'class': 'form-control', 'readonly': 'readonly'}),
            'end_time': forms.TimeInput(attrs={'type': 'time', 'class': 'form-control', 'readonly': 'readonly'}),
            'appointment_type': forms.Select(attrs={'class': 'form-control'}),
            'reason': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
    
    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        self.allow_unscheduled = kwargs.pop('allow_unscheduled', False)
        super().__init__(*args, **kwargs)
        booking_key = self.instance.booking_key
        if self.is_bound:
            submitted_key = self.data.get('booking_key')
            try:
                booking_key = uuid.UUID(str(submitted_key)) if submitted_key else booking_key
            except (TypeError, ValueError, AttributeError):
                pass
        if not booking_key:
            booking_key = uuid.uuid4()
        self.booking_key_value = booking_key
        self.duplicate_submission = False
        if not self.is_bound:
            self.initial.setdefault('booking_key', booking_key)
            if self.allow_unscheduled and not self.instance.pk:
                self.initial.setdefault('date', timezone.localdate())
            elif not self.instance.pk:
                self.initial.setdefault('date', timezone.now().date())

        if self.allow_unscheduled:
            self.fields['doctor'].empty_label = 'Select a doctor or leave unassigned'
            for field_name in ('doctor', 'date', 'start_time', 'end_time', 'appointment_type'):
                self.fields[field_name].required = False
            self.fields['start_time'].widget.attrs.pop('readonly', None)
            self.fields['end_time'].widget.attrs.pop('readonly', None)
        
        print(f"AppointmentForm initialized with user: {self.user}")
        
        # If this is a doctor user, restrict to only their own profile
        if self.user and self.user.is_doctor:
            self.fields['doctor'].initial = self.user
            self.fields['doctor'].widget.attrs['disabled'] = 'disabled'
            self.fields['doctor'].required = False
            print(f"Setting doctor field to current user (doctor): {self.user}")
        
        # Make sure all fields are properly initialized
        for field_name, field in self.fields.items():
            if not 'class' in field.widget.attrs:
                field.widget.attrs['class'] = 'form-control'
                
        # Debug initial values
        if args and args[0]:  # POST data
            print("Form submitted with POST data")
            for field_name in self.fields:
                if field_name in args[0]:
                    print(f"- {field_name}: {args[0].get(field_name)}")
            
            # Time slot handling
            if 'time_slot' in args[0]:
                print(f"- time_slot: {args[0].get('time_slot')}")
        
        elif kwargs.get('initial'):
            print("Form initialized with data:")
            for field_name, value in kwargs['initial'].items():
                print(f"- {field_name}: {value}")

    def get_existing_booking(self):
        if self.instance.pk:
            return None
        booking_key = (
            self.cleaned_data.get('booking_key')
            if hasattr(self, 'cleaned_data')
            else None
        ) or self.booking_key_value
        return Appointment.objects.filter(booking_key=booking_key).first()

    def save(self, commit=True):
        if not self.instance.pk:
            existing = self.get_existing_booking()
            if existing:
                self.duplicate_submission = True
                self.instance = existing
                return existing

        instance = super().save(commit=False)
        if not instance.pk:
            instance.booking_key = self.cleaned_data.get('booking_key') or self.booking_key_value
        if commit:
            instance.save()
            self.save_m2m()
        return instance
    
    def clean(self):
        cleaned_data = super().clean()
        print("Cleaning form data...")
        
        # If doctor field was disabled (for doctor users), use the logged-in user
        if self.user and self.user.is_doctor:
            cleaned_data['doctor'] = self.user
            print(f"Setting doctor to current user: {self.user}")
        
        # Ensure start_time and end_time are set
        start_time = cleaned_data.get('start_time')
        end_time = cleaned_data.get('end_time')
        
        if not start_time or not end_time:
            print("Missing start_time or end_time, checking time_slot")
            # Try to get from time_slot field in POST data
            if self.data.get('time_slot'):
                try:
                    start, end = self.data.get('time_slot').split(',')
                    import datetime
                    cleaned_data['start_time'] = datetime.datetime.strptime(start, '%H:%M').time()
                    cleaned_data['end_time'] = datetime.datetime.strptime(end, '%H:%M').time()
                    print(f"Set times from time_slot: {start} - {end}")
                except (ValueError, IndexError) as e:
                    print(f"Error parsing time_slot: {e}")
        
        # Handle emergency flag
        is_emergency = cleaned_data.get('is_emergency', False)
        appointment_type = cleaned_data.get('appointment_type')
        if self.allow_unscheduled and not cleaned_data.get('date'):
            cleaned_data['date'] = timezone.localdate()
        
        if is_emergency and appointment_type != Appointment.EMERGENCY:
            print(f"Setting appointment type to EMERGENCY due to is_emergency flag")
            cleaned_data['appointment_type'] = Appointment.EMERGENCY
        elif not appointment_type:
            cleaned_data['appointment_type'] = Appointment.REGULAR
        
        if not self.allow_unscheduled:
            missing_fields = []
            for field in ['patient', 'doctor', 'date', 'appointment_type', 'reason']:
                if field not in cleaned_data or not cleaned_data.get(field):
                    missing_fields.append(field)
                    print(f"Missing required field after cleaning: {field}")
                    self.add_error(field, "This field is required")

            if (
                not cleaned_data.get('start_time')
                and not cleaned_data.get('end_time')
                and not self.data.get('time_slot')
            ):
                print("Missing both time fields and no time_slot provided")
                self.add_error('start_time', "Please select a time slot")
                missing_fields.append('time')

            if missing_fields:
                print(f"Form has missing fields: {missing_fields}")
            else:
                print("All required fields present in cleaned data")
        
        print(f"Cleaned data: {cleaned_data}")
        return cleaned_data


class AppointmentStatusForm(forms.Form):
    """Form for updating appointment status"""
    doctor = forms.ModelChoiceField(
        queryset=User.objects.filter(role=User.DOCTOR),
        required=False,
        empty_label="Unassigned",
        widget=forms.Select(attrs={'class': 'form-control'}),
    )
    date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
    )
    start_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(attrs={'type': 'time', 'class': 'form-control'}),
    )
    end_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(attrs={'type': 'time', 'class': 'form-control'}),
    )
    status = forms.ChoiceField(
        choices=Appointment.STATUS_CHOICES,
        widget=forms.Select(attrs={'class': 'form-control'})
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3})
    )

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        self.fields['doctor'].label = 'Assigned doctor'
        if self.user and self.user.is_doctor:
            self.fields['doctor'].queryset = User.objects.filter(pk=self.user.pk)
            self.initial.setdefault('doctor', self.user)

    def clean(self):
        cleaned_data = super().clean()
        if self.user and self.user.is_doctor:
            cleaned_data['doctor'] = self.user
        start_time = cleaned_data.get('start_time')
        end_time = cleaned_data.get('end_time')
        if start_time and end_time and start_time >= end_time:
            raise forms.ValidationError('Start time must be before end time.')
        return cleaned_data
