// ============================================================
// WEB2SHEET V2
// background.js
// Production Hardened Build
// ============================================================

"use strict";
if (typeof importScripts === "function") importScripts("local-sync.js");

const STATE_KEY = "web2sheet_state_v2";
const JOB_KEY = "web2sheet_multi_job_v2";

const STATE_VERSION = 2;

// Public Free Beta: guest-only extraction.
// The original account/Pro implementation remains in the backup.
const FREE_BETA_MODE = true;

const PLAN_LIMITS = {
    free: {
        // No commercial plan quotas during the public Free Beta.
        maxRows: Number.MAX_SAFE_INTEGER,
        maxPages: Number.MAX_SAFE_INTEGER,
        maxHistory: Number.MAX_SAFE_INTEGER,
        dailyScans: Infinity
    },

    pro: {
        maxRows: 5000,
        maxPages: 50,
        maxHistory: 30,
        dailyScans: Infinity
    }
};

const DEFAULT_STATE = {
    version: STATE_VERSION,

    data: [],
    columns: [],
    selectedFields: [],
    history: [],

    settings: {
        autoDeduplicate: true,
        cleanText: true,
        preserveEmptyFields: false,
        maxPages: 3, // User-selected pages per multi-page job, not a plan cap.
        maxHistory: 10 // Legacy setting; all history is retained in Free Beta.
    },

    plan: "free",

    usage: {
        day: "",
        scans: 0
    },

    meta: {
        sourceTitle: "",
        sourceUrl: "",
        pageCount: 0,
        rowCount: 0,
        columnCount: 0,
        lastScanAt: null
    }
};

let singleScanLock = false;
let multiScanLock = false;
let pendingSelectionTabs = new Set();


/* ============================================================
   WEB2SHEET — BACKEND AUTHENTICATION
   Render API connection and secure extension token storage
   ============================================================ */

const WEB2SHEET_API_BASE_URL =
    "https://web2sheet-backend.onrender.com";

const WEB2SHEET_AUTH_STORAGE_KEY =
    "web2sheet_auth_v1";

async function getWeb2SheetAuth() {
    const result = await chrome.storage.local.get(
        WEB2SHEET_AUTH_STORAGE_KEY
    );

    return result[WEB2SHEET_AUTH_STORAGE_KEY] || null;
}

async function saveWeb2SheetAuth(auth) {
    await chrome.storage.local.set({
        [WEB2SHEET_AUTH_STORAGE_KEY]: auth
    });
}

async function clearWeb2SheetAuth() {
    await chrome.storage.local.remove(
        WEB2SHEET_AUTH_STORAGE_KEY
    );
}

async function web2SheetApiRequest(
    path,
    {
        method = "GET",
        body,
        authenticated = true
    } = {}
) {
    const headers = {
        "Accept": "application/json"
    };

    if (body !== undefined) {
        headers["Content-Type"] = "application/json";
    }

    if (authenticated) {
        const auth = await getWeb2SheetAuth();

        if (!auth || !auth.accessToken) {
            throw new Error(
                "Please log in to your Web2Sheet account."
            );
        }

        headers["Authorization"] =
            `Bearer ${auth.accessToken}`;
    }

    let response;

    try {
        response = await fetch(
            `${WEB2SHEET_API_BASE_URL}${path}`,
            {
                method,
                headers,
                body: body === undefined
                    ? undefined
                    : JSON.stringify(body)
            }
        );
    } catch {
        throw new Error(
            "Cannot reach the Web2Sheet server. Check your internet connection and try again."
        );
    }

    let result = {};

    try {
        result = await response.json();
    } catch {
        // The server did not return JSON.
    }

    if (!response.ok) {
        const detail = result.detail;

        const message =
            typeof detail === "string"
                ? detail
                : detail?.message ||
                  result.message ||
                  `Request failed (${response.status}).`;

        if (response.status === 401 && authenticated) {
            await clearWeb2SheetAuth();
        }

        const error = new Error(message);
        error.status = response.status;
        error.code = detail?.code || null;
        error.details = detail || null;

        throw error;
    }

    return result;
}

async function web2SheetLogin(email, password) {
    const result = await web2SheetApiRequest(
        "/login",
        {
            method: "POST",
            authenticated: false,
            body: { email, password }
        }
    );

    if (!result.access_token) {
        throw new Error(
            "The server did not return an access token."
        );
    }

    await saveWeb2SheetAuth({
        accessToken: result.access_token,
        email: result.user?.email || email,
        plan: result.user?.plan || "free"
    });

    return result;
}

async function web2SheetRegister(email, password) {
    return await web2SheetApiRequest(
        "/register",
        {
            method: "POST",
            authenticated: false,
            body: { email, password }
        }
    );
}

async function web2SheetGetUsage() {
    return await web2SheetApiRequest(
        "/api/extractions/usage"
    );
}

async function web2SheetLogout() {
    await clearWeb2SheetAuth();
    return { success: true };
}


/* ============================================================
   WEB2SHEET — AUTHENTICATION MESSAGE HANDLER
   Connects popup.js to the Render backend
   ============================================================ */

async function web2SheetRecordSuccessfulExtraction() {
    const auth = await getWeb2SheetAuth();

    if (!auth || !auth.accessToken) {
        return null;
    }

    return await web2SheetApiRequest(
        "/api/extractions/record",
        {
            method: "POST"
        }
    );
}



// ============================================================
// BASIC HELPERS
// ============================================================

function clone(value) {
    try {
        return JSON.parse(JSON.stringify(value));
    } catch {
        return value;
    }
}

function todayKey() {
    const now = new Date();

    return [
        now.getFullYear(),
        String(now.getMonth() + 1).padStart(2, "0"),
        String(now.getDate()).padStart(2, "0")
    ].join("-");
}

function getLimits(plan) {
    return PLAN_LIMITS[plan] || PLAN_LIMITS.free;
}

function isPlainObject(value) {
    return (
        value !== null &&
        typeof value === "object" &&
        !Array.isArray(value)
    );
}

function cleanText(value) {
    if (value === null || value === undefined) {
        return "";
    }

    return String(value)
        .replace(/\u00a0/g, " ")
        .replace(/\s+/g, " ")
        .trim();
}

function normalizeUrl(url) {
    try {
        const parsed = new URL(url);

        parsed.hash = "";

        let result = parsed.toString();

        if (result.endsWith("/")) {
            result = result.slice(0, -1);
        }

        return result;
    } catch {
        return String(url || "").trim();
    }
}

function validatePageUrl(url) {
    if (!url) {
        throw new Error("No webpage URL is available.");
    }

    let parsed;

    try {
        parsed = new URL(url);
    } catch {
        throw new Error("The current page URL is invalid.");
    }

    if (!["http:", "https:"].includes(parsed.protocol)) {
        throw new Error(
            "Web2Sheet can only scan normal HTTP or HTTPS webpages."
        );
    }

    return parsed.toString();
}

