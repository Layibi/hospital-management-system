(function () {
    function initializePicker(picker) {
        if (picker.dataset.liveSearchInitialized === 'true') return;
        const input = picker.querySelector('[data-live-search-input]');
        const valueField = picker.querySelector('[data-live-search-value]');
        const results = picker.querySelector('[data-live-search-results]');
        const status = picker.querySelector('[data-live-search-status]');
        const clearButton = picker.querySelector('[data-live-search-clear]');
        if (!input || !valueField || !results || !status) return;
        picker.dataset.liveSearchInitialized = 'true';

        let timer = null;
        let controller = null;
        let requestId = 0;
        let activeIndex = -1;
        let currentResults = [];

        function closeResults() {
            results.replaceChildren();
            results.hidden = true;
            input.setAttribute('aria-expanded', 'false');
            activeIndex = -1;
            currentResults = [];
        }

        function showStatus(message, visible) {
            status.textContent = message;
            status.hidden = !visible;
        }

        function choose(item) {
            input.value = item.text || item.name || '';
            valueField.value = item.id;
            picker.dataset.selected = JSON.stringify(item);
            closeResults();
            showStatus('Selected: ' + input.value, true);
            picker.dispatchEvent(new CustomEvent('live-search:selected', { detail: item }));
        }

        function updateActiveOption() {
            const options = results.querySelectorAll('[role="option"]');
            options.forEach(function (option, index) {
                const active = index === activeIndex;
                option.classList.toggle('active', active);
                option.setAttribute('aria-selected', active ? 'true' : 'false');
                if (active) option.scrollIntoView({ block: 'nearest' });
            });
        }

        function render(items) {
            currentResults = items;
            results.replaceChildren();
            if (!items.length) {
                const empty = document.createElement('div');
                empty.className = 'list-group-item text-muted';
                empty.textContent = 'No matching records found';
                results.appendChild(empty);
                results.hidden = false;
                input.setAttribute('aria-expanded', 'true');
                return;
            }

            items.forEach(function (item, index) {
                const option = document.createElement('button');
                option.type = 'button';
                option.className = 'list-group-item list-group-item-action';
                option.setAttribute('role', 'option');
                option.setAttribute('aria-selected', 'false');
                option.textContent = item.text || item.name || '';
                option.addEventListener('mouseenter', function () {
                    activeIndex = index;
                    updateActiveOption();
                });
                option.addEventListener('click', function () { choose(item); });
                results.appendChild(option);
            });
            results.hidden = false;
            input.setAttribute('aria-expanded', 'true');
        }

        input.addEventListener('input', function () {
            window.clearTimeout(timer);
            if (controller) controller.abort();
            const thisRequest = ++requestId;
            valueField.value = '';
            delete picker.dataset.selected;
            picker.dispatchEvent(new CustomEvent('live-search:cleared'));
            closeResults();

            const query = input.value.trim();
            if (!query) {
                showStatus('', false);
                return;
            }

            showStatus('Loading matches...', true);
            timer = window.setTimeout(function () {
                controller = new AbortController();
                const url = new URL(picker.dataset.searchUrl, window.location.origin);
                url.searchParams.set(picker.dataset.queryParam || 'q', query);
                fetch(url, { signal: controller.signal, credentials: 'same-origin' })
                    .then(function (response) {
                        if (!response.ok) throw new Error('Search request failed');
                        return response.json();
                    })
                    .then(function (data) {
                        if (thisRequest !== requestId) return;
                        showStatus('', false);
                        render(data.results || []);
                    })
                    .catch(function (error) {
                        if (error.name === 'AbortError' || thisRequest !== requestId) return;
                        showStatus('Search failed. Please try again.', true);
                    });
            }, 200);
        });

        input.addEventListener('keydown', function (event) {
            if (event.key === 'ArrowDown' && currentResults.length) {
                event.preventDefault();
                activeIndex = (activeIndex + 1) % currentResults.length;
                updateActiveOption();
            } else if (event.key === 'ArrowUp' && currentResults.length) {
                event.preventDefault();
                activeIndex = activeIndex <= 0 ? currentResults.length - 1 : activeIndex - 1;
                updateActiveOption();
            } else if (event.key === 'Enter' && activeIndex >= 0) {
                event.preventDefault();
                choose(currentResults[activeIndex]);
            } else if (event.key === 'Escape') {
                closeResults();
                showStatus('', false);
            }
        });

        if (clearButton) {
            clearButton.addEventListener('click', function () {
                window.clearTimeout(timer);
                if (controller) controller.abort();
                requestId += 1;
                input.value = '';
                valueField.value = '';
                delete picker.dataset.selected;
                closeResults();
                showStatus('', false);
                picker.dispatchEvent(new CustomEvent('live-search:cleared'));
                input.focus();
            });
        }

        document.addEventListener('click', function (event) {
            if (!picker.contains(event.target)) closeResults();
        });
    }

    window.initializeLiveSearchPicker = initializePicker;
    document.querySelectorAll('[data-live-search]').forEach(initializePicker);
})();
