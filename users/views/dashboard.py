"""Dashboard views: post-login role redirector and the admin dashboard."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from core.utils import dashboard_url_for_role
from users.analytics import financial_analytics, financial_chart_data, hospital_analytics
from users.decorators import admin_required


@login_required
def dashboard(request):
    """Main dashboard view after login; redirects based on user role."""
    return redirect(dashboard_url_for_role(request.user.role))


@admin_required
def admin_dashboard(request):
    """Dashboard view for administrators with hospital-wide analytics."""
    return render(request, 'users/admin_dashboard.html', hospital_analytics())


@login_required
def financial_overview(request):
    """Provide financial summaries only to profiles explicitly allowed to view them."""
    if not request.user.has_finance_access:
        raise PermissionDenied
    period_options = (
        (7, '1 Week'),
        (30, '30 Days'),
        (90, '90 Days'),
        (180, '6 Months'),
        (365, '1 Year'),
    )
    try:
        selected_days = int(request.GET.get('period', '30'))
    except (TypeError, ValueError):
        selected_days = 30
    if selected_days not in {days for days, _ in period_options}:
        selected_days = 30
    return render(
        request,
        'users/financial_overview.html',
        {
            'finance': financial_analytics(days=selected_days),
            'chart_data': financial_chart_data(days=selected_days),
            'period_options': period_options,
            'selected_days': selected_days,
        },
    )