function clampInteger(value, min, max, fallback) {
    const number = Number(value);

    if (!Number.isFinite(number)) {
        return fallback;
    }

    return Math.min(
        max,
        Math.max(min, Math.round(number))
    );
}


// ============================================================
// STATE NORMALIZATION
// ============================================================

function normalizeSettings(settings, plan) {
    const limits = getLimits(plan);

    const source = isPlainObject(settings)
        ? settings
        : {};

    return {
        autoDeduplicate:
            source.autoDeduplicate !== false,

        cleanText:
            source.cleanText !== false,

        preserveEmptyFields:
            source.preserveEmptyFields === true,

        maxPages: clampInteger(
            source.maxPages,
            1,
            limits.maxPages,
            Math.min(3, limits.maxPages)
        ),

        maxHistory: clampInteger(
            source.maxHistory,
            1,
            limits.maxHistory,
            Math.min(10, limits.maxHistory)
        )
    };
}

function normalizeUsage(usage) {
    const source = isPlainObject(usage)
        ? usage
        : {};

    const day = String(source.day || "");

    if (day !== todayKey()) {
        return {
            day: todayKey(),
            scans: 0
        };
    }

    return {
        day,
        scans: Math.max(
            0,
            Math.floor(Number(source.scans) || 0)
        )
    };
}

function normalizeState(raw) {
    const source = isPlainObject(raw)
        ? raw
        : {};

    // Never trust an older local Pro flag in the free-only release.
    const plan = FREE_BETA_MODE
        ? "free"
        : (source.plan === "pro" ? "pro" : "free");

    const limits = getLimits(plan);

    const data = Array.isArray(source.data)
        ? source.data.filter(isPlainObject)
        : [];

    const columns = Array.isArray(source.columns)
        ? source.columns
            .map(cleanText)
            .filter(Boolean)
        : [];

    const selectedFields = Array.isArray(source.selectedFields)
        ? source.selectedFields
            .map(cleanText)
            .filter(Boolean)
        : [];

    const history = Array.isArray(source.history)
        ? source.history.filter(isPlainObject)
        : [];

    const metaSource = isPlainObject(source.meta)
        ? source.meta
        : {};

    const normalized = {
        version: STATE_VERSION,

        data,

        columns,

        selectedFields,

        history,

        settings: normalizeSettings(
            source.settings,
            plan
        ),

        plan,

        usage: normalizeUsage(
            source.usage
        ),

        meta: {
            sourceTitle:
                cleanText(metaSource.sourceTitle),

            sourceUrl:
                cleanText(metaSource.sourceUrl),

            pageCount:
                Math.max(
                    0,
                    Math.floor(
                        Number(metaSource.pageCount) || 0
                    )
                ),

            rowCount:
                data.length,

            columnCount:
                columns.length,

            lastScanAt:
                metaSource.lastScanAt || null
        }
    };

    return normalized;
}

async function getState() {
    try {
        const result = await chrome.storage.local.get(
            STATE_KEY
        );

        if (!result || !result[STATE_KEY]) {
            const initial = clone(DEFAULT_STATE);

            initial.usage.day = todayKey();

            await chrome.storage.local.set({
                [STATE_KEY]: initial
            });

            return initial;
        }

        const normalized = normalizeState(
            result[STATE_KEY]
        );

        const original = result[STATE_KEY];

        if (
            JSON.stringify(original) !==
            JSON.stringify(normalized)
        ) {
            await chrome.storage.local.set({
                [STATE_KEY]: normalized
            });
        }

        return normalized;

    } catch (error) {
        console.error(
            "Web2Sheet state recovery failed:",
            error
        );

        const fallback = clone(DEFAULT_STATE);

        fallback.usage.day = todayKey();

        try {
            await chrome.storage.local.set({
                [STATE_KEY]: fallback
            });
        } catch {
            // Ignore secondary storage failure.
        }

        return fallback;
    }
}

async function setState(state) {
    const normalized = normalizeState(state);

    await chrome.storage.local.set({
        [STATE_KEY]: normalized
    });

    return normalized;
}


// ============================================================
// JOB STORAGE
// ============================================================

async function getJob() {
    try {
        const result = await chrome.storage.local.get(
            JOB_KEY
        );

        const job = result?.[JOB_KEY];

        if (!job || !isPlainObject(job)) {
            return null;
        }

        return job;

    } catch (error) {
        console.error(
            "Web2Sheet job read failed:",
            error
        );

        return null;
    }
}

async function setJob(job) {
    if (!job) {
        await chrome.storage.local.remove(JOB_KEY);
        return null;
    }

    await chrome.storage.local.set({
        [JOB_KEY]: job
    });

    return job;
}

async function clearJob() {
    try {
        await chrome.storage.local.remove(JOB_KEY);
    } catch {
        // Ignore cleanup failure.
    }
}


// ============================================================
// BROADCASTING
// ============================================================

function broadcastStateUpdate(state, reason = "state_updated") {
    try {
        chrome.runtime.sendMessage({
            type: "DATASET_UPDATED",
            reason,
            state
        });
    } catch {
        // Popup may not be open.
    }
}

function broadcastJobUpdate(job) {
    try {
        chrome.runtime.sendMessage({
            type: "MULTI_SCAN_UPDATED",
            job
        });
    } catch {
        // Popup may not be open.
    }
}


// ============================================================
// USAGE / PLAN
// ============================================================

function usageRemaining(state) {
    const limits = getLimits(state.plan);

    if (!Number.isFinite(limits.dailyScans)) {
        return Infinity;
    }

    return Math.max(
        0,
        limits.dailyScans - state.usage.scans
    );
}


async function checkScanAllowed() {
    const state = await getState();
    const auth = await getWeb2SheetAuth();

    // Logged-in users: verify the authoritative server usage.
    if (!FREE_BETA_MODE && auth && auth.accessToken) {
        let serverUsage;

        try {
            serverUsage = await web2SheetGetUsage();
        } catch (error) {
            // Do not silently bypass the server quota if the
            // account is logged in but the server is unavailable.
            throw new Error(
                error.status === 401
                    ? "Your session has expired. Please log in again."
                    : "Unable to verify your extraction limit. Check your connection and try again."
            );
        }

        state.plan = serverUsage.plan || "free";
        state.usage.day = todayKey();

        if (Number.isFinite(serverUsage.used)) {
            state.usage.scans = serverUsage.used;
        }

        const saved = await setState(state);
        broadcastStateUpdate(saved, "usage_updated");

        if (
            serverUsage.is_pro !== true &&
            Number.isFinite(serverUsage.remaining) &&
            serverUsage.remaining <= 0
        ) {
            throw new Error(
                "Unable to verify extraction usage."
            );
        }

        return {
            state: saved,
            remaining: serverUsage.remaining,
            plan: serverUsage.plan,
            serverVerified: true
        };
    }

    // Logged-out users: retain the existing local limit.
    const limits = getLimits(state.plan);

    if (
        Number.isFinite(limits.dailyScans) &&
        state.usage.scans >= limits.dailyScans
    ) {
        throw new Error(
            "Unable to start extraction."
        );
    }

    return {
        state,
        remaining: usageRemaining(state),
        serverVerified: false
    };
}


