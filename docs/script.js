// ======================================================
// ZERO Documentation — script.js
// ======================================================

const VERSION = "0.6.1";

// ---- Navigation Data ----
// Store href relative to docs/ root.
const NAV_ITEMS = [
    {
        section: "Commands", links: [
            { label: "Home",     href: "index.html",          icon: "🏠" },
            { label: "Open",     href: "pages/open.html",     icon: "📂" },
            { label: "Find",     href: "pages/find.html",     icon: "🔍" },
            { label: "Info",     href: "pages/info.html",     icon: "📄" },
            { label: "Create",   href: "pages/create.html",   icon: "➕" },
            { label: "Rename",   href: "pages/rename.html",   icon: "✏️" },
            { label: "Copy",     href: "pages/copy.html",     icon: "📋" },
            { label: "Move",     href: "pages/move.html",     icon: "📦" },
            { label: "Delete",   href: "pages/delete.html",   icon: "🗑️" },
            { label: "Refresh",  href: "pages/refresh.html",  icon: "🔄" },
            { label: "About",    href: "pages/about.html",    icon: "ℹ️" },
        ]
    },
    {
        section: "Resources", links: [
            { label: "Keyboard Shortcuts", href: "pages/shortcuts.html", icon: "⌨️" },
            { label: "Release Notes", href: "pages/release-notes.html", icon: "📜" },
        ]
    },
];

// ---- Determine if we are inside docs/pages/ ----
function isInPagesSubdir() {
    const path = window.location.pathname.replace(/\\/g, "/");
    // Check if the URL path contains /pages/ after docs/
    return /\/pages\//.test(path);
}

// ---- Compute the prefix needed to reach docs/ root ----
function getBasePrefix() {
    return isInPagesSubdir() ? "../" : "";
}

// ---- Resolve a docs-relative href to a page-relative href ----
function resolveHref(docsRelativeHref) {
    const prefix = getBasePrefix();
    return prefix + docsRelativeHref;
}

// ---- Sidebar Builder ----
function buildSidebar(currentPath) {
    const sidebar = document.querySelector(".sidebar-nav");
    if (!sidebar) return;

    const normalizedPath = currentPath.replace(/\\/g, "/").replace(/^.*?docs\//, "");
    const prefix = getBasePrefix();

    let html = "";
    for (const section of NAV_ITEMS) {
        html += `<div class="nav-section">${section.section}</div>`;
        for (const link of section.links) {
            const resolved = prefix + link.href;
            const isActive = normalizedPath === link.href || normalizedPath.endsWith(link.href);
            html += `<a class="nav-link${isActive ? " active" : ""}" href="${resolved}">`;
            html += `<span class="nav-icon">${link.icon}</span>${link.label}`;
            html += `</a>`;
        }
    }
    sidebar.innerHTML = html;
}

// ---- Search ----
function initSearch() {
    const searchInput = document.getElementById("search-input");
    if (!searchInput) return;

    const prefix = getBasePrefix();

    // Build flat list of searchable items
    const searchable = [];
    for (const section of NAV_ITEMS) {
        searchable.push({ label: section.section, type: "section" });
        for (const link of section.links) {
            searchable.push({ label: link.label, href: prefix + link.href, type: "link" });
        }
    }

    const resultsContainer = document.createElement("div");
    resultsContainer.id = "search-results";
    resultsContainer.style.cssText = `
        position: absolute;
        top: 100%;
        left: 16px;
        right: 16px;
        background: var(--bg-tertiary);
        border: 1px solid var(--border);
        border-radius: var(--radius);
        max-height: 300px;
        overflow-y: auto;
        display: none;
        z-index: 200;
        box-shadow: 0 8px 24px rgba(0,0,0,0.4);
    `;
    searchInput.parentElement.style.position = "relative";
    searchInput.parentElement.appendChild(resultsContainer);

    searchInput.addEventListener("input", function () {
        const query = this.value.toLowerCase().trim();
        if (!query) {
            resultsContainer.style.display = "none";
            return;
        }

        const matches = searchable.filter(item => {
            if (item.type === "section") return false;
            return item.label.toLowerCase().includes(query);
        });

        if (matches.length === 0) {
            resultsContainer.innerHTML = '<div class="empty-search">No results found.</div>';
            resultsContainer.style.display = "block";
            return;
        }

        let html = "";
        for (const match of matches) {
            const regex = new RegExp(`(${query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, "gi");
            const highlighted = match.label.replace(regex, '<span class="search-highlight">$1</span>');
            html += `<a href="${match.href}" class="nav-link" style="border-left: none;">`;
            html += `<span class="nav-icon">→</span>${highlighted}`;
            html += `</a>`;
        }
        resultsContainer.innerHTML = html;
        resultsContainer.style.display = "block";
    });

    document.addEventListener("click", function (e) {
        if (!e.target.closest(".sidebar-search")) {
            resultsContainer.style.display = "none";
        }
    });
}

// ---- Mobile Toggle ----
function initMobileToggle() {
    const toggle = document.getElementById("menu-toggle");
    const sidebar = document.querySelector(".sidebar");
    const overlay = document.querySelector(".sidebar-overlay");

    if (!toggle || !sidebar || !overlay) return;

    toggle.addEventListener("click", function () {
        sidebar.classList.toggle("open");
        overlay.classList.toggle("active");
    });

    overlay.addEventListener("click", function () {
        sidebar.classList.remove("open");
        overlay.classList.remove("active");
    });
}

// ---- Version Badge ----
function initVersionBadge() {
    // Update hero version badges (index page)
    const badges = document.querySelectorAll(".version-badge");
    badges.forEach(el => {
        el.textContent = `v${VERSION}`;
    });
    // Update sidebar version labels (all pages)
    const versionEls = document.querySelectorAll(".sidebar-version");
    versionEls.forEach(el => {
        el.textContent = `v${VERSION}`;
    });
    // Update mobile top-bar version spans (all pages)
    const topBarVersionEls = document.querySelectorAll(".top-bar-version");
    topBarVersionEls.forEach(el => {
        el.textContent = `ZERO v${VERSION}`;
    });
}

// ---- Initialization ----
document.addEventListener("DOMContentLoaded", function () {
    const currentPath = window.location.pathname;
    buildSidebar(currentPath);
    initSearch();
    initMobileToggle();
    initVersionBadge();
});
