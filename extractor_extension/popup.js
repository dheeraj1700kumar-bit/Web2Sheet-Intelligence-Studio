// ============================================================
// WEB2SHEET V2
// popup.js
// Production Hardened Build
// ============================================================

"use strict";
const API_BASE_URL =
    "https://web2sheet-backend.onrender.com";

const appState = {
    data: [],
    columns: [],
    selectedFields: [],
    history: [],

    settings: {
        autoDeduplicate: true,
        cleanText: true,
        preserveEmptyFields: false,
        maxPages: 3,
        maxHistory: 10
    },

    plan: "free",

    meta: {},

    usage: {
        day: "",
        scans: 0
    }
};

let selectedRows = new Set();

let searchTerm = "";

let sortColumn = null;

let sortDirection = "asc";

let statusTimer = null;

let loadingState = false;

let multiScanActive = false;

let eventsInitialized = false;


// ============================================================
// DOM
// ============================================================

function $(id) {
    return document.getElementById(id);
}


/* ============================================================
   ACCOUNT + SERVER USAGE
   Dynamically added; popup.html and popup.css stay unchanged.
   ============================================================ */

let accountInfo = {
    loggedIn: false,
    email: "",
    plan: "free"
};

let serverUsage = null;

function setupAccountUI() {
    if ($("web2sheetAccountPanel")) {
        return;
    }

    const status = $("statusMessage");
    if (!status || !status.parentNode) {
        console.error("Web2Sheet: statusMessage element not found.");
        return;
    }

    const panel = document.createElement("section");
    panel.id = "web2sheetAccountPanel";
    panel.style.cssText = [
        "margin:10px 0",
        "padding:12px",
        "border:1px solid #e2e8f0",
        "border-radius:10px",
        "background:#ffffff",
        "color:#1f2937",
        "font:13px Arial,sans-serif"
    ].join(";");

    panel.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:9px">
            <strong id="web2sheetAccountTitle">Web2Sheet account</strong>
            <span id="web2sheetAccountPlan" style="font-size:11px;font-weight:700">FREE</span>
        </div>

        <div id="web2sheetAccountDetails" style="margin-bottom:9px;color:#64748b">
            Log in to sync your daily extraction usage.
        </div>

        <div id="web2sheetAuthForm">
            <input id="web2sheetEmail"
                type="email"
                autocomplete="email"
                placeholder="Email address"
                aria-label="Email address"
                style="box-sizing:border-box;width:100%;padding:9px;margin-bottom:7px;border:1px solid #cbd5e1;border-radius:6px;font-size:13px">

            <input id="web2sheetPassword"
                type="password"
                autocomplete="current-password"
                placeholder="Password"
                aria-label="Password"
                style="box-sizing:border-box;width:100%;padding:9px;margin-bottom:8px;border:1px solid #cbd5e1;border-radius:6px;font-size:13px">

            <div style="display:flex;gap:7px">
                <button type="button" id="web2sheetLoginBtn"
                    style="flex:1;padding:9px;border:0;border-radius:6px;background:#2563eb;color:#fff;font-weight:600;cursor:pointer">
                    Log in
                </button>
                <button type="button" id="web2sheetRegisterBtn"
                    style="flex:1;padding:9px;border:1px solid #cbd5e1;border-radius:6px;background:#f8fafc;color:#1f2937;font-weight:600;cursor:pointer">
                    Register
                </button>
            </div>
        </div>

        <div id="web2sheetLoggedInControls" style="display:none">
            <div style="display:flex;gap:7px">
                <button type="button" id="web2sheetRefreshUsageBtn"
                    style="flex:1;padding:8px;border:1px solid #cbd5e1;border-radius:6px;background:#f8fafc;cursor:pointer">
                    Refresh usage
                </button>
                <button type="button" id="web2sheetLogoutBtn"
                    style="padding:8px 12px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;cursor:pointer">
                    Log out
                </button>
            </div>
        </div>

        <div id="web2sheetAccountMessage"
            role="status"
            aria-live="polite"
            style="margin-top:8px;font-size:12px;overflow-wrap:anywhere">
        </div>
    `;

    status.parentNode.insertBefore(panel, status);

    $("web2sheetLoginBtn").addEventListener(
        "click",
        () => submitAccountForm("login")
    );

    $("web2sheetRegisterBtn").addEventListener(
    "click",
        () => {
             void chrome.tabs.create({
            url: "https://web2sheet-website.onrender.com/#signup"
           });
        }
    );
    $("web2sheetPassword").addEventListener(
        "keydown",
        event => {
            if (event.key === "Enter") {
                event.preventDefault();
                void submitAccountForm("login");
            }
        }
    );

    $("web2sheetRefreshUsageBtn").addEventListener(
        "click",
        () => refreshAccountAndUsage(true)
    );

    $("web2sheetLogoutBtn").addEventListener(
        "click",
        logoutWeb2Sheet
    );

    void refreshAccountAndUsage(false);
}

function setAccountMessage(message, isError = false) {
    const element = $("web2sheetAccountMessage");
    if (!element) return;

    element.textContent = String(message || "");
    element.style.color = isError ? "#c03939" : "#2563eb";
}

function renderAccountUI() {
    const form = $("web2sheetAuthForm");
    const controls = $("web2sheetLoggedInControls");
    const title = $("web2sheetAccountTitle");
    const details = $("web2sheetAccountDetails");
    const plan = $("web2sheetAccountPlan");

    if (!form || !controls || !title || !details || !plan) {
        return;
    }

    form.style.display = accountInfo.loggedIn ? "none" : "block";
    controls.style.display = accountInfo.loggedIn ? "block" : "none";

    title.textContent = accountInfo.loggedIn
        ? "Your Web2Sheet account"
        : "Web2Sheet account";

    details.textContent = accountInfo.loggedIn
        ? accountInfo.email
        : "Log in or register to sync your daily usage.";

    plan.textContent = accountInfo.plan.toUpperCase();
    plan.style.color = accountInfo.plan === "pro" ? "#15803d" : "#64748b";

    if (accountInfo.loggedIn && serverUsage) {
        appState.plan = serverUsage.plan === "pro" ? "pro" : "free";

        if (Number.isFinite(serverUsage.used)) {
            appState.usage.scans = serverUsage.used;
        }

        appState.usage.day = serverUsage.usage_date || appState.usage.day;

        renderPlan();
        updateUsageStatus(serverUsage);
    }
}

async function submitAccountForm() {
    const email =
        $("web2sheetEmail")?.value.trim() || "";

    const password =
        $("web2sheetPassword")?.value || "";

    const loginButton =
        $("web2sheetLoginBtn");

    const registerButton =
        $("web2sheetRegisterBtn");

    if (!email || !password) {
        setAccountMessage(
            "Enter your email and password.",
            true
        );
        return;
    }

    loginButton.disabled = true;
    registerButton.disabled = true;

    setAccountMessage("Logging in...");

    try {
        const login = await sendMessage({
            type: "AUTH_LOGIN",
            email,
            password
        });

        if (!login?.success) {
            throw new Error(
                login?.message ||
                login?.error ||
                "Login failed."
            );
        }

        accountInfo = {
            loggedIn: true,
            email: login.user?.email || email,
            plan:
                login.usage?.plan ||
                login.user?.plan ||
                "free"
        };

        serverUsage = login.usage || null;

        $("web2sheetPassword").value = "";

        renderAccountUI();
        renderAll();

        setAccountMessage(
            "Logged in successfully."
        );

        await refreshAccountAndUsage(false);

    } catch (error) {
        setAccountMessage(
            error.message || "Login failed.",
            true
        );

    } finally {
        loginButton.disabled = false;
        registerButton.disabled = false;
    }
}

async function refreshAccountAndUsage(showResult = false) {
    const status = await sendMessage({
        type: "AUTH_GET_STATUS"
    });

        if (
        !status?.success ||
        !(status.loggedIn || status.authenticated)
    ) {
        accountInfo = {
            loggedIn: false,
            email: "",
            plan: "free"
        };

        serverUsage = null;
        renderAccountUI();

        if (showResult) {
            setAccountMessage("Log in to retrieve server usage.", true);
        }

        return;
    }

    accountInfo = {
        loggedIn: true,
        email: status.user?.email || status.email || "",
        plan: status.user?.plan || status.plan || "free"
    };
    const usageResponse = await sendMessage({
        type: "AUTH_GET_USAGE"
    });

    if (!usageResponse?.success || !usageResponse.usage) {
        renderAccountUI();

        if (showResult) {
            setAccountMessage(
                usageResponse?.message ||
                "Could not refresh usage. Check your connection.",
                true
            );
        }

        return;
    }

    serverUsage = usageResponse.usage;
    accountInfo.plan = serverUsage.plan || accountInfo.plan;
    appState.plan = accountInfo.plan === "pro" ? "pro" : "free";

    if (Number.isFinite(serverUsage.used)) {
        appState.usage.scans = serverUsage.used;
    }

    appState.usage.day = serverUsage.usage_date || appState.usage.day;

    renderAccountUI();
    renderPlan();
    updateUsageStatus(serverUsage);

    if (showResult) {
        setAccountMessage("Usage refreshed from the server.");
    }
}

async function logoutWeb2Sheet() {
    const response = await sendMessage({
        type: "AUTH_LOGOUT"
    });

    if (!response?.success) {
        setAccountMessage(
            response?.message || "Could not log out.",
            true
        );
        return;
    }

    accountInfo = {
        loggedIn: false,
        email: "",
        plan: "free"
    };

    serverUsage = null;

    await loadState();
    renderAccountUI();
    setAccountMessage("Logged out.");
}



// ============================================================
// SAFE HTML
// ============================================================

function escapeHTML(value) {
    return String(
        value ?? ""
    )
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}


// ============================================================
// MESSAGE HELPER
// ============================================================

function sendMessage(
    message
) {
    return new Promise(
        resolve => {
            try {
                chrome.runtime.sendMessage(
                    message,
                    response => {
                        const error =
                            chrome.runtime.lastError;

                        if (error) {
                            resolve({
                                success: false,
                                error:
                                    error.message ||
                                    "Could not communicate with Web2Sheet."
                            });

                            return;
                        }

                        resolve(
                            response || {
                                success: false,
                                error:
                                    "No response from Web2Sheet."
                            }
                        );
                    }
                );
            } catch (error) {
                resolve({
                    success: false,
                    error:
                        error?.message ||
                        "Web2Sheet communication failed."
                });
            }
        }
    );
}


// ============================================================
// STATE
// ============================================================

function applyState(
    state
) {
    if (
        !state ||
        typeof state !== "object"
    ) {
        return;
    }

    appState.data =
        Array.isArray(state.data)
            ? state.data
            : [];

    appState.columns =
        Array.isArray(state.columns)
            ? state.columns
            : [];

    appState.selectedFields =
        Array.isArray(
            state.selectedFields
        )
            ? state.selectedFields
            : [];

    appState.history =
        Array.isArray(state.history)
            ? state.history
            : [];

    appState.settings = {
        ...appState.settings,

        ...(state.settings || {})
    };

    // Free Beta never displays an old cached Pro entitlement.
    appState.plan = "free";

    appState.meta =
        state.meta &&
        typeof state.meta === "object"
            ? state.meta
            : {};

    appState.usage = {
        day:
            state.usage?.day ||
            "",
        scans:
            Math.max(
                0,
                Number(
                    state.usage?.scans
                ) || 0
            )
    };

    const validRows =
        new Set(
            Array.from(
                selectedRows
            ).filter(
                index =>
                    Number.isInteger(index) &&
                    index >= 0 &&
                    index <
                    appState.data.length
            )
        );

    selectedRows =
        validRows;
}

async function loadState() {
    if (loadingState) {
        return;
    }

    loadingState = true;

    try {
        const response =
            await sendMessage({
                type: "GET_STATE"
            });

        if (
            response?.success &&
            response.state
        ) {
            applyState(
                response.state
            );

            renderAll();

            updateUsageStatus(
                response
            );
        } else {
            showStatus(
                response?.error ||
                "Could not load Web2Sheet state.",
                true
            );
        }

    } finally {
        loadingState = false;
    }
}


// ============================================================
// STATUS
// ============================================================


function getRemainingText(response = null) {
    const usage = response || serverUsage;
    const plan = usage?.plan || appState.plan;

    if (plan === "pro") {
        return "Pro • Unlimited extractions";
    }

    return "Free Beta • Unlimited extractions";
}



function updateUsageStatus(response = null) {
    const element = $("statusMessage");
    if (!element) return;

    element.textContent = getRemainingText(response);
    element.classList.add("visible");
    element.style.color = "";
}

function showStatus(
    message,
    error = false,
    duration = 3500
) {
    const element =
        $("statusMessage");

    if (!element) {
        return;
    }

    clearTimeout(
        statusTimer
    );

    element.textContent =
        String(message || "");

    element.classList.add(
        "visible"
    );

    element.style.color =
        error
            ? "#c03939"
            : "#2563eb";

    statusTimer =
        setTimeout(
            () => {
                updateUsageStatus();
            },
            duration
        );
}


// ============================================================
// RENDER ALL
// ============================================================

function renderAll() {
    renderPlan();

    renderSource();

    renderSummary();

    renderSettings();

    renderFields();

    renderTable();

    renderHistory();
    Web2SheetAdsPopup.count();

    updateButtons();

    updateUsageStatus();
}


// ============================================================
// PLAN
// ============================================================

function renderPlan() {
    const badge =
        $("planBadge");

    if (!badge) {
        return;
    }

    if (
        appState.plan === "pro"
    ) {
        badge.textContent =
            "PRO";

        badge.classList.add(
            "pro"
        );
    } else {
        badge.textContent =
            "FREE";

        badge.classList.remove(
            "pro"
        );
    }
}


// ============================================================
// SOURCE
// ============================================================

function renderSource() {
    const title =
        $("sourceTitle");

    const url =
        $("sourceUrl");

    if (title) {
        title.textContent =
            appState.meta
                ?.sourceTitle ||
            "No source";
    }

    if (url) {
        url.textContent =
            appState.meta
                ?.sourceUrl ||
            "Open a webpage to begin";
    }
}


// ============================================================
// SUMMARY
// ============================================================

function renderSummary() {
    const rowCount =
        $("rowCount");

    const columnCount =
        $("columnCount");

    const pageCount =
        $("pageCount");

    if (rowCount) {
        rowCount.textContent =
            String(
                appState.data.length
            );
    }

    if (columnCount) {
        columnCount.textContent =
            String(
                appState.columns.length
            );
    }

    if (pageCount) {
        pageCount.textContent =
            String(
                appState.meta
                    ?.pageCount || 0
            );
    }
}


// ============================================================
// SETTINGS
// ============================================================

function renderSettings() {
    const autoDeduplicate =
        $("autoDeduplicate");

    const cleanText =
        $("cleanText");

    const preserveEmptyFields =
        $("preserveEmptyFields");

    const maxPages =
        $("maxPages");

    const maxHistory =
        $("maxHistory");

    if (autoDeduplicate) {
        autoDeduplicate.checked =
            appState.settings
                .autoDeduplicate !== false;
    }

    if (cleanText) {
        cleanText.checked =
            appState.settings
                .cleanText !== false;
    }

    if (preserveEmptyFields) {
        preserveEmptyFields.checked =
            appState.settings
                .preserveEmptyFields === true;
    }

    if (maxPages) {
        maxPages.value =
            appState.settings
                .maxPages || 3;
    }

    if (maxHistory) {
        maxHistory.value =
            appState.settings
                .maxHistory || 10;
    }
}

async function saveSettings() {
    const autoDeduplicate =
        $("autoDeduplicate")?.checked !== false;

    const cleanTextValue =
        $("cleanText")?.checked !== false;

    const preserveEmptyFields =
        $("preserveEmptyFields")?.checked === true;

    const requestedPages =
        Number(
            $("maxPages")?.value
        ) || 3;

    const requestedHistory =
        Number(
            $("maxHistory")?.value
        ) || 10;

    // User chooses how many pages to scan. There is no plan-imposed maximum.
    const maxPages = Number.isSafeInteger(requestedPages) && requestedPages >= 1
        ? requestedPages : 3;

    // The setting is retained for future compatibility; history is unlimited
    // in Free Beta and its numeric input is hidden below.
    const maxHistory = Number.isSafeInteger(requestedHistory) && requestedHistory >= 1
        ? requestedHistory : 10;

    const response =
        await sendMessage({
            type:
                "UPDATE_SETTINGS",

            settings: {
                autoDeduplicate,
                cleanText:
                    cleanTextValue,
                preserveEmptyFields,
                maxPages,
                maxHistory
            }
        });

    if (
        response?.success &&
        response.state
    ) {
        applyState(
            response.state
        );

        renderAll();

        showStatus(
            "Settings saved."
        );

        closeSettings();

    } else {
        showStatus(
            response?.error ||
            "Could not save settings.",
            true
        );
    }
}


// ============================================================
// FIELDS
// ============================================================

function renderFields() {
    const container =
        $("fieldsContainer");

    if (!container) {
        return;
    }

    if (
        !appState.columns.length
    ) {
        container.innerHTML =
            '<div class="empty-fields">No fields detected yet.</div>';

        return;
    }

    const selected =
        new Set(
            appState.selectedFields
        );

    container.innerHTML =
        appState.columns
            .map(
                column => `
                    <label class="field-item">
                        <input
                            type="checkbox"
                            data-field="${escapeHTML(column)}"
                            ${selected.has(column)
                                ? "checked"
                                : ""}
                        >
                        <span>${escapeHTML(column)}</span>
                    </label>
                `
            )
            .join("");

    container
        .querySelectorAll(
            'input[type="checkbox"]'
        )
        .forEach(
            checkbox => {
                checkbox.addEventListener(
                    "change",
                    () => {
                        // Selection is committed when Apply is pressed.
                    }
                );
            }
        );
}

async function applyFields() {
    if (
        !appState.data.length ||
        !appState.columns.length
    ) {
        return;
    }

    const container =
        $("fieldsContainer");

    if (!container) {
        return;
    }

    const checked =
        Array.from(
            container.querySelectorAll(
                'input[type="checkbox"]:checked'
            )
        )
            .map(
                checkbox =>
                    checkbox.dataset.field
            )
            .filter(Boolean);

    // Empty selection means restore all fields.
    const selected =
        checked.length
            ? checked
            : [...appState.columns];

    const response =
        await sendMessage({
            type:
                "UPDATE_SELECTED_FIELDS",

            selectedFields:
                selected
        });

    if (
        response?.success &&
        response.state
    ) {
        applyState(
            response.state
        );

        renderAll();

        showStatus(
            "Fields updated."
        );

    } else {
        showStatus(
            response?.error ||
            "Could not update fields.",
            true
        );
    }
}


// ============================================================
// TABLE
// ============================================================

function getVisibleRows() {
    let rows =
        appState.data.map(
            (row, index) => ({
                row,
                index
            })
        );

    if (searchTerm) {
        const term =
            searchTerm.toLowerCase();

        rows =
            rows.filter(
                item =>
                    Object.values(
                        item.row
                    )
                        .join(" ")
                        .toLowerCase()
                        .includes(term)
            );
    }

    if (sortColumn) {
        rows.sort(
            (a, b) => {
                const av =
                    String(
                        a.row[
                            sortColumn
                        ] ?? ""
                    );

                const bv =
                    String(
                        b.row[
                            sortColumn
                        ] ?? ""
                    );

                const result =
                    av.localeCompare(
                        bv,
                        undefined,
                        {
                            numeric: true,
                            sensitivity:
                                "base"
                        }
                    );

                return sortDirection ===
                    "asc"
                    ? result
                    : -result;
            }
        );
    }

    return rows;
}

function renderTable() {
    const table =
        $("dataTable");

    if (!table) {
        return;
    }

    if (
        !appState.data.length ||
        !appState.columns.length
    ) {
        table.innerHTML =
            `
                <tbody>
                    <tr>
                        <td class="empty-table">
                            No data extracted yet.
                        </td>
                    </tr>
                </tbody>
            `;

        return;
    }

    const visibleRows =
        getVisibleRows();

    const visibleColumns =
        appState.selectedFields
            .filter(
                field =>
                    appState.columns
                        .includes(field)
            );

    const columns =
        visibleColumns.length
            ? visibleColumns
            : appState.columns;

    const allVisibleSelected =
        visibleRows.length > 0 &&
        visibleRows.every(
            item =>
                selectedRows.has(
                    item.index
                )
        );

    table.innerHTML =
        `
            <thead>
                <tr>
                    <th>
                        <input
                            type="checkbox"
                            id="selectAllRows"
                            ${allVisibleSelected
                                ? "checked"
                                : ""}
                        >
                    </th>

                    ${columns
                        .map(
                            column => `
                                <th
                                    data-sort-column="${escapeHTML(column)}"
                                    title="Click to sort"
                                    style="cursor:pointer"
                                >
                                    ${escapeHTML(column)}
                                    ${
                                        sortColumn ===
                                        column
                                            ? sortDirection ===
                                              "asc"
                                                ? " ↑"
                                                : " ↓"
                                            : ""
                                    }
                                </th>
                            `
                        )
                        .join("")}
                </tr>
            </thead>

            <tbody>
                ${
                    visibleRows.length
                        ? visibleRows
                            .map(
                                item => `
                                    <tr
                                        class="${
                                            selectedRows.has(
                                                item.index
                                            )
                                                ? "selected"
                                                : ""
                                        }"
                                    >
                                        <td>
                                            <input
                                                type="checkbox"
                                                class="row-select"
                                                data-row-index="${item.index}"
                                                ${
                                                    selectedRows.has(
                                                        item.index
                                                    )
                                                        ? "checked"
                                                        : ""
                                                }
                                            >
                                        </td>

                                        ${columns
                                            .map(
                                                column => `
                                                    <td>
                                                        <input
                                                            type="text"
                                                            value="${escapeHTML(
                                                                item.row[
                                                                    column
                                                                ] ??
                                                                ""
                                                            )}"
                                                            data-row-index="${item.index}"
                                                            data-column="${escapeHTML(
                                                                column
                                                            )}"
                                                        >
                                                    </td>
                                                `
                                            )
                                            .join("")}
                                    </tr>
                                `
                            )
                            .join("")
                        : `
                            <tr>
                                <td
                                    class="empty-table"
                                    colspan="${columns.length + 1}"
                                >
                                    No matching rows.
                                </td>
                            </tr>
                        `
                }
            </tbody>
        `;

    const selectAll =
        $("selectAllRows");

    if (selectAll) {
        selectAll.addEventListener(
            "change",
            () => {
                for (
                    const item of
                    visibleRows
                ) {
                    if (
                        selectAll.checked
                    ) {
                        selectedRows.add(
                            item.index
                        );
                    } else {
                        selectedRows.delete(
                            item.index
                        );
                    }
                }

                renderTable();
            }
        );
    }

    table
        .querySelectorAll(
            ".row-select"
        )
        .forEach(
            checkbox => {
                checkbox.addEventListener(
                    "change",
                    () => {
                        const index =
                            Number(
                                checkbox.dataset
                                    .rowIndex
                            );

                        if (
                            checkbox.checked
                        ) {
                            selectedRows.add(
                                index
                            );
                        } else {
                            selectedRows.delete(
                                index
                            );
                        }

                        renderTable();
                    }
                );
            }
        );

    table
        .querySelectorAll(
            "th[data-sort-column]"
        )
        .forEach(
            header => {
                header.addEventListener(
                    "click",
                    () => {
                        const column =
                            header.dataset
                                .sortColumn;

                        if (
                            sortColumn ===
                            column
                        ) {
                            sortDirection =
                                sortDirection ===
                                    "asc"
                                    ? "desc"
                                    : "asc";
                        } else {
                            sortColumn =
                                column;

                            sortDirection =
                                "asc";
                        }

                        renderTable();
                    }
                );
            }
        );

    table
        .querySelectorAll(
            "td input[type='text']"
        )
        .forEach(
            input => {
                input.addEventListener(
                    "change",
                    async () => {
                        const rowIndex =
                            Number(
                                input.dataset
                                    .rowIndex
                            );

                        const column =
                            input.dataset
                                .column;

                        const response =
                            await sendMessage({
                                type:
                                    "UPDATE_CELL",

                                rowIndex,

                                column,

                                value:
                                    input.value
                            });

                        if (
                            response?.success &&
                            response.state
                        ) {
                            applyState(
                                response.state
                            );

                            renderAll();
                        } else {
                            showStatus(
                                response?.error ||
                                "Could not update the cell.",
                                true
                            );
                        }
                    }
                );
            }
        );
}


// ============================================================
// DELETE SELECTED
// ============================================================

async function deleteSelectedRows() {
    if (
        !selectedRows.size
    ) {
        showStatus(
            "Select at least one row.",
            true
        );

        return;
    }

    const deleteSet =
        new Set(
            selectedRows
        );

    const rows =
        appState.data.filter(
            (_, index) =>
                !deleteSet.has(index)
        );

    const response =
        await sendMessage({
            type:
                "UPDATE_ROWS",

            rows
        });

    if (
        response?.success &&
        response.state
    ) {
        selectedRows.clear();

        applyState(
            response.state
        );

        renderAll();

        showStatus(
            "Selected rows deleted."
        );

    } else {
        showStatus(
            response?.error ||
            "Could not delete rows.",
            true
        );
    }
}


// ============================================================
// SEARCH
// ============================================================

function setupSearch() {
    const input =
        $("searchInput");

    if (!input) {
        return;
    }

    input.addEventListener(
        "input",
        () => {
            searchTerm =
                input.value
                    .trim();

            renderTable();
        }
    );
}


// ============================================================
// SCANNING
// ============================================================

function currentTemplate() {
    return (
        $("templateSelect")
            ?.value ||
        "general"
    );
}

async function scanPage() {
    if (multiScanActive) {
        showStatus(
            "A multi-page extraction is already running.",
            true
        );

        return;
    }

    setScanning(true);

    try {
        const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
        const metaPage=Web2SheetAds.sourceOf(tab?.url||"")===Web2SheetAds.META_TEMPLATE;
        let authorizedMetaScan=false;
        if(metaPage){
            authorizedMetaScan=await Web2SheetAdsPopup.authorizeMetaPageScan();
            if(!authorizedMetaScan){showStatus("Meta page scan cancelled. Manual ad import is still available.",true);return;}
            showStatus("Scanning loaded Meta ad cards and scrolling through results…");
        }
        const response =
            await sendMessage({
                type:
                    "SCAN_PAGE",

                template:
                    currentTemplate(),
                authorizedMetaScan
            });

        if (
            response?.success &&
            response.state
        ) {
            applyState(
                response.state
            );

            renderAll();

            globalThis.Web2SheetLocalDbPopup?.refresh();
            const scanMeta=response.result?.meta;
            if(scanMeta?.extractionMethod==="meta-ad-page-scan"){
                showStatus(`Captured ${scanMeta.recordCount} unique ads (${scanMeta.detectedLibraryIds} IDs detected). ${scanMeta.partial?"Partial scan; scroll/load more or expand details and scan again.":"Reached end of loaded results."} Dataset: ${appState.data.length} rows.`);
                return;
            }
            showStatus(
                `Extracted ${appState.data.length} row${
                    appState.data.length === 1
                        ? ""
                        : "s"
                }.`
            );

        } else {
            showStatus(
                response?.error ||
                "Page extraction failed.",
                true
            );

            await loadState();
        }

    } finally {
        setScanning(false);
    }
}

async function startSelection() {
    if (multiScanActive) {
        showStatus(
            "A multi-page extraction is already running.",
            true
        );

        return;
    }

    setScanning(true);

    try {
        const response =
            await sendMessage({
                type:
                    "SCAN_SELECTION",

                template:
                    currentTemplate()
            });

        if (
            response?.success
        ) {
            showStatus(
                "Select a record on the webpage."
            );

            // The popup can remain open, but the
            // content page owns selection mode.
        } else {
            showStatus(
                response?.error ||
                "Could not start Select Data mode.",
                true
            );

            setScanning(false);
        }

    } catch (error) {
        showStatus(
            error.message,
            true
        );

        setScanning(false);
    }
}

async function scanAllPages() {
    const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
    if(Web2SheetAds.sourceOf(tab?.url||"")===Web2SheetAds.META_TEMPLATE){await scanPage();return;}
    if (multiScanActive) {
        showStatus(
            "Multi-page extraction is already running.",
            true
        );

        return;
    }

    setScanning(true);

    try {
        const requestedPages =
            Number(
                $("maxPages")?.value
            ) ||
            Number(
                appState.settings
                    .maxPages
            ) ||
            3;

        const response =
            await sendMessage({
                type:
                    "SCAN_ALL_PAGES",

                maxPages:
                    requestedPages,

                template:
                    currentTemplate()
            });

        if (
            response?.success
        ) {
            multiScanActive = true;

            showStatus(
                "Multi-page extraction started."
            );

        } else {
            showStatus(
                response?.error ||
                "Could not start multi-page extraction.",
                true
            );

            setScanning(false);
        }

    } catch (error) {
        showStatus(
            error.message,
            true
        );

        setScanning(false);
    }
}

function setScanning(
    value
) {
    const scanning =
        Boolean(value);

    const buttons = [
        $("scanBtn"),
        $("selectionBtn"),
        $("multiPageBtn")
    ];

    buttons.forEach(
        button => {
            if (button) {
                button.disabled =
                    scanning;
            }
        }
    );
}

function setMultiScanState(
    active
) {
    multiScanActive =
        Boolean(active);

    setScanning(
        multiScanActive
    );
}


// ============================================================
// EXPORT
// ============================================================

function csvEscape(value, adRow = false) {
    let text =
        String(
            value ?? ""
        );

    if (adRow && /^[\s]*[=+@-]/.test(text)) text = "'" + text;

    if (
        /[",\n\r]/.test(text)
    ) {
        return `"${text.replace(
            /"/g,
            '""'
        )}"`;
    }

    return text;
}