async function consumeSuccessfulScan() {
    const state = await getState();
    const limits = getLimits(state.plan);

    // Check the existing local limit first.
    if (
        Number.isFinite(limits.dailyScans) &&
        state.usage.scans >= limits.dailyScans
    ) {
        throw new Error(
            "Extraction could not continue."
        );
    }

    // Logged-in users are recorded by the Render backend.
    // The backend is authoritative for their daily usage.
    const serverUsage = FREE_BETA_MODE
        ? null
        : await web2SheetRecordSuccessfulExtraction();

    if (serverUsage) {
        state.plan =
            serverUsage.plan || state.plan;

        state.usage.day = todayKey();

        if (Number.isFinite(serverUsage.used)) {
            state.usage.scans = serverUsage.used;
        } else {
            state.usage.scans += 1;
        }
    } else {
        // Preserve existing local usage for logged-out users.
        state.usage.day = todayKey();
        state.usage.scans += 1;
    }

    const saved = await setState(state);

    broadcastStateUpdate(
        saved,
        "usage_updated"
    );

    return saved;
}


async function resetUsage() {
    const state = await getState();

    state.usage = {
        day: todayKey(),
        scans: 0
    };

    const saved = await setState(state);

    broadcastStateUpdate(
        saved,
        "usage_reset"
    );

    return saved;
}


// ============================================================
// DATA NORMALIZATION
// ============================================================

function normalizeColumns(columns, rows) {
    const result = [];

    const add = (value) => {
        const name = cleanText(value);

        if (!name) {
            return;
        }

        if (!result.includes(name)) {
            result.push(name);
        }
    };

    if (Array.isArray(columns)) {
        for (const column of columns) {
            add(column);

            if (result.length >= 100) {
                break;
            }
        }
    }

    if (result.length === 0 && Array.isArray(rows)) {
        for (const row of rows) {
            if (!isPlainObject(row)) {
                continue;
            }

            for (const key of Object.keys(row)) {
                add(key);

                if (result.length >= 100) {
                    break;
                }
            }

            if (result.length >= 100) {
                break;
            }
        }
    }

    return result;
}

function normalizeRow(row, settings) {
    if (!isPlainObject(row)) {
        return null;
    }

    const result = {};

    for (const [rawKey, rawValue] of Object.entries(row)) {
        const key = cleanText(rawKey);

        if (!key) {
            continue;
        }

        let value = rawValue;

        if (
            value !== null &&
            typeof value === "object"
        ) {
            try {
                value = JSON.stringify(value);
            } catch {
                value = String(value);
            }
        }

        if (settings.cleanText) {
            value = cleanText(value);
        } else if (
            value !== null &&
            value !== undefined
        ) {
            value = String(value);
        }

        if (
            !settings.preserveEmptyFields &&
            !cleanText(value)
        ) {
            continue;
        }

        result[key] = value;
    }

    return Object.keys(result).length
        ? result
        : null;
}

function rowSignature(row) {
    const keys = Object.keys(row)
        .sort();

    return keys
        .map(
            key =>
                `${key.toLowerCase()}=${cleanText(row[key]).toLowerCase()}`
        )
        .join("|");
}

function deduplicateRows(rows) {
    const seen = new Map();
    const result = [];
    const missing = v => !cleanText(v) || ["Not disclosed in captured evidence","N/A (displayed)"].includes(cleanText(v));
    for (const row of rows) {
        const adID = row["Ad ID"] || row["Library ID"] || row["Creative ID"];
        const isAd = ["Meta Ad Library","Google Ads Transparency Center"].includes(row.Source) && adID;
        const signature = isAd ? "ad:"+row.Source+":"+adID : rowSignature(row);
        if (!signature) continue;
        if (seen.has(signature)) {
            if (isAd) {
                const idx = seen.get(signature), prior = result[idx];
                const updated = {...prior};
                // Preserve earlier observed details when a later capture hides the field.
                for (const [key,value] of Object.entries(row)) {
                    if (!missing(value) || !(key in updated) || (updated[key] === "Not disclosed in captured evidence" && value === "N/A (displayed)")) updated[key] = value;
                }
                // A spend value and its reported currency travel together; never infer currency.
                if (!missing(row["Ad spend (as displayed)"])) {
                    updated["Ad spend currency (as displayed)"] = row["Ad spend currency (as displayed)"] || "Not disclosed in captured evidence";
                }
                // Keep all previously observed media URLs. Never synthesize a media URL.
                for (const field of ["Image URLs","Video URLs","Video poster URLs","Embedded video links","Creative URL candidates","Visible link candidates"]) {
                    if (missing(row[field]) && missing(prior[field])) continue;
                    updated[field] = [...new Set([prior[field],row[field]].filter(v=>!missing(v)).flatMap(v=>String(v).split(" | ")))].join(" | ");
                }
                const media = [["Image URLs","image URL"],["Video URLs","video URL"],["Video poster URLs","video poster URL"],["Embedded video links","embedded video link"],["Creative URL (user supplied)","user-supplied creative URL"]].filter(([field])=>!missing(updated[field])).map(([,label])=>label);
                updated["Creative media observed"] = media.join(" | ") || "Not disclosed in captured evidence";
                result[idx] = updated;
            }
            continue;
        }
        seen.set(signature,result.length);
        result.push(row);
    }
    return result;
}

function alignRowsToColumns(rows, columns) {
    return rows.map(row => {
        const aligned = {};

        for (const column of columns) {
            aligned[column] =
                Object.prototype.hasOwnProperty.call(
                    row,
                    column
                )
                    ? row[column]
                    : "";
        }

        return aligned;
    });
}


// ============================================================
// HISTORY
// ============================================================

function makeHistorySnapshot(state) {
    return {
        timestamp: Date.now(),

        title:
            state.meta?.sourceTitle ||
            "Dataset",

        sourceUrl:
            state.meta?.sourceUrl ||
            "",

        data: clone(state.data),

        columns: clone(state.columns),

        selectedFields:
            clone(state.selectedFields),

        meta:
            clone(state.meta)
    };
}

function addHistorySnapshotToState(state) {
    const limits = getLimits(state.plan);

    const snapshot =
        makeHistorySnapshot(state);

    const existing =
        Array.isArray(state.history)
            ? state.history
            : [];

    state.history = [
        snapshot,
        ...existing
    ]; // Free Beta history is not capped by the plan.

    return state;
}


// ============================================================
// DATASET SAVE
// ============================================================

