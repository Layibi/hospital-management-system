(function () {
    'use strict';

    const debounceDelay = 220;
    const pendingSubmissions = new WeakMap();
    const searchInputSelector = [
        'input[type="search"]',
        'input[name="search"]',
        'input[name="q"]',
        'input[name="query"]',
        'input[name="patient_search"]',
        'input[name="diagnosis"]',
        'input[id*="search" i]',
        'input[placeholder*="search" i]'
    ].join(',');

    function getSearchForm(target) {
        if (
            !(target instanceof HTMLInputElement)
            || !target.matches(searchInputSelector)
            || target.hasAttribute('data-live-search-disabled')
        ) {
            return null;
        }

        const form = target.form;
        if (!form || form.method.toLowerCase() !== 'get' || form.hasAttribute('data-live-search-disabled')) {
            return null;
        }
        return form;
    }

    function hasEnabledSearchInput(form) {
        return Array.from(form.querySelectorAll(searchInputSelector)).some(function (input) {
            return !input.hasAttribute('data-live-search-disabled');
        });
    }

    function clearPendingSubmission(form) {
        const timeout = pendingSubmissions.get(form);
        if (timeout) {
            window.clearTimeout(timeout);
            pendingSubmissions.delete(form);
        }
    }

    function submitForm(form) {
        if (typeof form.requestSubmit === 'function') {
            form.requestSubmit();
        } else {
            form.submit();
        }
    }

    function scheduleSubmission(form) {
        clearPendingSubmission(form);
        const timeout = window.setTimeout(function () {
            pendingSubmissions.delete(form);
            submitForm(form);
        }, debounceDelay);
        pendingSubmissions.set(form, timeout);
    }

    document.addEventListener('input', function (event) {
        if (event.isComposing) {
            return;
        }
        const form = getSearchForm(event.target);
        if (form) {
            scheduleSubmission(form);
        }
    });

    document.addEventListener('search', function (event) {
        const form = getSearchForm(event.target);
        if (form) {
            scheduleSubmission(form);
        }
    });

    document.addEventListener('change', function (event) {
        const target = event.target;
        const searchForm = getSearchForm(target);
        if (searchForm) {
            scheduleSubmission(searchForm);
            return;
        }

        if (!(target instanceof HTMLElement)) {
            return;
        }
        const form = target.closest('form[data-live-filter]');
        if (
            form
            && form.method.toLowerCase() === 'get'
            && target.matches('select, input[type="date"]')
        ) {
            scheduleSubmission(form);
        }
    });

    document.addEventListener('keydown', function (event) {
        if (event.key !== 'Enter' || event.isComposing) {
            return;
        }
        const form = getSearchForm(event.target);
        if (form) {
            clearPendingSubmission(form);
        }
    });

    document.addEventListener('submit', function (event) {
        if (event.target instanceof HTMLFormElement) {
            clearPendingSubmission(event.target);
        }
    });

    document.addEventListener('click', function (event) {
        if (!(event.target instanceof Element)) {
            return;
        }
        const resetLink = event.target.closest('a[data-live-search-reset]');
        if (resetLink) {
            const form = resetLink.closest('form');
            if (form) {
                clearPendingSubmission(form);
            }
        }
    });

    document.addEventListener('reset', function (event) {
        const form = event.target;
        if (!(form instanceof HTMLFormElement) || form.method.toLowerCase() !== 'get') {
            return;
        }
        if (!hasEnabledSearchInput(form) || form.hasAttribute('data-live-search-disabled')) {
            return;
        }

        clearPendingSubmission(form);
        window.setTimeout(function () {
            submitForm(form);
        }, 0);
    });
})();
