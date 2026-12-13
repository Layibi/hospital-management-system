from django.shortcuts import render, get_object_or_404, redirect
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.core.mail import send_mail
from django.conf import settings
from website.models import AppointmentInquiry, ContactInquiry, Blog, BlogSubscription, BlogComment
from website.forms import BlogForm, BlogSubscriptionForm, BlogCommentForm
from patient.normalization import normalize_phone
from users.models import User
import os
import uuid


def _submission_key(request):
    try:
        return uuid.UUID(request.POST.get('submission_key', ''))
    except (TypeError, ValueError, AttributeError):
        return None


def index(request):
    return render(request, 'website/index.html')


def about(request):
    return render(request, 'website/about.html')


def contact(request):
    if request.method == 'POST':
        submission_key = _submission_key(request)
        if not submission_key:
            return render(request, 'website/contact.html', {
                'error_message': 'This form expired. Please submit it again.',
                'submission_key': uuid.uuid4(),
            })
        existing = ContactInquiry.objects.filter(submission_key=submission_key).first()
        if existing:
            return render(request, 'website/contact.html', {
                'success_message': f'Your message has already been received. We will contact you soon at {existing.email}.',
                'submission_key': uuid.uuid4(),
            })

        # Get form data
        name = request.POST.get('name')
        email = request.POST.get('email')
        phone = request.POST.get('phone')
        subject = request.POST.get('subject')
        message = request.POST.get('message')
        
        # Validate required fields
        if not all([name, email, phone, subject, message]):
            context = {
                'error_message': 'Please fill in all required fields.',
                'submission_key': submission_key,
            }
            return render(request, 'website/contact.html', context)
        if not normalize_phone(phone):
            return render(request, 'website/contact.html', {
                'error_message': 'Enter a valid phone number.',
                'submission_key': submission_key,
            })
        
        try:
            # Create the contact inquiry
            contact_inquiry = ContactInquiry(
                name=name,
                email=email,
                phone=phone,
                submission_key=submission_key,
                subject=subject,
                message=message
            )
            try:
                contact_inquiry.save()
            except IntegrityError:
                existing = ContactInquiry.objects.filter(submission_key=submission_key).first()
                if not existing:
                    raise
                return render(request, 'website/contact.html', {
                    'success_message': f'Your message has already been received. We will contact you soon at {existing.email}.',
                    'submission_key': uuid.uuid4(),
                })
            
            success_message = f'Your message has been sent successfully! We will contact you soon at {email}.'
            context = {
                'success_message': success_message,
                'submission_key': uuid.uuid4(),
            }
            return render(request, 'website/contact.html', context)
            
        except Exception as e:
            context = {
                'error_message': 'There was an error sending your message. Please try again.',
                'submission_key': submission_key,
            }
            return render(request, 'website/contact.html', context)
    
    return render(request, 'website/contact.html', {'submission_key': uuid.uuid4()})


def doctors(request):
    return render(request, 'website/doctors.html')


def service(request):
    return render(request, 'website/service.html')


def login_view(request):
    # This will eventually point to the main Django login
    return render(request, 'users/login.html')


def appointment(request):
    # 'website/appointment.html' does not exist; the inquiry page is the booking form
    return redirect('website:appointment_inquiry')