async function saveDataset(
    payload,
    mode = "replace",
    options = {}
) {
    if (!payload || !isPlainObject(payload)) {
        throw new Error(
            "Invalid extraction result."
        );
    }

    const state = await getState();
    const limits = getLimits(state.plan);

    const settings = state.settings;

    const incoming =
        payload.data ||
        payload.records ||
        payload.rows;

    if (!Array.isArray(incoming)) {
        throw new Error(
            "Extraction result does not contain rows."
        );
    }

    const normalizedIncoming = incoming
        .map(row =>
            normalizeRow(
                row,
                settings
            )
        )
        .filter(Boolean);

    if (!normalizedIncoming.length) {
        throw new Error(
            "No usable data was extracted."
        );
    }

    if (
        options.addHistory !== false &&
        state.data.length > 0
    ) {
        addHistorySnapshotToState(state);
    }

    let rows;

    if (mode === "append") {
        rows = [
            ...state.data,
            ...normalizedIncoming
        ];
    } else {
        rows = normalizedIncoming;
    }

    if (settings.autoDeduplicate) {
        rows = deduplicateRows(rows);
    }

    // Free Beta has no row-count subscription cap.

    let columns = normalizeColumns(
        payload.columns,
        rows
    );

    if (
        mode === "append" &&
        state.columns.length
    ) {
        columns = normalizeColumns(
            [
                ...state.columns,
                ...columns
            ],
            rows
        );
    }

    // Preserve all detected columns.

    rows = alignRowsToColumns(
        rows,
        columns
    );

    let selectedFields =
        Array.isArray(state.selectedFields)
            ? state.selectedFields.filter(
                field =>
                    columns.includes(field)
            )
            : [];

    if (
        payload.selectedFields &&
        Array.isArray(payload.selectedFields)
    ) {
        selectedFields =
            payload.selectedFields.filter(
                field =>
                    columns.includes(field)
            );
    }

    if (mode === "append" && ["ad-manual","ad-selected","meta-ad-page-scan"].includes(payload.meta?.extractionMethod)) selectedFields = columns.slice();

    const incomingMeta =
        isPlainObject(payload.meta)
            ? payload.meta
            : {};

    state.data = rows;
    state.columns = columns;
    state.selectedFields = selectedFields;

    state.meta = {
        ...state.meta,

        sourceTitle:
            cleanText(
                incomingMeta.sourceTitle ||
                state.meta.sourceTitle
            ),

        sourceUrl:
            cleanText(
                incomingMeta.sourceUrl ||
                state.meta.sourceUrl
            ),

        pageCount:
            Math.max(
                state.meta.pageCount || 0,
                Number(incomingMeta.pageCount) || 0,
                mode === "append"
                    ? state.meta.pageCount || 0
                    : 1
            ),

        rowCount: rows.length,

        columnCount: columns.length,

        lastScanAt:
            incomingMeta.scannedAt ||
            new Date().toISOString()
    };

    // Free Beta: commit the dataset and its usage increment together.
    // Do not count a scan if validation or storage fails.
    if (FREE_BETA_MODE && options.countAsExtraction === true) {
        const day = todayKey();
        if (state.usage.day !== day) {
            state.usage = { day, scans: 0 };
        }
        // Usage is informational only; never block a guest scan.
        state.usage.scans += 1;
    }

    const saved = await setState(state);

    broadcastStateUpdate(
        saved,
        mode === "append"
            ? "multi_page_append"
            : "extraction_saved"
    );

    if (globalThis.Web2SheetLocalSync && ["ad-manual","ad-selected","meta-ad-page-scan"].includes(payload.meta?.extractionMethod)) {
        // Send the original capture, not the merged dataset (preserves historical status/metrics).
        await globalThis.Web2SheetLocalSync.capture(incoming).catch(() => {});
    }
    return saved;
}


// ============================================================
// TAB / CONTENT SCRIPT
// ============================================================

async function getActiveTab() {
    const tabs = await chrome.tabs.query({
        active: true,
        currentWindow: true
    });

    return tabs?.[0] || null;
}

async function getTab(tabId) {
    if (!tabId) {
        return null;
    }

    try {
        return await chrome.tabs.get(tabId);
    } catch {
        return null;
    }
}

function validateTabForScanning(tab) {
    if (!tab) {
        throw new Error(
            "No active browser tab was found."
        );
    }

    validatePageUrl(tab.url);

    return tab;
}

function runtimeSendMessage(tabId, message) {
    return new Promise((resolve, reject) => {
        chrome.tabs.sendMessage(
            tabId,
            message,
            response => {
                const error =
                    chrome.runtime.lastError;

                if (error) {
                    reject(
                        new Error(
                            error.message ||
                            "Could not communicate with the webpage."
                        )
                    );

                    return;
                }

                resolve(response);
            }
        );
    });
}

async function pingContentScript(tabId) {
    try {
        const response =
            await runtimeSendMessage(
                tabId,
                {
                    type: "PING"
                }
            );

        return response?.success === true;

    } catch {
        return false;
    }
}

async function ensureContentScript(tabId) {
    const tab = await getTab(tabId);

    validateTabForScanning(tab);

    if (
        await pingContentScript(tabId)
    ) {
        return true;
    }

    try {
        await chrome.scripting.executeScript({
            target: {
                tabId
            },
            files: [
                "ad-evidence.js", "ads-content.js", "content.js"
            ]
        });
    } catch (error) {
        throw new Error(
            "Web2Sheet cannot access this page. " +
            "Open a normal webpage and make sure the extension has permission to access it."
        );
    }

    await new Promise(
        resolve =>
            setTimeout(resolve, 150)
    );

    if (
        await pingContentScript(tabId)
    ) {
        return true;
    }

    throw new Error(
        "Web2Sheet could not connect to the webpage."
    );
}

async function sendToTab(
    tabId,
    message
) {
    await ensureContentScript(tabId);

    return runtimeSendMessage(
        tabId,
        message
    );
}


// ============================================================
// SINGLE PAGE SCAN
// ============================================================

function isMetaLibraryPage(value) {
    try {
        const u=new URL(value);
        return u.protocol==="https:" && ["facebook.com","www.facebook.com","m.facebook.com"].includes(u.hostname) && /^\/ads\/library\/?$/.test(u.pathname);
    } catch { return false; }
}