async function downloadCSV() {
    if (
        !appState.data.length
    ) {
        showStatus(
            "No data to export.",
            true
        );

        return;
    }

    const columns =
        appState.selectedFields
            .filter(
                field =>
                    appState.columns
                        .includes(field)
            );

    const exportColumns =
        columns.length
            ? columns
            : appState.columns;

    const lines = [
        exportColumns
            .map(csvEscape)
            .join(",")
    ];

    for (
        const row of
        appState.data
    ) {
        lines.push(
            exportColumns
                .map(
                    column =>
                        csvEscape(
                            row[column], ["Meta Ad Library","Google Ads Transparency Center"].includes(row.Source)
                        )
                )
                .join(",")
        );
    }

    const blob =
        new Blob(
            [
                "\uFEFF" +
                lines.join("\r\n")
            ],
            {
                type:
                    "text/csv;charset=utf-8"
            }
        );

    const url =
        URL.createObjectURL(
            blob
        );

    try {
        await chrome.downloads.download({
            url,
            filename:
                "web2sheet-export.csv",
            saveAs: true,
            conflictAction:
                "uniquify"
        });

        showStatus(
            "CSV export started."
        );

    } catch (error) {
        showStatus(
            error?.message ||
            "CSV export failed.",
            true
        );

    } finally {
        setTimeout(
            () =>
                URL.revokeObjectURL(
                    url
                ),
            5000
        );
    }
}