def appointment_inquiry(request):
    # Get all doctors for the form
    from users.models import User
    doctors = User.objects.filter(role='DOCTOR').order_by('first_name', 'last_name')
    
    if request.method == 'POST':
        submission_key = _submission_key(request)
        if not submission_key:
            return render(request, 'website/appointment_inquiry.html', {
                'error_message': 'This form expired. Please submit it again.',
                'doctors': doctors,
                'submission_key': uuid.uuid4(),
            })
        existing = AppointmentInquiry.objects.filter(submission_key=submission_key).first()
        if existing:
            return render(request, 'website/appointment_inquiry.html', {
                'success_message': f'Your appointment inquiry has already been received. We will contact you soon at {existing.email}.',
                'doctors': doctors,
                'submission_key': uuid.uuid4(),
            })

        # Get form data
        name = request.POST.get('name')
        email = request.POST.get('email')
        phone = request.POST.get('phone')
        department = request.POST.get('department')
        preferred_doctor_id = request.POST.get('preferred_doctor')
        message = request.POST.get('message')
        preferred_date = request.POST.get('preferred_date')
        
        # Validate required fields
        if not all([name, email, phone, department, message, preferred_date]):
            context = {
                'error_message': 'Please fill in all required fields.',
                'doctors': doctors,
                'submission_key': submission_key,
            }
            return render(request, 'website/appointment_inquiry.html', context)
        if not normalize_phone(phone):
            return render(request, 'website/appointment_inquiry.html', {
                'error_message': 'Enter a valid phone number.',
                'doctors': doctors,
                'submission_key': submission_key,
            })
        
        try:
            # Get preferred doctor if selected
            preferred_doctor = None
            if preferred_doctor_id:
                try:
                    preferred_doctor = User.objects.get(id=preferred_doctor_id, role='DOCTOR')
                except User.DoesNotExist:
                    preferred_doctor = None
            
            # Create the inquiry
            inquiry = AppointmentInquiry(
                name=name,
                email=email,
                phone=phone,
                submission_key=submission_key,
                department=department,
                preferred_doctor=preferred_doctor,
                message=message,
                preferred_date=preferred_date
            )
            
            # Handle file upload if present
            if 'health_records' in request.FILES:
                uploaded_file = request.FILES['health_records']
                
                # Validate file size (5MB limit)
                if uploaded_file.size > 5 * 1024 * 1024:  # 5MB in bytes
                    context = {
                        'error_message': 'File size must be less than 5MB. Please choose a smaller file.',
                        'doctors': doctors,
                        'submission_key': submission_key,
                    }
                    return render(request, 'website/appointment_inquiry.html', context)
                
                # Validate file type
                allowed_extensions = ['.pdf', '.doc', '.docx', '.jpg', '.jpeg', '.png']
                file_extension = os.path.splitext(uploaded_file.name)[1].lower()
                
                if file_extension not in allowed_extensions:
                    context = {
                        'error_message': 'Invalid file type. Please upload PDF, DOC, DOCX, JPG, or PNG files only.',
                        'doctors': doctors,
                        'submission_key': submission_key,
                    }
                    return render(request, 'website/appointment_inquiry.html', context)
                
                # Assign the file to the inquiry
                inquiry.health_records = uploaded_file
            
            # Save the inquiry
            try:
                inquiry.save()
            except IntegrityError:
                existing = AppointmentInquiry.objects.filter(submission_key=submission_key).first()
                if not existing:
                    raise
                return render(request, 'website/appointment_inquiry.html', {
                    'success_message': f'Your appointment inquiry has already been received. We will contact you soon at {existing.email}.',
                    'doctors': doctors,
                    'submission_key': uuid.uuid4(),
                })
            
            success_message = f'Your appointment inquiry has been submitted successfully! We will contact you soon at {email}.'
            if inquiry.health_records:
                success_message += f' Your health record "{inquiry.health_records.name}" has been uploaded successfully.'
            
            context = {
                'success_message': success_message,
                'doctors': doctors,
                'submission_key': uuid.uuid4(),
            }
            return render(request, 'website/appointment_inquiry.html', context)
            
        except Exception as e:
            context = {
                'error_message': 'There was an error submitting your inquiry. Please try again.',
                'doctors': doctors,
                'submission_key': submission_key,
            }
            return render(request, 'website/appointment_inquiry.html', context)
    
    context = {
        'doctors': doctors,
        'submission_key': uuid.uuid4(),
    }
    return render(request, 'website/appointment_inquiry.html', context)
