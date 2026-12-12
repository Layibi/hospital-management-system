import re

from django import template

register = template.Library()


@register.filter
def doctor_name(value):
    """Render a doctor name with exactly one conventional title."""
    name = str(value or '').strip()
    name = re.sub(r'^(?:dr\.?\s*)+', '', name, flags=re.IGNORECASE).strip()
    return f'Dr. {name}' if name else ''