async function scanPage(
    tabId,
    options = {}
) {
    if (singleScanLock) {
        throw new Error(
            "Another extraction is already running."
        );
    }

    const existingJob =
        await getJob();

    if (
        existingJob &&
        existingJob.status === "running"
    ) {
        throw new Error(
            "A multi-page extraction is already running."
        );
    }

    singleScanLock = true;

    try {
        await checkScanAllowed();

        const tab =
            validateTabForScanning(
                await getTab(tabId)
            );

        const metaPage = isMetaLibraryPage(tab.url);
        if (metaPage && options.authorizedMetaScan !== true) {
            throw new Error("Enable authorized collection for Meta Ad Library before using Scan Page.");
        }
        const response =
            await sendToTab(
                tabId,
                metaPage ? {type:"SCAN_META_AD_LIBRARY",authorized:true} : {
                    type: "SCAN_PAGE",
                    template:
                        options.template ||
                        "general",
                    multiPage: false,
                    pageNumber: 1
                }
            );

        if (
            !response ||
            response.success !== true
        ) {
            throw new Error(
                response?.error ||
                "The webpage could not be scanned."
            );
        }

        if (
            !Array.isArray(response.data) ||
            response.data.length === 0
        ) {
            throw new Error(
                "No usable data was found on this page."
            );
        }

        // In the guest beta, save and count in one storage operation.
        // Keep the existing server-side flow when Pro is enabled later.
        if (!FREE_BETA_MODE) {
            await consumeSuccessfulScan();
        }

        const saved =
            await saveDataset(
                response,
                metaPage ? "append" : "replace",
                {
                    addHistory: true,
                    countAsExtraction: FREE_BETA_MODE
                }
            );

        return {
            success: true,
            state: saved,
            result: response,
            usage: saved.usage,
            remaining:
                usageRemaining(saved)
        };

    } finally {
        singleScanLock = false;
    }
}


// ============================================================
// SELECTION
// ============================================================

async function startSelection(
    tabId,
    options = {}
) {
    const existingJob =
        await getJob();

    if (
        existingJob &&
        existingJob.status === "running"
    ) {
        throw new Error(
            "Stop the current multi-page extraction before using Select Data."
        );
    }

    await checkScanAllowed();

    const tab =
        validateTabForScanning(
            await getTab(tabId)
        );

    const response =
        await sendToTab(
            tabId,
            {
                type: "START_SELECTION",
                template:
                    options.template ||
                    "general"
            }
        );

    if (
        !response ||
        response.success !== true
    ) {
        throw new Error(
            response?.error ||
            "Could not start Select Data mode."
        );
    }

    pendingSelectionTabs.add(
        tab.id
    );

    return {
        success: true,
        message:
            "Select a record on the webpage."
    };
}

async function handleSelectionResult(
    tabId,
    payload
) {
    if (
        !payload ||
        payload.success !== true
    ) {
        throw new Error(
            payload?.error ||
            "Selection extraction failed."
        );
    }

    if (
        !Array.isArray(payload.data) ||
        payload.data.length === 0
    ) {
        throw new Error(
            "The selected element did not contain usable data."
        );
    }

    pendingSelectionTabs.delete(tabId);

    await checkScanAllowed();

    if (!FREE_BETA_MODE) {
        await consumeSuccessfulScan();
    }

    const saved =
        await saveDataset(
            payload,
            payload.meta?.extractionMethod === "ad-selected" ? "append" : "replace",
            {
                addHistory: true,
                countAsExtraction: FREE_BETA_MODE
            }
        );

    return {
        success: true,
        state: saved,
        usage: saved.usage,
        remaining:
            usageRemaining(saved)
    };
}


// ============================================================
// MULTI-PAGE
// ============================================================

function createMultiJob(
    tab,
    maxPages,
    template
) {
    return {
        status: "running",

        tabId: tab.id,

        currentPage: 1,

        maxPages,

        template:
            template || "general",

        expectedUrl:
            normalizeUrl(tab.url),

        waitingForNavigation: false,

        startedAt:
            Date.now(),

        completedAt: null,

        error: "",

        limitReached: false,

        pagesExtracted: 0,

        actionId:
            `${Date.now()}_${Math.random()
                .toString(36)
                .slice(2)}`
    };
}

async function startMultiScan(
    tabId,
    requestedPages,
    template
) {
    if (multiScanLock) {
        throw new Error(
            "A multi-page extraction is already running."
        );
    }

    const existingJob =
        await getJob();

    if (
        existingJob &&
        existingJob.status === "running"
    ) {
        throw new Error(
            "A multi-page extraction is already running."
        );
    }

    const allowance =
        await checkScanAllowed();

    const state =
        allowance.state;

    const limits =
        getLimits(state.plan);

    const maxPages =
        clampInteger(
            requestedPages,
            1,
            limits.maxPages,
            Math.min(
                state.settings.maxPages,
                limits.maxPages
            )
        );

    const tab =
        validateTabForScanning(
            await getTab(tabId)
        );

    if (maxPages < 1) {
        throw new Error(
            "Maximum pages must be at least 1."
        );
    }

    multiScanLock = true;

    try {
        // Preserve the current dataset as history once.
        if (state.data.length > 0) {
            addHistorySnapshotToState(
                state
            );
        }

        // Start with a clean dataset.
        state.data = [];
        state.columns = [];
        state.selectedFields = [];

        state.meta = {
            sourceTitle:
                cleanText(tab.title),

            sourceUrl:
                cleanText(tab.url),

            pageCount: 0,

            rowCount: 0,

            columnCount: 0,

            lastScanAt: null
        };

        const saved =
            await setState(state);

        broadcastStateUpdate(
            saved,
            "multi_scan_started"
        );

        const job =
            createMultiJob(
                tab,
                maxPages,
                template
            );

        await setJob(job);

        broadcastJobUpdate(job);

        // The lock is not kept forever while navigation occurs.
        // Persistent JOB_KEY is the source of truth.
        multiScanLock = false;

        void continueMultiScan();

        return {
            success: true,
            job
        };

    } catch (error) {
        multiScanLock = false;
        throw error;
    }
}

async function finishMultiScan(
    status,
    error = "",
    limitReached = false
) {
    const job =
        await getJob();

    if (!job) {
        return null;
    }

    job.status = status;
    job.error = error || "";
    job.limitReached =
        limitReached === true;
    job.completedAt = Date.now();
    job.waitingForNavigation = false;

    await setJob(job);

    const state =
        await getState();

    broadcastJobUpdate(job);

    broadcastStateUpdate(
        state,
        "multi_scan_finished"
    );

    return job;
}

