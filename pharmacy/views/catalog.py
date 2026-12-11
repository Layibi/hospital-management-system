from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from pharmacy.forms import CategoryForm, ManufacturerForm
from pharmacy.models import Category, Manufacturer
from users.decorators import pharmacist_required


@pharmacist_required
def medicine_category_list(request):
    search_query = request.GET.get('search', '').strip()
    categories = Category.objects.filter(type=Category.MEDICINE)
    if search_query:
        categories = categories.filter(
            Q(name__icontains=search_query) | Q(description__icontains=search_query)
        )

    page_obj = Paginator(categories, 15).get_page(request.GET.get('page'))
    return render(request, 'pharmacy/category_list.html', {
        'page_obj': page_obj,
        'search_query': search_query,
        'active_tab': 'medicine_categories',
    })


@pharmacist_required
def add_medicine_category(request):
    form = CategoryForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        category = form.save(commit=False)
        category.type = Category.MEDICINE
        category.save()
        messages.success(request, f'Medicine category "{category.name}" added.')
        return redirect('medicine_category_list')

    return render(request, 'pharmacy/category_form.html', {
        'form': form,
        'page_title': 'Add Medicine Category',
        'active_tab': 'medicine_categories',
    })


@pharmacist_required
def edit_medicine_category(request, pk):
    category = get_object_or_404(Category, pk=pk, type=Category.MEDICINE)
    form = CategoryForm(request.POST or None, instance=category)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Medicine category "{category.name}" updated.')
        return redirect('medicine_category_list')

    return render(request, 'pharmacy/category_form.html', {
        'form': form,
        'page_title': 'Edit Medicine Category',
        'active_tab': 'medicine_categories',
    })


@pharmacist_required
def manufacturer_list(request):
    search_query = request.GET.get('search', '').strip()
    manufacturers = Manufacturer.objects.all()
    if search_query:
        manufacturers = manufacturers.filter(
            Q(name__icontains=search_query) | Q(country__icontains=search_query)
        )

    page_obj = Paginator(manufacturers, 15).get_page(request.GET.get('page'))
    return render(request, 'pharmacy/manufacturer_list.html', {
        'page_obj': page_obj,
        'search_query': search_query,
        'active_tab': 'manufacturers',
    })


@pharmacist_required
def add_manufacturer(request):
    form = ManufacturerForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        manufacturer = form.save()
        messages.success(request, f'Manufacturer "{manufacturer.name}" added.')
        return redirect('manufacturer_list')

    return render(request, 'pharmacy/manufacturer_form.html', {
        'form': form,
        'page_title': 'Add Manufacturer',
        'active_tab': 'manufacturers',
    })


@pharmacist_required
def edit_manufacturer(request, pk):
    manufacturer = get_object_or_404(Manufacturer, pk=pk)
    form = ManufacturerForm(request.POST or None, instance=manufacturer)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Manufacturer "{manufacturer.name}" updated.')
        return redirect('manufacturer_list')

    return render(request, 'pharmacy/manufacturer_form.html', {
        'form': form,
        'page_title': 'Edit Manufacturer',
        'active_tab': 'manufacturers',
    })
