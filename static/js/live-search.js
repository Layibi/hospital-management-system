(function () {
    'use strict';

    const debounceDelay = 220;
    const pendingSubmissions = new WeakMap();
    const pendingRequests = new WeakMap();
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

    function cancelPendingRequest(form) {
        const controller = pendingRequests.get(form);
        if (controller) {
            controller.abort();
            pendingRequests.delete(form);
        }
    }

    function submitForm(form) {
        if (typeof form.requestSubmit === 'function') {
            form.requestSubmit();
        } else {
            form.submit();
        }
    }

    function searchUrl(form) {
        const action = form.getAttribute('action') || window.location.pathname;
        const url = new URL(action, window.location.origin);
        url.search = new URLSearchParams(new FormData(form)).toString();
        return url;
    }

    function setSearchStatus(form, message, isError) {
        let status = form.querySelector('[data-live-search-status]');
        if (!status && message) {
            status = document.createElement('div');
            status.setAttribute('data-live-search-status', '');
            status.setAttribute('role', 'status');
            status.setAttribute('aria-live', 'polite');
            status.className = 'small mt-2';
            form.insertAdjacentElement('afterend', status);
        }
        if (!status) {
            return;
        }
        status.textContent = message;
        status.classList.toggle('text-danger', Boolean(isError));
        status.classList.toggle('text-muted', Boolean(message) && !isError);
    }

    function findSearchInput(details) {
        if (!details) {
            return null;
        }
        if (details.id) {
            const inputById = document.getElementById(details.id);
            if (inputById instanceof HTMLInputElement) {
                return inputById;
            }
        }
        return Array.from(document.querySelectorAll('input')).find(function (input) {
            return input.name === details.name && input.type === details.type;
        }) || null;
    }

    function getCurrentForm(form, details) {
        if (form.isConnected) {
            return form;
        }
        const input = findSearchInput(details);
        return input ? input.form : null;
    }

    function submitLiveSearch(form) {
        if (!form.hasAttribute('data-live-ajax') && !hasEnabledSearchInput(form)) {
            submitForm(form);
            return;
        }

        const selector = form.getAttribute('data-live-results') || '.main-content';
        const currentResults = selector && document.querySelector(selector);
        if (!currentResults) {
            setSearchStatus(form, 'Search results could not be updated. Please try again.', true);
            console.error('Live search results container was not found:', selector);
            return;
        }

        const searchInput = form.querySelector(searchInputSelector);
        const canRestoreSelection = searchInput
            && ['text', 'search', 'tel', 'url', 'password'].includes(searchInput.type);
        const focusDetails = searchInput ? {
            id: searchInput.id,
            name: searchInput.name,
            type: searchInput.type,
            focused: document.activeElement === searchInput,
            selectionStart: canRestoreSelection ? searchInput.selectionStart : null,
            selectionEnd: canRestoreSelection ? searchInput.selectionEnd : null,
            selectionDirection: canRestoreSelection ? searchInput.selectionDirection : null
        } : null;
        cancelPendingRequest(form);
        const controller = new AbortController();
        pendingRequests.set(form, controller);
        const url = searchUrl(form);
        if (!url.hash) {
            url.hash = window.location.hash;
        }
        form.setAttribute('aria-busy', 'true');
        setSearchStatus(form, 'Updating results...', false);

        fetch(url, {
            method: 'GET',
            headers: {
                'Accept': 'text/html'
            },
            credentials: 'same-origin',
            signal: controller.signal
        })
            .then(function (response) {
                if (response.redirected) {
                    window.location.assign(response.url);
                    return null;
                }
                if (!response.ok) {
                    throw new Error('Search request failed with status ' + response.status);
                }
                return response.text();
            })
            .then(function (html) {
                if (controller.signal.aborted || html === null) {
                    return;
                }
                const parsed = new DOMParser().parseFromString(html, 'text/html');
                const updatedResults = parsed.querySelector(selector);
                if (!updatedResults) {
                    throw new Error('Search response did not contain the results container.');
                }
                document.dispatchEvent(new CustomEvent('site-live-search:response', {
                    detail: {
                        form: form,
                        document: parsed
                    }
                }));

                const restoreFocus = focusDetails
                    && focusDetails.focused
                    && (document.activeElement === searchInput || document.activeElement === document.body);
                currentResults.innerHTML = updatedResults.innerHTML;
                window.history.replaceState(null, '', url.pathname + url.search + url.hash);
                const restoredInput = findSearchInput(focusDetails);
                const currentForm = getCurrentForm(form, focusDetails);
                if (restoreFocus && restoredInput) {
                    restoredInput.focus({ preventScroll: true });
                    if (
                        ['text', 'search', 'tel', 'url', 'password'].includes(restoredInput.type)
                        && focusDetails.selectionStart !== null
                        && focusDetails.selectionEnd !== null
                    ) {
                        restoredInput.setSelectionRange(
                            focusDetails.selectionStart,
                            focusDetails.selectionEnd,
                            focusDetails.selectionDirection
                        );
                    }
                }
                if (currentForm) {
                    setSearchStatus(currentForm, '', false);
                }
            })
            .catch(function (error) {
                if (error.name === 'AbortError') {
                    return;
                }
                console.error('Unable to update live search results:', error);
                const currentForm = getCurrentForm(form, focusDetails);
                if (currentForm) {
                    setSearchStatus(currentForm, 'Unable to update results. Check your connection and try again.', true);
                }
            })
            .finally(function () {
                if (pendingRequests.get(form) === controller) {
                    pendingRequests.delete(form);
                    const currentForm = getCurrentForm(form, focusDetails);
                    if (currentForm) {
                        currentForm.removeAttribute('aria-busy');
                    }
                }
            });
    }

    function scheduleSubmission(form) {
        clearPendingSubmission(form);
        cancelPendingRequest(form);
        const timeout = window.setTimeout(function () {
            pendingSubmissions.delete(form);
            submitLiveSearch(form);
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

    document.addEventListener('click', function (event) {
        if (!(event.target instanceof Element)) {
            return;
        }
        const clearButton = event.target.closest('button[data-live-search-clear]');
        const form = clearButton && clearButton.closest('form[data-live-ajax]');
        if (!form) {
            return;
        }

        const input = form.querySelector(searchInputSelector);
        if (!input) {
            return;
        }
        input.value = '';
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.focus();
        if (typeof input.setSelectionRange === 'function') {
            input.setSelectionRange(0, 0);
        }
        scheduleSubmission(form);
    });

    document.addEventListener('submit', function (event) {
        if (event.target instanceof HTMLFormElement) {
            clearPendingSubmission(event.target);
            if (
                event.target.method.toLowerCase() === 'get'
                && (event.target.hasAttribute('data-live-ajax') || hasEnabledSearchInput(event.target))
            ) {
                event.preventDefault();
                cancelPendingRequest(event.target);
                submitLiveSearch(event.target);
            }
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