async function downloadJSON() {
    if (
        !appState.data.length
    ) {
        showStatus(
            "No data to export.",
            true
        );

        return;
    }

    const blob =
        new Blob(
            [
                JSON.stringify(
                    appState.data,
                    null,
                    2
                )
            ],
            {
                type:
                    "application/json;charset=utf-8"
            }
        );

    const url =
        URL.createObjectURL(
            blob
        );

    try {
        await chrome.downloads.download({
            url,
            filename:
                "web2sheet-export.json",
            saveAs: true,
            conflictAction:
                "uniquify"
        });

        showStatus(
            "JSON export started."
        );

    } catch (error) {
        showStatus(
            error?.message ||
            "JSON export failed.",
            true
        );

    } finally {
        setTimeout(
            () =>
                URL.revokeObjectURL(
                    url
                ),
            5000
        );
    }
}

async function copyForSheets() {
    if (
        !appState.data.length
    ) {
        showStatus(
            "No data to copy.",
            true
        );

        return;
    }

    const columns =
        appState.selectedFields
            .filter(
                field =>
                    appState.columns
                        .includes(field)
            );

    const exportColumns =
        columns.length
            ? columns
            : appState.columns;

    const lines = [
        exportColumns.join("\t")
    ];

    for (
        const row of
        appState.data
    ) {
        lines.push(
            exportColumns
                .map(
                    column =>
                        (["Meta Ad Library","Google Ads Transparency Center"].includes(row.Source) && /^[\s]*[=+@-]/.test(String(row[column] ?? "")) ? "'" : "") + String(
                            row[column] ??
                            ""
                        )
                            .replace(
                                /[\t\r\n]+/g,
                                " "
                            )
                )
                .join("\t")
        );
    }

    const text =
        lines.join("\n");

    try {
        await navigator.clipboard.writeText(
            text
        );

        showStatus(
            "Copied for Google Sheets / Excel."
        );

    } catch {
        showStatus(
            "Clipboard access failed. Try again.",
            true
        );
    }
}


