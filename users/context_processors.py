from django.db.models import Sum


def payment_confirmation_tasks(request):
    user = request.user
    if not user.is_authenticated or not user.has_payment_access:
        return {}

    resolver_match = getattr(request, 'resolver_match', None)
    if resolver_match is None:
        return {}
    dashboard_views = {
        'admin_dashboard',
        'dashboard',
        'doctor_dashboard',
        'nurse_dashboard',
        'pharmacy_dashboard',
        'receptionist_dashboard',
    }
    if resolver_match.url_name not in dashboard_views:
        return {}

    from lab.models import LabOrder

    pending_orders = LabOrder.objects.filter(
        status=LabOrder.PENDING_PAYMENT,
    ).select_related('patient').prefetch_related(
        'items__test',
    ).annotate(
        total_amount=Sum('items__price_at_order'),
    )
    return {
        'payment_confirmation_orders': pending_orders[:5],
        'payment_confirmation_count': pending_orders.count(),
    }
