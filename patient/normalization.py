import re

from django.db.models import Q


def normalize_whitespace(value):
    return ' '.join((value or '').split())


def normalize_name(value):
    return normalize_whitespace(value).casefold()


def patient_name_search_filter(value, first_name_field='first_name', last_name_field='last_name'):
    filters = Q()
    for word in normalize_whitespace(value).split():
        filters &= (
            Q(**{f'{first_name_field}__icontains': word})
            | Q(**{f'{last_name_field}__icontains': word})
        )
    return filters


def normalize_phone(value):
    digits = re.sub(r'\D', '', value or '')
    if not digits:
        return ''

    while digits.startswith('0'):
        digits = digits[1:]
    if digits.startswith('2560'):
        digits = '256' + digits[4:]
    if len(digits) == 9 and digits[0] in '2347':
        digits = '256' + digits
    return digits


def phone_search_key(value):
    digits = normalize_phone(value)
    if digits.startswith('256') and len(digits) >= 10:
        return digits[3:]
    return digits


def find_possible_duplicates(first_name='', last_name='', phone='', date_of_birth=None,
                             exclude_patient_id=None, partial_phone=False, limit=8):
    from patient.models import Patient

    normalized_phone = normalize_phone(phone)
    phone_key = phone_search_key(phone)
    first_key = normalize_name(first_name)
    last_key = normalize_name(last_name)
    filters = Q()

    if normalized_phone:
        if partial_phone and len(phone_key) >= 7:
            filters |= Q(phone_normalized__icontains=phone_key)
        else:
            filters |= Q(phone_normalized=normalized_phone)
    if date_of_birth:
        filters |= Q(date_of_birth=date_of_birth)
    if not filters:
        return []

    candidates = Patient.objects.filter(filters).only(
        'id', 'patient_id', 'first_name', 'last_name', 'phone',
        'phone_normalized', 'date_of_birth',
    )
    if exclude_patient_id:
        candidates = candidates.exclude(pk=exclude_patient_id)

    matches = []
    for patient in candidates.iterator():
        existing_phone = normalize_phone(patient.phone)
        phone_match = bool(normalized_phone and existing_phone == normalized_phone)
        if partial_phone and len(phone_key) >= 7:
            phone_match = existing_phone.endswith(phone_key)

        same_name_and_birth = bool(
            date_of_birth
            and patient.date_of_birth == date_of_birth
            and (
                (
                    normalize_name(patient.first_name) == first_key
                    and normalize_name(patient.last_name) == last_key
                )
                or (
                    normalize_name(patient.first_name) == last_key
                    and normalize_name(patient.last_name) == first_key
                )
            )
        )
        if phone_match or same_name_and_birth:
            matches.append((phone_match, patient))

    matches.sort(key=lambda result: result[0], reverse=True)
    return [patient for _, patient in matches[:limit]]