// ============================================================
// HISTORY
// ============================================================

function renderHistory() {
    const container =
        $("historyList");

    if (!container) {
        return;
    }

    if (
        !appState.history.length
    ) {
        container.innerHTML =
            '<div class="empty-history">No history yet.</div>';

        return;
    }

    container.innerHTML =
        appState.history
            .map(
                (item, index) => {
                    const timestamp =
                        item.timestamp
                            ? new Date(
                                item.timestamp
                            ).toLocaleString()
                            : "";

                    const rowCount =
                        Array.isArray(
                            item.data
                        )
                            ? item.data.length
                            : 0;

                    return `
                        <div class="history-item">
                            <div>
                                <div class="history-title">
                                    ${escapeHTML(
                                        item.title ||
                                        "Dataset"
                                    )}
                                </div>

                                <div class="history-info">
                                    ${rowCount} rows •
                                    ${escapeHTML(
                                        timestamp
                                    )}
                                </div>
                            </div>

                            <button
                                class="history-restore"
                                data-history-index="${index}"
                            >
                                Restore
                            </button>
                        </div>
                    `;
                }
            )
            .join("");

    container
        .querySelectorAll(
            ".history-restore"
        )
        .forEach(
            button => {
                button.addEventListener(
                    "click",
                    async () => {
                        const index =
                            Number(
                                button.dataset
                                    .historyIndex
                            );

                        await restoreHistory(
                            index
                        );
                    }
                );
            }
        );
}

