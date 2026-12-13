(function () {
    'use strict';

    const debounceDelay = 220;
    const requestStates = new WeakMap();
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

    function normalize(value) {
        return (value || '').replace(/\s+/g, ' ').trim();
    }

    function makeSearchUrl(form, input) {
        const action = form.getAttribute('action') || window.location.pathname;
        const url = new URL(action, window.location.origin);
        const params = new URLSearchParams(new FormData(form));
        params.delete('page');
        if (input.name) {
            params.set(input.name, input.value.trim());
        }
        url.search = params.toString();
        return url;
    }

    function getWrapper(input) {
        const anchor = input.closest('.input-group') || input;
        let wrapper = anchor.parentElement;
        if (!wrapper || !wrapper.classList.contains('site-typeahead')) {
            wrapper = document.createElement('div');
            wrapper.className = 'site-typeahead';
            anchor.parentNode.insertBefore(wrapper, anchor);
            wrapper.appendChild(anchor);
        }
        return wrapper;
    }

    function resultNodes(parsed, selector) {
        if (selector) {
            return Array.from(parsed.querySelectorAll(selector));
        }
        const explicitlyMarked = Array.from(parsed.querySelectorAll('[data-typeahead-option]'));
        if (explicitlyMarked.length) {
            return explicitlyMarked;
        }
        return Array.from(parsed.querySelectorAll(
            'tbody tr, .mobile-record-card, .inquiry-card, .patient-result, [data-search-result]'
        ));
    }

    function findMatchingValue(node, query) {
        const marked = node.getAttribute('data-typeahead-value');
        if (marked) {
            return normalize(marked);
        }
        if (node.matches('option')) {
            return normalize(node.textContent);
        }

        const cells = Array.from(node.querySelectorAll('td'));
        const candidates = cells.length
            ? cells
            : Array.from(node.querySelectorAll(
                '[data-typeahead-value], h1, h2, h3, h4, h5, h6, strong, .record-primary, .record-meta, p, span, div'
            ));

        const match = candidates
            .map(function (element) {
                return normalize(element.textContent);
            })
            .filter(function (text) {
                return text && text.toLocaleLowerCase().includes(query.toLocaleLowerCase());
            })
            .sort(function (left, right) {
                return left.length - right.length;
            })[0];

        return match || '';
    }

    function collectHtmlSuggestions(parsed, query, selector) {
        const seen = new Set();
        return resultNodes(parsed, selector).reduce(function (items, node) {
            const value = findMatchingValue(node, query);
            const searchableText = normalize(
                node.getAttribute('data-test-search')
                || node.getAttribute('data-search')
                || node.textContent
            );
            if (
                selector
                && !value.toLocaleLowerCase().includes(query.toLocaleLowerCase())
                && !searchableText.toLocaleLowerCase().includes(query.toLocaleLowerCase())
            ) {
                return items;
            }
            const key = value.toLocaleLowerCase();
            if (!value || seen.has(key)) {
                return items;
            }
            seen.add(key);
            items.push({
                value: value,
                label: normalize(node.getAttribute('data-typeahead-label')) || value,
                detail: normalize(node.textContent).replace(value, '').slice(0, 110)
            });
            return items;
        }, []).slice(0, 8);
    }

    function ensureMenu(input) {
        let menu = input._siteTypeaheadMenu;
        if (menu) {
            return menu;
        }
        const wrapper = getWrapper(input);
        menu = document.createElement('div');
        menu.className = 'site-typeahead-menu';
        menu.id = 'site-typeahead-' + Math.random().toString(36).slice(2);
        menu.setAttribute('role', 'listbox');
        menu.hidden = true;
        wrapper.appendChild(menu);
        input._siteTypeaheadMenu = menu;
        input.setAttribute('aria-autocomplete', 'list');
        input.setAttribute('aria-controls', menu.id);
        input.setAttribute('aria-expanded', 'false');
        return menu;
    }

    function closeMenu(input) {
        const menu = input._siteTypeaheadMenu;
        if (menu) {
            menu.hidden = true;
            menu.replaceChildren();
        }
        input.setAttribute('aria-expanded', 'false');
        input._siteTypeaheadActive = -1;
    }

    function render(input, items, message) {
        const menu = ensureMenu(input);
        menu.replaceChildren();
        input._siteTypeaheadItems = items;
        input._siteTypeaheadActive = -1;

        if (message) {
            const status = document.createElement('div');
            status.className = 'site-typeahead-message';
            status.setAttribute('role', 'status');
            status.textContent = message;
            menu.appendChild(status);
        } else if (!items.length) {
            const empty = document.createElement('div');
            empty.className = 'site-typeahead-message';
            empty.setAttribute('role', 'status');
            empty.textContent = 'No matching results';
            menu.appendChild(empty);
        } else {
            items.forEach(function (item, index) {
                const option = document.createElement('button');
                option.type = 'button';
                option.className = 'site-typeahead-option';
                option.setAttribute('role', 'option');
                option.setAttribute('aria-selected', 'false');
                option.addEventListener('mousedown', function (event) {
                    event.preventDefault();
                });
                if (input.dataset.typeaheadSelectUrl && item.id !== undefined) {
                    const heading = document.createElement('span');
                    heading.className = 'site-typeahead-option-heading';
                    const label = document.createElement('span');
                    label.textContent = item.label;
                    const selectAction = document.createElement('span');
                    selectAction.className = 'site-typeahead-select-action';
                    selectAction.textContent = 'Select';
                    heading.append(label, selectAction);
                    option.appendChild(heading);
                } else {
                    option.textContent = item.label;
                }
                if (item.detail && item.detail !== item.label) {
                    const detail = document.createElement('span');
                    detail.className = 'site-typeahead-detail';
                    detail.textContent = item.detail;
                    option.appendChild(detail);
                }
                option.addEventListener('mouseenter', function () {
                    setActive(input, index);
                });
                option.addEventListener('click', function () {
                    choose(input, item);
                });
                menu.appendChild(option);
            });
        }

        menu.hidden = false;
        input.setAttribute('aria-expanded', 'true');
    }

    function choose(input, item) {
        if (input.dataset.typeaheadSelectUrl && item.id !== undefined) {
            const destination = input.dataset.typeaheadSelectUrl
                .replace('{id}', encodeURIComponent(item.id))
                .replace('{query}', encodeURIComponent(input.value.trim()));
            window.location.assign(destination);
            return;
        }
        input.value = item.value;
        closeMenu(input);
        input.focus({ preventScroll: true });
        if (input.form && input.form.hasAttribute('data-live-ajax')) {
            input.dispatchEvent(new Event('input', { bubbles: true }));
        }
    }

    function setActive(input, index) {
        const menu = input._siteTypeaheadMenu;
        const options = menu ? Array.from(menu.querySelectorAll('[role="option"]')) : [];
        if (!options.length) {
            return;
        }
        const activeIndex = (index + options.length) % options.length;
        input._siteTypeaheadActive = activeIndex;
        options.forEach(function (option, optionIndex) {
            const active = optionIndex === activeIndex;
            option.setAttribute('aria-selected', active ? 'true' : 'false');
            if (active) {
                option.scrollIntoView({ block: 'nearest' });
            }
        });
    }

    function cancelRequest(input) {
        const state = requestStates.get(input);
        if (state && state.controller) {
            state.controller.abort();
        }
        if (state && state.timer) {
            window.clearTimeout(state.timer);
        }
    }

    function fetchSuggestions(input) {
        cancelRequest(input);
        const query = input.value.trim();
        if (!query) {
            closeMenu(input);
            return;
        }

        if (input.dataset.typeaheadLocalResults) {
            render(input, collectHtmlSuggestions(
                document,
                query,
                input.dataset.typeaheadLocalResults
            ), '');
            return;
        }

        const form = input.form;
        if (!form || form.method.toLowerCase() !== 'get') {
            return;
        }

        const state = { timer: null, controller: null };
        requestStates.set(input, state);
        state.timer = window.setTimeout(function () {
            state.controller = new AbortController();
            const endpoint = input.dataset.typeaheadUrl;
            const url = endpoint
                ? new URL(endpoint, window.location.origin)
                : makeSearchUrl(form, input);

            if (endpoint) {
                const params = new URLSearchParams(new FormData(form));
                params.delete('page');
                params.forEach(function (value, key) {
                    if (key !== input.name && key !== 'page') {
                        url.searchParams.set(key, value);
                    }
                });
                url.searchParams.set(input.dataset.typeaheadQueryParam || 'query', query);
            }

            render(input, [], 'Searching…');
            fetch(url, {
                method: 'GET',
                headers: { 'Accept': endpoint ? 'application/json' : 'text/html' },
                credentials: 'same-origin',
                signal: state.controller.signal
            })
                .then(function (response) {
                    if (response.redirected) {
                        window.location.assign(response.url);
                        throw new Error('Search session expired or access changed.');
                    }
                    if (!response.ok) {
                        throw new Error('Search request failed with status ' + response.status);
                    }
                    return endpoint ? response.json() : response.text();
                })
                .then(function (response) {
                    if (requestStates.get(input) !== state) {
                        return;
                    }
                    const items = endpoint
                        ? (response.results || []).map(function (result) {
                            const patientDetails = [
                                result.patient_id,
                                result.phone,
                                result.date_of_birth ? 'DOB ' + result.date_of_birth : result.age_group
                            ].filter(Boolean);
                            const detail = patientDetails.length
                                ? patientDetails.join(' · ')
                                : result.text && result.name
                                    ? result.text.replace(result.name, '').replace(/^\s*[·-]\s*/, '').trim()
                                    : '';
                            return {
                                id: result.id,
                                value: result.name || result.text || '',
                                label: result.name || result.text || '',
                                detail: detail
                            };
                        }).filter(function (item) { return item.value; })
                        : collectHtmlSuggestions(new DOMParser().parseFromString(response, 'text/html'), query);
                    render(input, items, '');
                })
                .catch(function (error) {
                    if (error.name === 'AbortError') {
                        return;
                    }
                    console.error('Unable to load search suggestions:', error);
                    render(input, [], 'Suggestions are unavailable. Press Enter to search.');
                });
        }, debounceDelay);
    }

    function initialize(input) {
        if (input.dataset.siteTypeaheadInitialized === 'true') {
            return;
        }
        const form = input.form;
        const hasLocalResults = Boolean(input.dataset.typeaheadLocalResults);
        if ((!form || form.method.toLowerCase() !== 'get') && !hasLocalResults) {
            return;
        }
        input.dataset.siteTypeaheadInitialized = 'true';
        ensureMenu(input);

        if (form && !form.hasAttribute('data-live-ajax')) {
            input.setAttribute('data-live-search-disabled', '');
        }

        function handleInput(event) {
            if (!event.isComposing) {
                if (!form || !form.hasAttribute('data-live-ajax') || input.dataset.typeaheadUrl) {
                    fetchSuggestions(input);
                }
            }
        }
        input.addEventListener('input', handleInput);
        input.addEventListener('search', handleInput);
        if (
            input.dataset.typeaheadSubmitSearch
            && form
            && form.method.toLowerCase() === 'get'
        ) {
            form.addEventListener('submit', function (event) {
                event.preventDefault();
                fetchSuggestions(input);
            });
        }
        input.addEventListener('focus', function () {
            if (input.value.trim()) {
                if (!form || form.method.toLowerCase() !== 'get') {
                    render(input, collectHtmlSuggestions(
                        document,
                        input.value.trim(),
                        input.dataset.typeaheadLocalResults
                    ), '');
                } else if (form.hasAttribute('data-live-ajax') && !input.dataset.typeaheadUrl) {
                    render(input, collectHtmlSuggestions(document, input.value.trim()), '');
                } else {
                    fetchSuggestions(input);
                }
            }
        });
        input.addEventListener('keydown', function (event) {
            const items = input._siteTypeaheadItems || [];
            if (event.key === 'ArrowDown' && items.length) {
                event.preventDefault();
                setActive(input, input._siteTypeaheadActive + 1);
            } else if (event.key === 'ArrowUp' && items.length) {
                event.preventDefault();
                setActive(input, input._siteTypeaheadActive <= 0
                    ? items.length - 1
                    : input._siteTypeaheadActive - 1);
            } else if (event.key === 'Enter' && input._siteTypeaheadActive >= 0) {
                event.preventDefault();
                choose(input, items[input._siteTypeaheadActive]);
            } else if (event.key === 'Escape') {
                closeMenu(input);
            }
        });
        if (input.dataset.typeaheadUrl && input.value.trim()) {
            fetchSuggestions(input);
        }
    }

    document.querySelectorAll(searchInputSelector).forEach(function (input) {
        if (!input.hasAttribute('data-live-search-input') && !input.hasAttribute('data-typeahead-ignore')) {
            initialize(input);
        }
    });

    document.addEventListener('site-live-search:response', function (event) {
        const details = event.detail;
        if (!details || !details.form) {
            return;
        }
        const input = details.form.querySelector(searchInputSelector);
        if (!input || input.hasAttribute('data-typeahead-url')) {
            return;
        }
        const query = input.value.trim();
        if (!query) {
            closeMenu(input);
            return;
        }
        render(input, collectHtmlSuggestions(details.document, query), '');
    });

    document.addEventListener('click', function (event) {
        document.querySelectorAll(searchInputSelector).forEach(function (input) {
            const menu = input._siteTypeaheadMenu;
            if (menu && !menu.parentElement.contains(event.target)) {
                closeMenu(input);
            }
        });
    });
})();
