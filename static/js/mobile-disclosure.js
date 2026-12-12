(function () {
    "use strict";

    function isSmallScreen() {
        return window.matchMedia("(max-width: 767.98px)").matches;
    }

    function setupTableRows(root) {
        if (!isSmallScreen()) return;

        var tables = (root || document).querySelectorAll(".table-responsive table");
        tables.forEach(function (table) {
            var headers = Array.prototype.map.call(table.querySelectorAll("thead th"), function (th) {
                return th.textContent.trim();
            });

            table.querySelectorAll("tbody tr").forEach(function (row) {
                if (row.dataset.mobileDisclosure === "ready") return;
                row.dataset.mobileDisclosure = "ready";

                var cells = Array.prototype.slice.call(row.querySelectorAll(":scope > td"));
                if (cells.length < 2) return;

                var actionCell = cells[cells.length - 1];
                var details = document.createElement("div");
                details.className = "mobile-row-details";
                details.hidden = true;

                for (var i = 2; i < cells.length - 1; i += 1) {
                    var value = cells[i].innerHTML.trim();
                    if (!value) continue;
                    var item = document.createElement("div");
                    item.className = "mobile-detail-item";
                    var label = document.createElement("strong");
                    label.textContent = headers[i] || "Detail";
                    var content = document.createElement("span");
                    content.innerHTML = value;
                    item.appendChild(label);
                    item.appendChild(content);
                    details.appendChild(item);
                }

                if (!details.childElementCount) return;

                var button = document.createElement("button");
                button.type = "button";
                button.className = "btn btn-sm btn-outline-secondary mobile-row-disclosure";
                button.setAttribute("aria-expanded", "false");
                button.textContent = "Details";
                button.addEventListener("click", function () {
                    var open = button.getAttribute("aria-expanded") === "true";
                    button.setAttribute("aria-expanded", open ? "false" : "true");
                    button.textContent = open ? "Details" : "Hide";
                    details.hidden = open;
                });

                actionCell.appendChild(button);
                actionCell.appendChild(details);
            });
        });
    }

    function setupListDisclosures() {
        if (!isSmallScreen()) return;

        document.querySelectorAll(".card ul.list-group").forEach(function (list) {
            if (list.dataset.mobileDisclosure === "ready") return;
            var items = Array.prototype.slice.call(list.children).filter(function (child) {
                return child.tagName === "LI";
            });
            if (items.length <= 3) return;

            list.dataset.mobileDisclosure = "ready";
            items.forEach(function (item, index) {
                if (index >= 3) item.classList.add("responsive-list-item-extra");
            });

            var button = document.createElement("button");
            button.type = "button";
            button.className = "btn btn-sm btn-outline-primary responsive-list-toggle";
            button.setAttribute("aria-expanded", "false");
            button.textContent = "Show " + (items.length - 3) + " more";
            button.addEventListener("click", function () {
                var open = button.getAttribute("aria-expanded") === "true";
                button.setAttribute("aria-expanded", open ? "false" : "true");
                button.textContent = open ? "Show " + (items.length - 3) + " more" : "Show less";
                items.forEach(function (item, index) {
                    if (index >= 3) item.classList.toggle("is-open", !open);
                });
            });
            list.after(button);
        });
    }

    function initialize() {
        setupTableRows(document);
        setupListDisclosures();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initialize);
    } else {
        initialize();
    }

    window.addEventListener("resize", initialize);
})();