async function restoreHistory(
    index
) {
    const response =
        await sendMessage({
            type:
                "RESTORE_HISTORY",

            index
        });

    if (
        response?.success &&
        response.state
    ) {
        selectedRows.clear();

        applyState(
            response.state
        );

        renderAll();

        showStatus(
            "History restored."
        );

    } else {
        showStatus(
            response?.error ||
            "Could not restore history.",
            true
        );
    }
}

async function clearHistory() {
    const response =
        await sendMessage({
            type:
                "CLEAR_HISTORY"
        });

    if (
        response?.success &&
        response.state
    ) {
        applyState(
            response.state
        );

        renderAll();

        showStatus(
            "History cleared."
        );

    } else {
        showStatus(
            response?.error ||
            "Could not clear history.",
            true
        );
    }
}


// ============================================================
// CLEAR DATA
// ============================================================

async function clearDataset() {
    const response =
        await sendMessage({
            type:
                "CLEAR_DATA"
        });

    if (
        response?.success &&
        response.state
    ) {
        selectedRows.clear();

        applyState(
            response.state
        );

        renderAll();

        showStatus(
            "Dataset cleared."
        );

    } else {
        showStatus(
            response?.error ||
            "Could not clear dataset.",
            true
        );
    }
}


// ============================================================
// BUTTON STATE
// ============================================================