async function continueMultiScan() {
    if (multiScanLock) {
        return;
    }

    multiScanLock = true;

    try {
        const job =
            await getJob();

        if (
            !job ||
            job.status !== "running"
        ) {
            return;
        }

        if (
            job.waitingForNavigation
        ) {
            return;
        }

        const tab =
            await getTab(job.tabId);

        if (!tab) {
            await finishMultiScan(
                "error",
                "The browser tab was closed."
            );

            return;
        }

        try {
            validatePageUrl(tab.url);
        } catch {
            await finishMultiScan(
                "error",
                "The current page cannot be scanned."
            );

            return;
        }

        const normalizedCurrent =
            normalizeUrl(tab.url);

        if (
            job.expectedUrl &&
            normalizedCurrent !==
            normalizeUrl(job.expectedUrl)
        ) {
            await finishMultiScan(
                "error",
                "The page changed unexpectedly during multi-page extraction."
            );

            return;
        }

        let allowance;

        try {
            allowance =
                await checkScanAllowed();
        } catch (error) {
            await finishMultiScan(
                "limit",
                error.message,
                true
            );

            return;
        }

        if (
            Number.isFinite(allowance.remaining) &&
            allowance.remaining <= 0
        ) {
            await finishMultiScan(
                "limit",
                "Extraction could not continue.",
                true
            );

            return;
        }

        const response =
            await sendToTab(
                job.tabId,
                {
                    type: "SCAN_PAGE",
                    template:
                        job.template ||
                        "general",
                    multiPage: true,
                    pageNumber:
                        job.currentPage
                }
            );

        if (
            !response ||
            response.success !== true
        ) {
            throw new Error(
                response?.error ||
                "Page extraction failed."
            );
        }

        if (
            !Array.isArray(response.data) ||
            response.data.length === 0
        ) {
            throw new Error(
                `No usable data was found on page ${job.currentPage}.`
            );
        }

        // Save and count together for guest scans. A failed save
        // must not consume one of the ten daily extractions.
        const serverUsageState = FREE_BETA_MODE
            ? null
            : await consumeSuccessfulScan();

        const savedPageState = await saveDataset(
            response,
            "append",
            {
                addHistory: false,
                countAsExtraction: FREE_BETA_MODE
            }
        );

        const usageState = FREE_BETA_MODE
            ? savedPageState
            : serverUsageState;

        job.pagesExtracted =
            Math.max(
                job.pagesExtracted || 0,
                job.currentPage
            );

            await setJob(job);

        const stateAfterSave =
            await getState();

        broadcastJobUpdate(job);

        // Maximum page count reached.
        if (
            job.currentPage >=
            job.maxPages
        ) {
            await finishMultiScan(
                "completed"
            );

            return;
        }

        // Find next page.
        const nextResponse =
            await sendToTab(
                job.tabId,
                {
                    type: "GET_NEXT_PAGE"
                }
            );

        if (
            !nextResponse ||
            nextResponse.success !== true ||
            !nextResponse.url
        ) {
            await finishMultiScan(
                "completed"
            );

            return;
        }

        const nextUrl =
            normalizeUrl(
                nextResponse.url
            );

        if (
            !nextUrl ||
            nextUrl ===
            normalizedCurrent
        ) {
            await finishMultiScan(
                "completed"
            );

            return;
        }

        if (
            usageState.usage &&
            Number.isFinite(
                getLimits(
                    usageState.plan
                ).dailyScans
            ) &&
            usageRemaining(
                usageState
            ) <= 0
        ) {
            await finishMultiScan(
                "limit",
                "Extraction could not continue.",
                true
            );

            return;
        }

        job.currentPage += 1;

        job.expectedUrl = nextUrl;

        job.waitingForNavigation = true;

        await setJob(job);

        broadcastJobUpdate(job);

        try {
            await chrome.tabs.update(
                job.tabId,
                {
                    url: nextResponse.url
                }
            );
        } catch (error) {
            await finishMultiScan(
                "error",
                "Could not navigate to the next page."
            );
        }

    } catch (error) {
        console.error(
            "Web2Sheet multi-page error:",
            error
        );

        const message =
            error?.message ||
            "Multi-page extraction failed.";

        if (
            message
                .toLowerCase()
                .includes("daily extraction limit")
        ) {
            await finishMultiScan(
                "limit",
                message,
                true
            );
        } else {
            await finishMultiScan(
                "error",
                message
            );
        }

    } finally {
        multiScanLock = false;
    }
}

async function stopMultiScan() {
    const job =
        await getJob();

    if (
        !job ||
        job.status !== "running"
    ) {
        return {
            success: false,
            message:
                "No multi-page extraction is running."
        };
    }

    job.status = "stopped";
    job.completedAt = Date.now();
    job.waitingForNavigation = false;

    await setJob(job);

    broadcastJobUpdate(job);

    return {
        success: true,
        job
    };
}


// ============================================================
// DATASET EDITING
// ============================================================

async function updateCell(payload) {
    const state = await getState();

    const rowIndex =
        Number(payload?.rowIndex);

    const column =
        cleanText(payload?.column);

    if (
        !Number.isInteger(rowIndex) ||
        rowIndex < 0 ||
        rowIndex >= state.data.length
    ) {
        throw new Error(
            "Invalid row."
        );
    }

    if (!column) {
        throw new Error(
            "Invalid column."
        );
    }

    addHistorySnapshotToState(state);

    if (!isPlainObject(state.data[rowIndex])) {
        state.data[rowIndex] = {};
    }

    state.data[rowIndex][column] =
        state.settings.cleanText
            ? cleanText(payload.value)
            : String(
                payload.value ?? ""
            );

    if (!state.columns.includes(column)) {
        state.columns.push(column);
    }

    // Free Beta keeps every column.

    state.data =
        alignRowsToColumns(
            state.data,
            state.columns
        );

    state.meta.rowCount =
        state.data.length;

    state.meta.columnCount =
        state.columns.length;

    const saved =
        await setState(state);

    broadcastStateUpdate(
        saved,
        "cell_updated"
    );

    return saved;
}

async function updateRows(rows) {
    const state = await getState();

    if (!Array.isArray(rows)) {
        throw new Error(
            "Invalid rows."
        );
    }

    const normalizedRows =
        rows
            .map(row =>
                normalizeRow(
                    row,
                    state.settings
                )
            )
            .filter(Boolean);

    addHistorySnapshotToState(state);

    state.data =
        state.settings.autoDeduplicate
            ? deduplicateRows(
                normalizedRows
            )
            : normalizedRows;

    // Free Beta keeps every normalized row.

    state.columns =
        normalizeColumns(
            state.columns,
            state.data
        );

    state.data =
        alignRowsToColumns(
            state.data,
            state.columns
        );

    state.selectedFields =
        state.selectedFields.filter(
            field =>
                state.columns.includes(field)
        );

    state.meta.rowCount =
        state.data.length;

    state.meta.columnCount =
        state.columns.length;

    const saved =
        await setState(state);

    broadcastStateUpdate(
        saved,
        "rows_updated"
    );

    return saved;
}

async function updateColumns(columns) {
    const state = await getState();

    if (!Array.isArray(columns)) {
        throw new Error(
            "Invalid columns."
        );
    }

    addHistorySnapshotToState(state);

    state.columns =
        normalizeColumns(
            columns,
            state.data
        );

    state.data =
        alignRowsToColumns(
            state.data,
            state.columns
        );

    state.selectedFields =
        state.selectedFields.filter(
            field =>
                state.columns.includes(field)
        );

    state.meta.columnCount =
        state.columns.length;

    state.meta.rowCount =
        state.data.length;

    const saved =
        await setState(state);

    broadcastStateUpdate(
        saved,
        "columns_updated"
    );

    return saved;
}

async function updateSelectedFields(
    selectedFields
) {
    const state = await getState();

    if (!Array.isArray(selectedFields)) {
        throw new Error(
            "Invalid selected fields."
        );
    }

    state.selectedFields =
        selectedFields
            .map(cleanText)
            .filter(
                field =>
                    state.columns.includes(field)
            );

    const saved =
        await setState(state);

    broadcastStateUpdate(
        saved,
        "selected_fields_updated"
    );

    return saved;
}


