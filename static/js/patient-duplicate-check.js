(function () {
    'use strict';

    const debounceDelay = 250;
    const pendingChecks = new WeakMap();
    const activeRequests = new WeakMap();

    function getPatientFields(form) {
        return {
            firstName: form.elements.namedItem('first_name'),
            lastName: form.elements.namedItem('last_name'),
            phone: form.elements.namedItem('phone'),
            dateOfBirth: form.elements.namedItem('date_of_birth')
        };
    }

    function clearPendingCheck(form) {
        const timeout = pendingChecks.get(form);
        if (timeout) {
            window.clearTimeout(timeout);
            pendingChecks.delete(form);
        }
        const controller = activeRequests.get(form);
        if (controller) {
            controller.abort();
            activeRequests.delete(form);
        }
    }

    function showWarning(form, message, isError) {
        const warning = form.querySelector('[data-patient-duplicate-warning]');
        if (!warning) {
            return;
        }
        warning.classList.toggle('alert-danger', Boolean(isError));
        warning.classList.toggle('alert-warning', !isError);
        warning.replaceChildren();
        const text = document.createElement('div');
        text.textContent = message;
        warning.appendChild(text);
        warning.hidden = false;
    }

    function addPatientMatch(form, warning, patient) {
        const row = document.createElement('div');
        row.className = 'd-flex flex-wrap justify-content-between align-items-center gap-2 mt-2';

        const details = document.createElement('span');
        details.textContent = [
            patient.patient_id,
            patient.name,
            patient.phone ? `Phone ${patient.phone}` : '',
            patient.date_of_birth
                ? `DOB ${patient.date_of_birth}`
                : patient.age_group ? `Age group ${patient.age_group}` : ''
        ].filter(Boolean).join(' · ');

        const selectButton = document.createElement('button');
        selectButton.type = 'button';
        selectButton.className = 'btn btn-sm btn-outline-primary';
        selectButton.textContent = 'Select Existing Patient';
        selectButton.dataset.selectExistingId = patient.id;

        row.append(details, selectButton);
        warning.appendChild(row);
    }

    function showMatches(form, patients) {
        const warning = form.querySelector('[data-patient-duplicate-warning]');
        if (!warning) {
            return;
        }
        warning.replaceChildren();
        warning.classList.remove('alert-danger');
        warning.classList.add('alert-warning');

        const heading = document.createElement('strong');
        heading.textContent = 'Possible existing patient';
        warning.appendChild(heading);
        patients.forEach(function (patient) {
            addPatientMatch(form, warning, patient);
        });

        const continueButton = document.createElement('button');
        continueButton.type = 'button';
        continueButton.className = 'btn btn-sm btn-outline-secondary mt-2';
        continueButton.textContent = 'Register as a new patient';
        continueButton.setAttribute('data-confirm-possible-duplicate', '');
        warning.appendChild(continueButton);
        warning.hidden = false;
    }

    function checkForMatches(form) {
        const fields = getPatientFields(form);
        const firstName = fields.firstName ? fields.firstName.value.trim() : '';
        const lastName = fields.lastName ? fields.lastName.value.trim() : '';
        const phone = fields.phone ? fields.phone.value.trim() : '';
        const dateOfBirth = fields.dateOfBirth ? fields.dateOfBirth.value : '';
        const phoneDigits = phone.replace(/\D/g, '').replace(/^0+/, '');
        const hasSearchablePhone = phoneDigits.length >= 7;
        const hasNameAndBirth = Boolean(firstName && lastName && dateOfBirth);
        const warning = form.querySelector('[data-patient-duplicate-warning]');

        if (!hasSearchablePhone && !hasNameAndBirth) {
            if (warning) {
                warning.hidden = true;
                warning.replaceChildren();
            }
            return;
        }

        const url = new URL(form.dataset.duplicateCheckUrl, window.location.origin);
        url.search = new URLSearchParams({
            first_name: firstName,
            last_name: lastName,
            phone: hasSearchablePhone ? phone : '',
            date_of_birth: dateOfBirth
        }).toString();
        const controller = new AbortController();
        activeRequests.set(form, controller);

        fetch(url, {
            method: 'GET',
            headers: { 'Accept': 'application/json' },
            credentials: 'same-origin',
            signal: controller.signal
        })
            .then(function (response) {
                if (!response.ok) {
                    throw new Error('Duplicate check failed with status ' + response.status);
                }
                return response.json();
            })
            .then(function (data) {
                if (controller.signal.aborted) {
                    return;
                }
                if (data.results.length) {
                    showMatches(form, data.results);
                } else if (warning) {
                    warning.hidden = true;
                    warning.replaceChildren();
                }
            })
            .catch(function (error) {
                if (error.name === 'AbortError') {
                    return;
                }
                console.error('Unable to check for existing patients:', error);
                showWarning(form, 'Unable to check for possible existing patients. You can still continue.', true);
            })
            .finally(function () {
                if (activeRequests.get(form) === controller) {
                    activeRequests.delete(form);
                }
            });
    }

    function scheduleCheck(form) {
        clearPendingCheck(form);
        const timeout = window.setTimeout(function () {
            pendingChecks.delete(form);
            checkForMatches(form);
        }, debounceDelay);
        pendingChecks.set(form, timeout);
    }

    document.addEventListener('input', function (event) {
        if (!(event.target instanceof HTMLInputElement)) {
            return;
        }
        const form = event.target.closest('form[data-patient-duplicate-check]');
        if (form && ['first_name', 'last_name', 'phone', 'date_of_birth'].includes(event.target.name)) {
            scheduleCheck(form);
        }
    });

    document.addEventListener('change', function (event) {
        if (!(event.target instanceof HTMLInputElement)) {
            return;
        }
        const form = event.target.closest('form[data-patient-duplicate-check]');
        if (form && ['first_name', 'last_name', 'phone', 'date_of_birth'].includes(event.target.name)) {
            scheduleCheck(form);
        }
    });

    document.addEventListener('click', function (event) {
        if (!(event.target instanceof Element)) {
            return;
        }
        const selectButton = event.target.closest('[data-select-existing-id]');
        const form = selectButton && selectButton.closest('form[data-patient-duplicate-check]');
        if (form && selectButton) {
            const patientId = selectButton.dataset.selectExistingId;
            const url = new URL(form.dataset.existingPatientUrl, window.location.origin);
            if (form.dataset.existingPatientMode === 'front-desk') {
                url.searchParams.set('patient_id', patientId);
                url.hash = 'appointment-booking';
            } else {
                url.pathname = url.pathname.replace(/\/0\/?$/, `/${encodeURIComponent(patientId)}/`);
            }
            window.location.assign(url.href);
            return;
        }

        const confirmButton = event.target.closest('[data-confirm-possible-duplicate]');
        const confirmForm = confirmButton && confirmButton.closest('form[data-patient-duplicate-check]');
        if (confirmForm) {
            const confirmation = confirmForm.elements.namedItem('confirm_possible_duplicate');
            if (confirmation) {
                confirmation.value = 'true';
            }
            if (typeof confirmForm.requestSubmit === 'function') {
                confirmForm.requestSubmit();
            } else {
                confirmForm.submit();
            }
        }
    });

    document.addEventListener('submit', function (event) {
        const form = event.target;
        if (!(form instanceof HTMLFormElement) || !form.hasAttribute('data-disable-on-submit')) {
            return;
        }
        form.querySelectorAll('button[type="submit"], input[type="submit"]').forEach(function (button) {
            button.disabled = true;
            if (button instanceof HTMLButtonElement) {
                button.textContent = 'Saving...';
            } else {
                button.value = 'Saving...';
            }
        });
    });

    document.addEventListener('DOMContentLoaded', function () {
        document.querySelectorAll('form[data-patient-duplicate-check]').forEach(function (form) {
            scheduleCheck(form);
        });
    });
})();