function updateButtons() {
    const hasData =
        appState.data.length > 0;

    const hasSelectedRows =
        selectedRows.size > 0;

    const hasFields =
        appState.columns.length > 0;

    const applyFields =
        $("applyFieldsBtn");

    const deleteSelected =
        $("deleteSelectedBtn");

    const csv =
        $("csvBtn");

    const json =
        $("jsonBtn");

    const sheets =
        $("sheetBtn");

    const clear =
        $("clearBtn");

    if (applyFields) {
        applyFields.disabled =
            !hasFields;
    }

    if (deleteSelected) {
        deleteSelected.disabled =
            !hasSelectedRows;
    }

    if (csv) {
        csv.disabled =
            !hasData;
    }

    if (json) {
        json.disabled =
            !hasData;
    }

    if (sheets) {
        sheets.disabled =
            !hasData;
    }

    if (clear) {
        clear.disabled =
            !hasData;
    }

    if (
        multiScanActive
    ) {
        setScanning(true);
    }
}


// ============================================================
// SETTINGS DIALOG
// ============================================================

function openSettings() {
    const dialog =
        $("settingsDialog");

    if (!dialog) {
        return;
    }

    renderSettings();

    try {
        dialog.showModal();
    } catch {
        dialog.setAttribute(
            "open",
            ""
        );
    }
}