// ============================================================
// SETTINGS
// ============================================================

async function updateSettings(
    incoming
) {
    const state = await getState();

    if (!isPlainObject(incoming)) {
        throw new Error(
            "Invalid settings."
        );
    }

    state.settings =
        normalizeSettings(
            {
                ...state.settings,
                ...incoming
            },
            state.plan
        );

    const saved =
        await setState(state);

    broadcastStateUpdate(
        saved,
        "settings_updated"
    );

    return saved;
}


// ============================================================
// HISTORY RESTORE / CLEAR
// ============================================================

async function restoreHistory(
    index
) {
    const state = await getState();

    const historyIndex =
        Number(index);

    if (
        !Number.isInteger(historyIndex) ||
        historyIndex < 0 ||
        historyIndex >= state.history.length
    ) {
        throw new Error(
            "Invalid history entry."
        );
    }

    // Copy the target BEFORE changing history.
    const target =
        clone(
            state.history[historyIndex]
        );

    if (!target) {
        throw new Error(
            "The selected history entry is invalid."
        );
    }

    // Save current state as a new history entry.
    if (state.data.length > 0) {
        addHistorySnapshotToState(state);
    }

    state.data =
        Array.isArray(target.data)
            ? target.data
            : [];

    state.columns =
        Array.isArray(target.columns)
            ? target.columns
            : normalizeColumns(
                [],
                state.data
            );

    state.selectedFields =
        Array.isArray(target.selectedFields)
            ? target.selectedFields.filter(
                field =>
                    state.columns.includes(field)
            )
            : [];

    state.meta = {
        ...state.meta,
        ...(isPlainObject(target.meta)
            ? target.meta
            : {}),

        rowCount:
            state.data.length,

        columnCount:
            state.columns.length
    };

    const saved =
        await setState(state);

    broadcastStateUpdate(
        saved,
        "history_restored"
    );

    return saved;
}

async function clearHistory() {
    const state = await getState();

    state.history = [];

    const saved =
        await setState(state);

    broadcastStateUpdate(
        saved,
        "history_cleared"
    );

    return saved;
}

async function clearData() {
    const state = await getState();

    if (state.data.length > 0) {
        addHistorySnapshotToState(
            state
        );
    }

    state.data = [];
    state.columns = [];
    state.selectedFields = [];

    state.meta = {
        sourceTitle: "",
        sourceUrl: "",
        pageCount: 0,
        rowCount: 0,
        columnCount: 0,
        lastScanAt: null
    };

    const saved =
        await setState(state);

    broadcastStateUpdate(
        saved,
        "dataset_cleared"
    );

    return saved;
}


// ============================================================
// MESSAGE ROUTER
// ============================================================