function closeSettings() {
    const dialog =
        $("settingsDialog");

    if (!dialog) {
        return;
    }

    try {
        dialog.close();
    } catch {
        dialog.removeAttribute(
            "open"
        );
    }
}

function setupSettings() {
    // Remove the old plan cap on page count without changing popup.html/css.
    const pages = $("maxPages");
    if (pages) {
        pages.removeAttribute("max");
        pages.title = "Choose how many pages to scan (no plan limit)";
    }
    // History is retained automatically until browser storage fills up.
    const history = $("maxHistory");
    if (history) {
        const historyRow = history.closest(".setting-input-row");
        if (historyRow) historyRow.style.display = "none";
    }
    // Update the existing settings copy for a genuinely free release.
    const planInfo = document.querySelector(".free-pro-info");
    if (planInfo) {
        const title = planInfo.querySelector("strong");
        const details = planInfo.querySelector("span");
        if (title) title.textContent = "Free Beta";
        if (details) details.textContent = "Unlimited use, no subscription required.";
    }

    const settingsBtn =
        $("settingsBtn");

    const closeButton =
        $("closeSettings");

    const saveButton =
        $("saveSettings");

    if (settingsBtn) {
        settingsBtn.addEventListener(
            "click",
            openSettings
        );
    }

    if (closeButton) {
        closeButton.addEventListener(
            "click",
            closeSettings
        );
    }

    if (saveButton) {
        saveButton.addEventListener(
            "click",
            saveSettings
        );
    }
}


// ============================================================
// PRO
// ============================================================

function setupProButton() {
    // Keep the existing popup.html and popup.css unchanged.
    // Hide the inactive Pro offer in this guest-only beta.
    const button = $("upgradeBtn");
    if (!button) return;

    const proCard = button.closest(".pro-card");
    if (proCard) {
        proCard.hidden = true;
        proCard.style.display = "none";
    } else {
        button.hidden = true;
        button.style.display = "none";
    }
}

// ============================================================
// LIVE BACKGROUND UPDATES
// ============================================================

function setupRuntimeUpdates() {
    chrome.runtime.onMessage.addListener(
        message => {
            if (
                !message ||
                typeof message !== "object"
            ) {
                return;
            }

            if (
                message.type ===
                "DATASET_UPDATED"
            ) {
                if (
                    message.state
                ) {
                    applyState(
                        message.state
                    );

                    renderAll();
                }

                if (
                    message.reason ===
                    "usage_updated" ||
                    message.reason ===
                    "usage_reset"
                ) {
                    updateUsageStatus();
                }

                if (
                    message.reason ===
                    "multi_scan_finished"
                ) {
                    setMultiScanState(
                        false
                    );

                    const jobMessage =
                        message.state;

                    if (
                        jobMessage
                    ) {
                        applyState(
                            jobMessage
                        );

                        renderAll();
                    }
                }

                return;
            }

            if (
                message.type ===
                "MULTI_SCAN_UPDATED"
            ) {
                const job =
                    message.job;

                if (!job) {
                    return;
                }

                const terminal =
                    [
                        "completed",
                        "error",
                        "limit",
                        "stopped"
                    ].includes(
                        job.status
                    );

                if (
                    terminal
                ) {
                    setMultiScanState(
                        false
                    );

                    void loadState();

                    if (
                        job.status ===
                        "completed"
                    ) {
                        showStatus(
                            "Multi-page extraction completed."
                        );
                    } else if (
                        job.status ===
                        "limit"
                    ) {
                        showStatus(
                            "Multi-page scan stopped.",
                            true
                        );
                    } else if (
                        job.status ===
                        "stopped"
                    ) {
                        showStatus(
                            "Multi-page extraction stopped."
                        );
                    } else {
                        showStatus(
                            job.error ||
                            "Multi-page extraction failed.",
                            true
                        );
                    }

                } else {
                    setMultiScanState(
                        true
                    );

                    showStatus(
                        `Scanning page ${
                            job.currentPage
                        } of ${
                            job.maxPages
                        }...`
                    );
                }

                return;
            }

            if (
                message.type ===
                "MULTI_SCAN_COMPLETE"
            ) {
                setMultiScanState(
                    false
                );

                void loadState();

                showStatus(
                    "Multi-page extraction completed."
                );

                return;
            }

            if (
                message.type ===
                "MULTI_SCAN_ERROR"
            ) {
                setMultiScanState(
                    false
                );

                void loadState();

                showStatus(
                    message.error ||
                    "Multi-page extraction failed.",
                    true
                );
            }
        }
    );
}


// ============================================================
// EVENTS
// ============================================================

function setupEvents() {
    if (eventsInitialized) {
        return;
    }

    eventsInitialized = true;

    $("scanBtn")
        ?.addEventListener(
            "click",
            scanPage
        );

    $("selectionBtn")
        ?.addEventListener(
            "click",
            startSelection
        );

    $("multiPageBtn")
        ?.addEventListener(
            "click",
            scanAllPages
        );

    $("applyFieldsBtn")
        ?.addEventListener(
            "click",
            applyFields
        );

    $("deleteSelectedBtn")
        ?.addEventListener(
            "click",
            deleteSelectedRows
        );

    $("csvBtn")
        ?.addEventListener(
            "click",
            downloadCSV
        );

    $("jsonBtn")
        ?.addEventListener(
            "click",
            downloadJSON
        );

    $("sheetBtn")
        ?.addEventListener(
            "click",
            copyForSheets
        );

    $("clearBtn")
        ?.addEventListener(
            "click",
            clearDataset
        );

    $("clearHistoryBtn")
        ?.addEventListener(
            "click",
            clearHistory
        );

    setupSearch();

    setupSettings();

    setupProButton();

    setupRuntimeUpdates();
}


// ============================================================
// INITIALIZATION
// ============================================================


async function initialize() {
    // Guest-only Free Beta: do not inject a signup/login panel.
    // The account code remains in the original backup.

    // Register all existing popup button handlers.
    setupEvents();
    Web2SheetAdsPopup.setup();

    // Load the existing dataset, settings, history and local state.
    await loadState();

    // No backend/authentication requests are needed to scan in Free Beta.

    // Check whether a multi-page job survived popup closure
    // or service-worker suspension.
    const jobResponse =
        await sendMessage({
            type: "GET_MULTI_SCAN_JOB"
        });

    if (
        jobResponse?.success &&
        jobResponse.job
    ) {
        const job = jobResponse.job;

        if (job.status === "running") {
            setMultiScanState(true);

            showStatus(
                `Multi-page extraction ${
                    job.waitingForNavigation
                        ? "waiting for the next page"
                        : `scanning page ${job.currentPage}`
                }...`
            );
        }
    }

    console.log("Web2Sheet popup ready.");
}

if (document.readyState === "loading") {
    document.addEventListener(
        "DOMContentLoaded",
        initialize,
        { once: true }
    );
} else {
    void initialize();
}