chrome.runtime.onMessage.addListener(
    (message, sender, sendResponse) => {
        (async () => {
            try {
                const type =
                    message?.type;

                // These are notifications broadcast to the popup.
                // The service worker may also receive its own broadcast.
                if ([
                    "DATASET_UPDATED",
                    "MULTI_SCAN_UPDATED",
                    "MULTI_SCAN_COMPLETE",
                    "MULTI_SCAN_ERROR"
                ].includes(type)) {
                    sendResponse({ success: true, ignored: true });
                    return;
                }

                // Beta release: login/signup/remote usage are intentionally off.
                if (FREE_BETA_MODE && typeof type === "string" && type.startsWith("AUTH_")) {
                    sendResponse({
                        success: false,
                        error: "Accounts are not available during the free beta. You can scan without logging in."
                    });
                    return;
                }

                switch (type) {
                    
                    case "AUTH_LOGIN": {
                        const result =
                            await web2SheetLogin(
                                message.email,
                                message.password
                            );

                        const usage =
                            await web2SheetGetUsage();

                        const auth =
                            await getWeb2SheetAuth();

                        if (auth) {
                            await saveWeb2SheetAuth({
                                ...auth,
                                plan: usage.plan || "free"
                            });
                        }

                        sendResponse({
                            success: true,
                            user: result.user || {
                                email:
                                    auth?.email ||
                                    message.email,
                                plan:
                                    usage.plan ||
                                    "free"
                            },
                            usage
                        });

                        return;
                    }

                    case "AUTH_REGISTER": {
                        const result =
                            await web2SheetRegister(
                                message.email,
                                message.password
                            );

                        sendResponse({
                            success: true,
                            ...result
                        });

                        return;
                    }

                    case "AUTH_LOGOUT": {
                        await web2SheetLogout();

                        sendResponse({
                            success: true
                        });

                        return;
                    }

                    case "AUTH_GET_STATUS": {
                        const auth =
                            await getWeb2SheetAuth();

                        sendResponse({
                            success: true,
                            loggedIn: Boolean(
                                auth?.accessToken
                            ),
                            user: auth?.accessToken
                                ? {
                                    email: auth.email || "",
                                    plan: auth.plan || "free"
                                }
                                : null
                        });

                        return;
                    }

                    case "AUTH_GET_USAGE": {
                        const auth =
                            await getWeb2SheetAuth();

                        if (
                            !auth ||
                            !auth.accessToken
                        ) {
                            sendResponse({
                                success: false,
                                loggedIn: false,
                                message:
                                    "Please log in to your Web2Sheet account."
                            });

                            return;
                        }

                        const usage =
                            await web2SheetGetUsage();

                        await saveWeb2SheetAuth({
                            ...auth,
                            plan: usage.plan || "free"
                        });

                        sendResponse({
                            success: true,
                            loggedIn: true,
                            usage
                        });

                        return;
                    }


                    case "GET_STATE": {
                        const state =
                            await getState();

                        sendResponse({
                            success: true,
                            state,
                            remaining:
                                usageRemaining(state)
                        });

                        return;
                    }

                    case "GET_PLAN": {
                        const state =
                            await getState();

                        sendResponse({
                            success: true,
                            plan: state.plan,
                            limits:
                                getLimits(
                                    state.plan
                                ),
                            usage:
                                state.usage,
                            remaining:
                                usageRemaining(state)
                        });

                        return;
                    }

                    case "GET_USAGE": {
                        const state =
                            await getState();

                        sendResponse({
                            success: true,
                            usage:
                                state.usage,
                            remaining:
                                usageRemaining(state),
                            plan:
                                state.plan
                        });

                        return;
                    }

                    case "RESET_USAGE": {
                        // No quota applies. This message is deliberately inert.
                        sendResponse({
                            success: true,
                            message: "Free Beta has no daily extraction quota."
                        });
                        return;
                    }

                    case "LOCAL_DB_STATUS":
                    case "LOCAL_DB_PAIR":
                    case "LOCAL_DB_RETRY":
                    case "LOCAL_DB_DISCONNECT":
                    case "LOCAL_DB_SYNC_SAVED": {
                        if (sender.tab) throw new Error("Local database controls are available only from the extension popup.");
                        const sync=globalThis.Web2SheetLocalSync;
                        if(!sync)throw new Error("Local database extension module unavailable.");
                        let result;
                        if(message.type==="LOCAL_DB_STATUS")result=await sync.status();
                        else if(message.type==="LOCAL_DB_PAIR")result=await sync.pair(message.token);
                        else if(message.type==="LOCAL_DB_RETRY")result=await sync.retry();
                        else if(message.type==="LOCAL_DB_DISCONNECT")result=await sync.disconnect();
                        else result=await sync.capture((await getState()).data);
                        sendResponse({success:true,sync:result});
                        return;
                    }
                    case "SCAN_PAGE": {
                        const tab =
                            sender.tab ||
                            await getActiveTab();

                        if (!tab?.id) {
                            throw new Error(
                                "No active webpage found."
                            );
                        }

                        const result =
                            await scanPage(
                                tab.id,
                                {
                                    template:
                                        message.template ||
                                        "general",
                                    authorizedMetaScan:message.authorizedMetaScan === true
                                }
                            );

                        sendResponse(
                            result
                        );

                        return;
                    }

                    case "SCAN_SELECTION": {
                        const tab =
                            sender.tab ||
                            await getActiveTab();

                        if (!tab?.id) {
                            throw new Error(
                                "No active webpage found."
                            );
                        }

                        const result =
                            await startSelection(
                                tab.id,
                                {
                                    template:
                                        message.template ||
                                        "general"
                                }
                            );

                        sendResponse(
                            result
                        );

                        return;
                    }

                    case "SELECTION_RESULT": {
                        const tabId =
                            sender.tab?.id;

                        if (!tabId) {
                            throw new Error(
                                "Selection source tab is unavailable."
                            );
                        }

                        const result =
                            await handleSelectionResult(
                                tabId,
                                message
                            );

                        sendResponse(
                            result
                        );

                        return;
                    }

                    case "SAVE_DATASET": {
                        const saved =
                            await saveDataset(
                                message.payload ||
                                message,
                                message.mode ||
                                "replace",
                                {
                                    addHistory:
                                        message.addHistory !== false
                                }
                            );

                        sendResponse({
                            success: true,
                            state: saved
                        });

                        return;
                    }

                    case "SCAN_ALL_PAGES":
                    case "START_MULTI_SCAN": {
                        const tab =
                            sender.tab ||
                            await getActiveTab();

                        if (!tab?.id) {
                            throw new Error(
                                "No active webpage found."
                            );
                        }

                        const result =
                            await startMultiScan(
                                tab.id,
                                message.maxPages,
                                message.template ||
                                "general"
                            );

                        sendResponse(
                            result
                        );

                        return;
                    }

                    case "GET_MULTI_SCAN_JOB": {
                        sendResponse({
                            success: true,
                            job:
                                await getJob()
                        });

                        return;
                    }

                    case "STOP_MULTI_SCAN": {
                        sendResponse(
                            await stopMultiScan()
                        );

                        return;
                    }

                    case "UPDATE_CELL": {
                        const state =
                            await updateCell(
                                message
                            );

                        sendResponse({
                            success: true,
                            state
                        });

                        return;
                    }

                    case "UPDATE_ROWS": {
                        const state =
                            await updateRows(
                                message.rows
                            );

                        sendResponse({
                            success: true,
                            state
                        });

                        return;
                    }

                    case "UPDATE_COLUMNS": {
                        const state =
                            await updateColumns(
                                message.columns
                            );

                        sendResponse({
                            success: true,
                            state
                        });

                        return;
                    }

                    case "UPDATE_SELECTED_FIELDS": {
                        const state =
                            await updateSelectedFields(
                                message.selectedFields
                            );

                        sendResponse({
                            success: true,
                            state
                        });

                        return;
                    }

                    case "UPDATE_SETTINGS": {
                        const state =
                            await updateSettings(
                                message.settings
                            );

                        sendResponse({
                            success: true,
                            state
                        });

                        return;
                    }

                    case "CLEAR_DATA": {
                        const state =
                            await clearData();

                        sendResponse({
                            success: true,
                            state
                        });

                        return;
                    }

                    case "CLEAR_HISTORY": {
                        const state =
                            await clearHistory();

                        sendResponse({
                            success: true,
                            state
                        });

                        return;
                    }

                    case "RESTORE_HISTORY": {
                        const state =
                            await restoreHistory(
                                message.index
                            );

                        sendResponse({
                            success: true,
                            state
                        });

                        return;
                    }

                    
                    case "PING": {
                        sendResponse({
                            success: true,
                            version:
                                STATE_VERSION
                        });

                        return;
                    }

                    default:
                        throw new Error(
                            `Unknown message type: ${type || "undefined"}`
                        );

                }

            } catch (error) {
                console.error(
                    "Web2Sheet message error:",
                    error
                );

                sendResponse({
                    success: false,
                    error:
                        error?.message ||
                        "Web2Sheet operation failed."
                });
            }
        })();

        return true;
    }
);


// ============================================================
// NAVIGATION RECOVERY
// ============================================================

chrome.tabs.onUpdated.addListener(
    async (tabId, changeInfo, tab) => {
        if (
            changeInfo.status !== "complete"
        ) {
            return;
        }

        const job =
            await getJob();

        if (
            !job ||
            job.status !== "running" ||
            job.tabId !== tabId
        ) {
            return;
        }

        const currentUrl =
            normalizeUrl(tab.url);

        const expectedUrl =
            normalizeUrl(
                job.expectedUrl
            );

        if (
            currentUrl !== expectedUrl
        ) {
            await finishMultiScan(
                "error",
                "Navigation did not reach the expected next page."
            );

            return;
        }

        job.waitingForNavigation =
            false;

        await setJob(job);

        broadcastJobUpdate(job);

        // Give dynamic pages a short period to render.
        setTimeout(
            () => {
                void continueMultiScan();
            },
            700
        );
    }
);

chrome.tabs.onRemoved.addListener(
    async tabId => {
        const job =
            await getJob();

        if (
            job &&
            job.status === "running" &&
            job.tabId === tabId
        ) {
            await finishMultiScan(
                "error",
                "The webpage tab was closed."
            );
        }
    }
);


// ============================================================
// STARTUP / INSTALL
// ============================================================

chrome.runtime.onInstalled.addListener(
    async () => {
        const state =
            await getState();

        await setState(state);

        console.log(
            "Web2Sheet installed/updated."
        );
    }
);

chrome.runtime.onStartup.addListener(
    async () => {
        const state =
            await getState();

        await setState(state);

        const job =
            await getJob();

        if (
            job &&
            job.status === "running"
        ) {
            const tab =
                await getTab(
                    job.tabId
                );

            if (!tab) {
                await finishMultiScan(
                    "error",
                    "The multi-page tab is no longer available."
                );

                return;
            }

            if (
                job.waitingForNavigation
            ) {
                return;
            }

            void continueMultiScan();
        }
    }
);