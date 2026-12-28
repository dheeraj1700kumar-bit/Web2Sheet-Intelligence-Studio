// ============================================================
// WEB2SHEET V2
// content.js
// Production Hardened Structured Extraction Engine
// ============================================================

(() => {
    "use strict";

    if (window.__WEB2SHEET_CONTENT_LOADED__) {
        return;
    }

    window.__WEB2SHEET_CONTENT_LOADED__ = true;

    const VERSION = "3.4.0";

    // Free Beta: no plan-based row cap. The following much higher technical
    // ceilings protect the browser against pathological or enormous webpages.
    const MAX_RECORDS = 25000;
    const MAX_TEXT_LENGTH = 10000;
    const MAX_SCAN_ELEMENTS = 100000;

    let selectionMode = false;
    let selectionTemplate = "general";

    let hoverHandler = null;
    let clickHandler = null;
    let selectionKeyHandler = null;
    const isAdSelection = () => ["meta_ad_library","google_ads_transparency"].includes(selectionTemplate);

    let highlightedElement = null;
    let highlightSnapshot = null;

    let lastScanTime = 0;


    // ========================================================
    // BASIC HELPERS
    // ========================================================

    function cleanText(value) {
        if (
            value === null ||
            value === undefined
        ) {
            return "";
        }

        return String(value)
            .replace(/\u00a0/g, " ")
            .replace(/\s+/g, " ")
            .trim()
            .slice(0, MAX_TEXT_LENGTH);
    }

    function getText(element) {
        if (!element) {
            return "";
        }

        return cleanText(
            element.innerText ||
            element.textContent ||
            ""
        );
    }

    function isElement(value) {
        return (
            value instanceof Element
        );
    }

    function isVisible(element) {
        if (!isElement(element)) {
            return false;
        }

        try {
            const style =
                window.getComputedStyle(
                    element
                );

            if (
                style.display === "none" ||
                style.visibility === "hidden" ||
                style.opacity === "0"
            ) {
                return false;
            }

            const rect =
                element.getBoundingClientRect();

            return (
                rect.width > 0 &&
                rect.height > 0
            );

        } catch {
            return false;
        }
    }

    function absoluteUrl(url) {
        if (!url) {
            return "";
        }

        try {
            return new URL(
                String(url),
                location.href
            ).href;
        } catch {
            return "";
        }
    }

    function safeQuerySelectorAll(
        root,
        selector
    ) {
        try {
            return Array.from(
                root.querySelectorAll(
                    selector
                )
            );
        } catch {
            return [];
        }
    }

    function attributeValue(
        element,
        names
    ) {
        if (!element) {
            return "";
        }

        for (const name of names) {
            try {
                const value =
                    element.getAttribute(
                        name
                    );

                if (value) {
                    return cleanText(value);
                }
            } catch {
                // Continue.
            }
        }

        return "";
    }

    function getAttributeSignal(
        element
    ) {
        if (!element) {
            return "";
        }

        return cleanText(
            [
                element.id || "",
                element.className || "",
                attributeValue(
                    element,
                    [
                        "aria-label",
                        "title",
                        "itemprop",
                        "data-testid",
                        "data-test",
                        "data-field",
                        "data-label",
                        "role"
                    ]
                )
            ].join(" ")
        ).toLowerCase();
    }

    function hasKeyword(
        text,
        keywords
    ) {
        const value =
            cleanText(text).toLowerCase();

        return keywords.some(
            keyword =>
                value.includes(keyword)
        );
    }

    function firstMatch(
        values
    ) {
        for (const value of values) {
            const cleaned =
                cleanText(value);

            if (cleaned) {
                return cleaned;
            }
        }

        return "";
    }


    // ========================================================
    // CONTAINER FILTERING
    // ========================================================

    const BAD_WORDS = [
        "cookie",
        "consent",
        "advertisement",
        "advertising",
        "sponsored",
        "newsletter",
        "subscribe",
        "breadcrumb",
        "pagination",
        "modal",
        "dialog",
        "popup",
        "overlay",
        "sidebar"
    ];

    function isBadContainer(element) {
        if (!isElement(element)) {
            return true;
        }

        const tag =
            element.tagName.toLowerCase();

        if (
            [
                "script",
                "style",
                "noscript",
                "svg",
                "template",
                "iframe"
            ].includes(tag)
        ) {
            return true;
        }

        const signal =
            getAttributeSignal(element);

        if (!signal) {
            return false;
        }

        return BAD_WORDS.some(
            word =>
                new RegExp(
                    `(?:^|[-_\\s])${word}(?:[-_\\s]|$)`,
                    "i"
                ).test(signal)
        );
    }


    // ========================================================
    // IMAGE EXTRACTION
    // ========================================================

    function chooseSrcFromSrcset(
        srcset
    ) {
        if (!srcset) {
            return "";
        }

        const candidates =
            String(srcset)
                .split(",")
                .map(item => {
                    const parts =
                        item.trim().split(/\s+/);

                    return {
                        url: parts[0] || "",
                        descriptor:
                            parts[1] || ""
                    };
                })
                .filter(
                    item =>
                        item.url
                );

        if (!candidates.length) {
            return "";
        }

        candidates.sort(
            (a, b) => {
                const aw =
                    parseInt(
                        a.descriptor,
                        10
                    ) || 0;

                const bw =
                    parseInt(
                        b.descriptor,
                        10
                    ) || 0;

                return bw - aw;
            }
        );

        return candidates[0].url;
    }

    function getImage(element) {
        if (!element) {
            return "";
        }

        const image =
            element.matches?.("img")
                ? element
                : element.querySelector?.(
                    "img"
                );

        if (image) {
            const source =
                firstMatch([
                    image.currentSrc,
                    image.getAttribute("src"),
                    image.getAttribute("data-src"),
                    image.getAttribute("data-lazy-src"),
                    image.getAttribute("data-original"),
                    image.getAttribute("data-image"),
                    image.getAttribute("data-url"),
                    chooseSrcFromSrcset(
                        image.getAttribute(
                            "srcset"
                        )
                    ),
                    chooseSrcFromSrcset(
                        image.getAttribute(
                            "data-srcset"
                        )
                    )
                ]);

            if (source) {
                return absoluteUrl(
                    source
                );
            }
        }

        const source =
            element.querySelector?.(
                "picture source"
            );

        if (source) {
            const sourceUrl =
                firstMatch([
                    chooseSrcFromSrcset(
                        source.getAttribute(
                            "srcset"
                        )
                    ),
                    source.getAttribute(
                        "src"
                    )
                ]);

            if (sourceUrl) {
                return absoluteUrl(
                    sourceUrl
                );
            }
        }

        return "";
    }


    // ========================================================
    // LINK EXTRACTION
    // ========================================================

    function getLink(element) {
        if (!element) {
            return "";
        }

        const anchor =
            element.matches?.("a[href]")
                ? element
                : element.querySelector?.(
                    "a[href]"
                );

        if (!anchor) {
            return "";
        }

        return absoluteUrl(
            anchor.getAttribute("href")
        );
    }


    // ========================================================
    // SEMANTIC EXTRACTION
    // ========================================================

    const FIELD_KEYWORDS = {
        title: [
            "title",
            "name",
            "product-name",
            "product_title",
            "listing-title",
            "job-title",
            "property-title",
            "post-title",
            "headline"
        ],

        price: [
            "price",
            "cost",
            "amount",
            "mrp",
            "sale-price",
            "listing-price"
        ],

        rating: [
            "rating",
            "stars",
            "review-rating"
        ],

        reviews: [
            "review",
            "reviews",
            "rating-count"
        ],

        company: [
            "company",
            "brand",
            "employer",
            "organization",
            "seller",
            "builder",
            "developer"
        ],

        location: [
            "location",
            "address",
            "city",
            "locality",
            "area",
            "place"
        ],

        author: [
            "author",
            "byline",
            "written-by"
        ],

        date: [
            "date",
            "published",
            "updated",
            "posted"
        ],

        availability: [
            "availability",
            "stock",
            "inventory",
            "in-stock"
        ],

        category: [
            "category",
            "type",
            "department",
            "classification"
        ],

        phone: [
            "phone",
            "mobile",
            "telephone",
            "contact"
        ],

        email: [
            "email",
            "e-mail"
        ],

        bedrooms: [
            "bedroom",
            "bedrooms",
            "bhk",
            "beds"
        ],

        bathrooms: [
            "bathroom",
            "bathrooms",
            "baths"
        ],

        area: [
            "area",
            "sqft",
            "square-feet",
            "squarefeet",
            "size",
            "built-up",
            "carpet-area"
        ],

        salary: [
            "salary",
            "compensation",
            "pay",
            "ctc",
            "package"
        ],

        jobType: [
            "job-type",
            "employment-type",
            "employment",
            "work-type"
        ],

        description: [
            "description",
            "summary",
            "overview",
            "about"
        ]
    };

    function findSemanticElement(
        root,
        keywords
    ) {
        if (!root) {
            return null;
        }

        const selector = [
            "[aria-label]",
            "[title]",
            "[itemprop]",
            "[data-testid]",
            "[data-test]",
            "[data-field]",
            "[data-label]",
            "[class]"
        ].join(",");

        const elements =
            safeQuerySelectorAll(
                root,
                selector
            );

        for (
            let i = 0;
            i < elements.length &&
            i < 1500;
            i++
        ) {
            const element =
                elements[i];

            if (!isVisible(element)) {
                continue;
            }

            const signal =
                getAttributeSignal(
                    element
                );

            if (
                keywords.some(
                    keyword =>
                        signal.includes(
                            keyword
                        )
                )
            ) {
                const value =
                    getText(element);

                if (value) {
                    return element;
                }
            }
        }

        return null;
    }

    function getSemanticValue(
        root,
        field
    ) {
        const keywords =
            FIELD_KEYWORDS[field] ||
            [];

        const element =
            findSemanticElement(
                root,
                keywords
            );

        if (!element) {
            return "";
        }

        const directAttribute =
            firstMatch([
                element.getAttribute(
                    "content"
                ),
                element.getAttribute(
                    "value"
                ),
                element.getAttribute(
                    "data-value"
                ),
                element.getAttribute(
                    "aria-label"
                )
            ]);

        return firstMatch([
            directAttribute,
            getText(element)
        ]);
    }


    // ========================================================
    // JSON-LD / MICRODATA
    // ========================================================

    function getJsonLdObjects() {
        const result = [];

        const scripts =
            safeQuerySelectorAll(
                document,
                'script[type="application/ld+json"]'
            );

        for (const script of scripts) {
            try {
                const parsed =
                    JSON.parse(
                        script.textContent || ""
                    );

                if (Array.isArray(parsed)) {
                    result.push(
                        ...parsed
                    );
                } else if (
                    parsed &&
                    typeof parsed === "object"
                ) {
                    if (
                        Array.isArray(
                            parsed["@graph"]
                        )
                    ) {
                        result.push(
                            ...parsed["@graph"]
                        );
                    } else {
                        result.push(
                            parsed
                        );
                    }
                }
            } catch {
                // Invalid JSON-LD is ignored.
            }
        }

        return result;
    }

    function getJsonLdForElement(
        element
    ) {
        const objects =
            getJsonLdObjects();

        if (!objects.length) {
            return null;
        }

        const text =
            getText(element)
                .toLowerCase();

        const link =
            getLink(element);

        for (const object of objects) {
            if (!object) {
                continue;
            }

            const objectName =
                cleanText(
                    object.name ||
                    object.headline ||
                    object.title ||
                    ""
                ).toLowerCase();

            const objectUrl =
                absoluteUrl(
                    object.url ||
                    object["@id"] ||
                    ""
                );

            if (
                objectUrl &&
                link &&
                normalizeForCompare(
                    objectUrl
                ) ===
                normalizeForCompare(
                    link
                )
            ) {
                return object;
            }

            if (
                objectName &&
                text.includes(objectName)
            ) {
                return object;
            }
        }

        return null;
    }

    function normalizeForCompare(
        value
    ) {
        try {
            const url =
                new URL(value);

            url.hash = "";

            return url.href
                .replace(/\/$/, "")
                .toLowerCase();

        } catch {
            return cleanText(value)
                .toLowerCase();
        }
    }

    function jsonLdValue(
        object,
        keys
    ) {
        if (
            !object ||
            typeof object !== "object"
        ) {
            return "";
        }

        for (const key of keys) {
            const value =
                object[key];

            if (
                value === null ||
                value === undefined
            ) {
                continue;
            }

            if (
                typeof value === "object"
            ) {
                if (
                    value.name
                ) {
                    return cleanText(
                        value.name
                    );
                }

                if (
                    value.address
                ) {
                    return cleanText(
                        typeof value.address ===
                        "string"
                            ? value.address
                            : value.address.streetAddress ||
                              value.address.addressLocality ||
                              ""
                    );
                }

                if (
                    value.value !==
                    undefined
                ) {
                    return cleanText(
                        value.value
                    );
                }
            }

            return cleanText(value);
        }

        return "";
    }


    // ========================================================
    // FIELD EXTRACTORS
    // ========================================================

    function getPrice(element) {
        const text =
            getText(element);

        const semantic =
            getSemanticValue(
                element,
                "price"
            );

        const combined =
            `${semantic} ${text}`;

        const patterns = [
            /(?:₹|Rs\.?|INR)\s?[\d,]+(?:\.\d+)?\s?(?:lakh|lakhs|lac|crore|cr|k|m)?/i,
            /[\d,]+(?:\.\d+)?\s?(?:lakh|lakhs|lac|crore|cr)\b/i,
            /(?:\$|€|£)\s?[\d,]+(?:\.\d+)?(?:\s?[KMB])?/i,
            /(?:USD|EUR|GBP)\s?[\d,]+(?:\.\d+)?/i,
            /[\d,]+(?:\.\d+)?\s?(?:\/\s?(?:sq\.?\s?ft|sqft|month|year))/i
        ];

        for (const pattern of patterns) {
            const match =
                combined.match(pattern);

            if (match) {
                return cleanText(
                    match[0]
                );
            }
        }

        return semantic;
    }

    function getPricePerSqFt(
        element
    ) {
        const text =
            getText(element);

        const patterns = [
            /(?:₹|Rs\.?|INR)\s?[\d,]+(?:\.\d+)?\s*(?:\/|per)\s*(?:sq\.?\s?ft|sqft)/i,
            /[\d,]+(?:\.\d+)?\s*(?:\/|per)\s*(?:sq\.?\s?ft|sqft)/i,
            /₹[\d,]+(?:\.\d+)?\s*\/\s*sq\.?\s*ft/i
        ];

        for (const pattern of patterns) {
            const match =
                text.match(pattern);

            if (match) {
                return cleanText(
                    match[0]
                );
            }
        }

        return getSemanticValue(
            element,
            [
                "price-per-sqft",
                "price per sqft",
                "price/sqft",
                "rate"
            ]
        );
    }

    function getRating(element) {
        const text =
            getText(element);

        const aria =
            getSemanticValue(
                element,
                "rating"
            );

        const combined =
            `${aria} ${text}`;

        const match =
            combined.match(
                /\b([0-5](?:\.\d)?)\s*(?:\/\s*5|out of 5|stars?)\b/i
            );

        return match
            ? cleanText(match[1])
            : aria;
    }

    function getReviews(element) {
        const text =
            getText(element);

        const match =
            text.match(
                /\b([\d,]+)\s*(?:reviews?|ratings?|review count)\b/i
            );

        if (match) {
            return cleanText(
                match[1]
            );
        }

        return getSemanticValue(
            element,
            "reviews"
        );
    }

    function getEmail(element) {
        const text =
            getText(element);

        const match =
            text.match(
                /[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/i
            );

        return match
            ? cleanText(match[0])
            : getSemanticValue(
                element,
                "email"
            );
    }

    function getPhone(element) {
        const text =
            getText(element);

        const matches =
            text.match(
                /(?:\+?\d[\d\s().-]{7,}\d)/g
            ) || [];

        for (const value of matches) {
            const digits =
                value.replace(
                    /\D/g,
                    ""
                );

            if (
                digits.length >= 10 &&
                digits.length <= 15
            ) {
                return cleanText(
                    value
                );
            }
        }

        return getSemanticValue(
            element,
            "phone"
        );
    }

    function getDateValue(element) {
        const time =
            element.querySelector?.(
                "time[datetime]"
            );

        if (time) {
            return cleanText(
                time.getAttribute(
                    "datetime"
                )
            );
        }

        const text =
            getText(element);

        const match =
            text.match(
                /\b(?:\d{1,2}[\/.-]\d{1,2}[\/.-]\d{2,4}|\d{4}[\/.-]\d{1,2}[\/.-]\d{1,2}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4})\b/i
            );

        return match
            ? cleanText(match[0])
            : getSemanticValue(
                element,
                "date"
            );
    }

    function getArea(element) {
        const text =
            getText(element);

        const match =
            text.match(
                /\b[\d,.]+(?:\s?-\s?[\d,.]+)?\s*(?:sq\.?\s?ft|sqft|square\s*feet|sq\.?\s?m|sqm|m²|ft²)\b/i
            );

        if (match) {
            return cleanText(
                match[0]
            );
        }

        return getSemanticValue(
            element,
            "area"
        );
    }

    function getBedrooms(element) {
        const text =
            getText(element);

        const patterns = [
            /\b(\d+(?:\.\d+)?)\s*(?:BHK|bedrooms?|beds?)\b/i,
            /\b(\d+(?:\.\d+)?)\s*-\s*BHK\b/i
        ];

        for (const pattern of patterns) {
            const match =
                text.match(pattern);

            if (match) {
                return cleanText(
                    match[1]
                );
            }
        }

        return getSemanticValue(
            element,
            "bedrooms"
        );
    }

    function getBathrooms(element) {
        const text =
            getText(element);

        const match =
            text.match(
                /\b(\d+(?:\.\d+)?)\s*(?:bathrooms?|baths?)\b/i
            );

        return match
            ? cleanText(match[1])
            : getSemanticValue(
                element,
                "bathrooms"
            );
    }

    function getSalary(element) {
        const text =
            getText(element);

        const patterns = [
            /(?:₹|Rs\.?|INR)\s?[\d,]+(?:\.\d+)?\s*(?:-\s*(?:₹|Rs\.?|INR)?\s?[\d,]+(?:\.\d+)?)?\s*(?:lpa|lakhs?|lakh|cr)?/i,
            /(?:\$|€|£)\s?[\d,]+(?:\.\d+)?\s*(?:-\s*(?:\$|€|£)?\s?[\d,]+(?:\.\d+)?)?/i,
            /\b[\d,]+(?:\.\d+)?\s*(?:LPA|K\/month|K per month|per annum)\b/i
        ];

        for (const pattern of patterns) {
            const match =
                text.match(pattern);

            if (match) {
                return cleanText(
                    match[0]
                );
            }
        }

        return getSemanticValue(
            element,
            "salary"
        );
    }


    // ========================================================
    // TITLE / COMMON FIELDS
    // ========================================================

    function findTitleElement(
        element
    ) {
        const headings =
            safeQuerySelectorAll(
                element,
                "h1,h2,h3,h4,h5,h6"
            );

        const goodHeadings =
            headings
                .filter(isVisible)
                .filter(
                    heading =>
                        getText(heading)
                            .length >= 3
                )
                .sort(
                    (a, b) =>
                        getText(a).length -
                        getText(b).length
                );

        if (goodHeadings.length) {
            return goodHeadings[0];
        }

        const semantic =
            findSemanticElement(
                element,
                FIELD_KEYWORDS.title
            );

        if (semantic) {
            return semantic;
        }

        const anchor =
            element.querySelector?.(
                "a[href]"
            );

        if (
            anchor &&
            getText(anchor).length >= 3
        ) {
            return anchor;
        }

        return null;
    }

    function getTitle(element) {
        const titleElement =
            findTitleElement(
                element
            );

        return titleElement
            ? getText(titleElement)
            : "";
    }

    function getLocation(element) {
        const semantic =
            getSemanticValue(
                element,
                "location"
            );

        if (semantic) {
            return semantic;
        }

        const text =
            getText(element);

        const locationPatterns = [
            /\b[A-Za-z][A-Za-z\s.-]{2,},\s*[A-Za-z][A-Za-z\s.-]{2,}\b/,
            /\b(?:Chennai|Bengaluru|Bangalore|Mumbai|Delhi|Hyderabad|Pune|Kolkata|Noida|Gurugram|Gurgaon|Ahmedabad|Coimbatore|Jaipur)\b/i
        ];

        for (
            const pattern of locationPatterns
        ) {
            const match =
                text.match(pattern);

            if (match) {
                return cleanText(
                    match[0]
                );
            }
        }

        return "";
    }

    function getDescription(element) {
        const semantic =
            getSemanticValue(
                element,
                "description"
            );

        if (semantic) {
            return semantic;
        }

        const paragraphs =
            safeQuerySelectorAll(
                element,
                "p"
            )
                .filter(isVisible)
                .map(getText)
                .filter(
                    value =>
                        value.length >= 40
                )
                .sort(
                    (a, b) =>
                        b.length - a.length
                );

        return paragraphs[0] || "";
    }

    function getCompany(element) {
        return getSemanticValue(
            element,
            "company"
        );
    }

    function getCategory(element) {
        return getSemanticValue(
            element,
            "category"
        );
    }

    function getAuthor(element) {
        return getSemanticValue(
            element,
            "author"
        );
    }

    function getAvailability(element) {
        const semantic =
            getSemanticValue(
                element,
                "availability"
            );

        if (semantic) {
            return semantic;
        }

        const text =
            getText(element);

        const match =
            text.match(
                /\b(in stock|out of stock|available|unavailable|sold out|limited stock)\b/i
            );

        return match
            ? cleanText(match[0])
            : "";
    }

    function getJobType(element) {
        const semantic =
            getSemanticValue(
                element,
                "jobType"
            );

        if (semantic) {
            return semantic;
        }

        const text =
            getText(element);

        const match =
            text.match(
                /\b(full[- ]time|part[- ]time|contract|internship|temporary|freelance|remote|hybrid)\b/i
            );

        return match
            ? cleanText(match[0])
            : "";
    }


    // ========================================================
    // JSON-LD RECORD MERGING
    // ========================================================

    function mergeJsonLd(
        record,
        object
    ) {
        if (!object) {
            return record;
        }

        const type =
            Array.isArray(
                object["@type"]
            )
                ? object["@type"].join(" ")
                : cleanText(
                    object["@type"]
                );

        record.Title =
            record.Title ||
            jsonLdValue(
                object,
                [
                    "name",
                    "headline",
                    "title"
                ]
            );

        record.URL =
            record.URL ||
            absoluteUrl(
                jsonLdValue(
                    object,
                    [
                        "url",
                        "@id"
                    ]
                )
            );

        record.Price =
            record.Price ||
            jsonLdValue(
                object,
                [
                    "price",
                    "lowPrice",
                    "highPrice"
                ]
            );

        record.Company =
            record.Company ||
            jsonLdValue(
                object,
                [
                    "brand",
                    "manufacturer",
                    "employer"
                ]
            );

        record.Location =
            record.Location ||
            jsonLdValue(
                object,
                [
                    "address",
                    "location"
                ]
            );

        record.Author =
            record.Author ||
            jsonLdValue(
                object,
                [
                    "author",
                    "creator"
                ]
            );

        record.Date =
            record.Date ||
            jsonLdValue(
                object,
                [
                    "datePublished",
                    "dateModified",
                    "uploadDate"
                ]
            );

        record.Description =
            record.Description ||
            jsonLdValue(
                object,
                [
                    "description"
                ]
            );

        record.Category =
            record.Category ||
            jsonLdValue(
                object,
                [
                    "category"
                ]
            );

        record.Rating =
            record.Rating ||
            jsonLdValue(
                object,
                [
                    "ratingValue"
                ]
            );

        record.Reviews =
            record.Reviews ||
            jsonLdValue(
                object,
                [
                    "reviewCount",
                    "ratingCount"
                ]
            );

        record.Availability =
            record.Availability ||
            jsonLdValue(
                object,
                [
                    "availability"
                ]
            );

        record.Image =
            record.Image ||
            absoluteUrl(
                jsonLdValue(
                    object,
                    [
                        "image"
                    ]
                )
            );

        if (
            type
                .toLowerCase()
                .includes("job")
        ) {
            record.Salary =
                record.Salary ||
                jsonLdValue(
                    object,
                    [
                        "baseSalary"
                    ]
                );

            record["Job Type"] =
                record["Job Type"] ||
                jsonLdValue(
                    object,
                    [
                        "employmentType"
                    ]
                );
        }

        return record;
    }


    // ========================================================
    // RECORD EXTRACTION
    // ========================================================

    function extractRecord(
        element,
        template = "general"
    ) {
        if (!isElement(element)) {
            return null;
        }

        if (
            isBadContainer(element)
        ) {
            return null;
        }

        const text =
            getText(element);

        if (
            text.length < 3
        ) {
            return null;
        }

        const record = {
            Title: getTitle(element),
            URL: getLink(element),
            Image: getImage(element),
            Price: getPrice(element),
            Rating: getRating(element),
            Reviews: getReviews(element),
            Company: getCompany(element),
            Location: getLocation(element),
            Author: getAuthor(element),
            Date: getDateValue(element),
            Availability: getAvailability(element),
            Category: getCategory(element),
            Phone: getPhone(element),
            Email: getEmail(element),
            Bedrooms: getBedrooms(element),
            Bathrooms: getBathrooms(element),
            Area: getArea(element),
            Salary: getSalary(element),
            "Job Type": getJobType(element),
            Description: getDescription(element)
        };

        const pricePerSqFt =
            getPricePerSqFt(
                element
            );

        if (pricePerSqFt) {
            record["Price per Sq Ft"] =
                pricePerSqFt;
        }

        const jsonLd =
            getJsonLdForElement(
                element
            );

        mergeJsonLd(
            record,
            jsonLd
        );

        // Template-specific enrichment.
        if (
            template === "realestate"
        ) {
            record["Property Type"] =
                record["Property Type"] ||
                getSemanticValue(
                    element,
                    [
                        "property-type",
                        "property type",
                        "residential-type"
                    ]
                );
        }

        return cleanRow(
            record
        );
    }

    function cleanRow(row) {
        const result = {};

        for (
            const [key, value] of
            Object.entries(row)
        ) {
            const cleaned =
                cleanText(value);

            if (cleaned) {
                result[key] =
                    cleaned;
            }
        }

        return Object.keys(result)
            .length
            ? result
            : null;
    }


    // ========================================================
    // TABLE EXTRACTION
    // ========================================================

    function extractTable() {
        const tables =
            safeQuerySelectorAll(
                document,
                "table"
            )
                .filter(isVisible)
                .filter(
                    table =>
                        !isBadContainer(
                            table
                        )
                );

        if (!tables.length) {
            return null;
        }

        let best = null;
        let bestScore = -Infinity;

        for (const table of tables) {
            const rows =
                safeQuerySelectorAll(
                    table,
                    "tr"
                );

            if (rows.length < 2) {
                continue;
            }

            const cells =
                safeQuerySelectorAll(
                    table,
                    "th,td"
                );

            const score =
                rows.length * 3 +
                Math.min(
                    cells.length,
                    50
                );

            if (
                score > bestScore
            ) {
                bestScore = score;
                best = table;
            }
        }

        if (!best) {
            return null;
        }

        const rows =
            safeQuerySelectorAll(
                best,
                "tr"
            );

        if (!rows.length) {
            return null;
        }

        let headerCells =
            safeQuerySelectorAll(
                rows[0],
                "th"
            );

        if (!headerCells.length) {
            headerCells =
                safeQuerySelectorAll(
                    rows[0],
                    "td"
                );
        }

        let columns =
            headerCells
                .map(getText)
                .filter(Boolean);

        const resultRows = [];

        for (
            let i = headerCells.length
                ? 1
                : 0;
            i < rows.length &&
            resultRows.length <
            MAX_RECORDS;
            i++
        ) {
            const cells =
                safeQuerySelectorAll(
                    rows[i],
                    "th,td"
                );

            if (!cells.length) {
                continue;
            }

            if (!columns.length) {
                columns =
                    cells.map(
                        (_, index) =>
                            `Column ${index + 1}`
                    );
            }

            const row = {};

            cells.forEach(
                (cell, index) => {
                    const key =
                        columns[index] ||
                        `Column ${index + 1}`;

                    row[key] =
                        getText(cell);
                }
            );

            const cleaned =
                cleanRow(row);

            if (cleaned) {
                resultRows.push(
                    cleaned
                );
            }
        }

        if (!resultRows.length) {
            return null;
        }

        columns =
            detectColumns(
                resultRows,
                columns
            );

        return {
            data: resultRows,
            columns
        };
    }


    // ========================================================
    // CARD / REPEATED RECORD DETECTION
    // ========================================================

    function getSignature(
        element
    ) {
        if (!element) {
            return "";
        }

        const tag =
            element.tagName
                ?.toLowerCase() ||
            "";

        const className =
            typeof element.className ===
            "string"
                ? element.className
                : "";

        const usefulClass =
            className
                .split(/\s+/)
                .filter(Boolean)
                .filter(
                    value =>
                        /product|card|item|listing|result|job|property|post|tile|offer|article/i
                            .test(value)
                )
                .slice(0, 3)
                .join(" ");

        return `${tag}|${usefulClass}`;
    }

    function scoreRecord(
        element,
        template
    ) {
        if (!isElement(element)) {
            return -Infinity;
        }

        if (
            !isVisible(element) ||
            isBadContainer(element)
        ) {
            return -Infinity;
        }

        const text =
            getText(element);

        if (
            text.length < 10 ||
            text.length > 12000
        ) {
            return -Infinity;
        }

        let score = 0;

        const signature =
            getSignature(element);

        if (signature) {
            score += 3;
        }

        if (
            element.querySelector(
                "h1,h2,h3,h4,h5,h6"
            )
        ) {
            score += 5;
        }

        if (
            element.querySelector(
                "a[href]"
            )
        ) {
            score += 4;
        }

        if (
            element.querySelector(
                "img"
            )
        ) {
            score += 2;
        }

        if (
            getPrice(element)
        ) {
            score += 5;
        }

        if (
            getLocation(element)
        ) {
            score += 2;
        }

        if (
            template === "realestate" &&
            (
                getBedrooms(element) ||
                getBathrooms(element) ||
                getArea(element) ||
                getPricePerSqFt(element)
            )
        ) {
            score += 5;
        }

        if (
            template === "job" &&
            (
                getSalary(element) ||
                getJobType(element) ||
                getCompany(element)
            )
        ) {
            score += 5;
        }

        const childCount =
            element.children?.length ||
            0;

        if (
            childCount > 80
        ) {
            score -= 8;
        }

        return score;
    }

    function getCandidateElements() {
        const selectors = [
            "article",
            "li",
            "[class*='product']",
            "[class*='card']",
            "[class*='item']",
            "[class*='listing']",
            "[class*='result']",
            "[class*='job']",
            "[class*='property']",
            "[class*='tile']",
            "[data-testid]"
        ];

        const seen =
            new Set();

        const result = [];

        for (const selector of selectors) {
            const elements =
                safeQuerySelectorAll(
                    document,
                    selector
                );

            for (const element of elements) {
                if (
                    seen.has(element)
                ) {
                    continue;
                }

                seen.add(element);

                if (
                    result.length >=
                    MAX_SCAN_ELEMENTS
                ) {
                    return result;
                }

                result.push(element);
            }
        }

        return result;
    }

    function removeNestedCandidates(
        candidates
    ) {
        const candidateSet =
            new Set(candidates);

        return candidates.filter(
            candidate => {
                let parent =
                    candidate.parentElement;

                let depth = 0;

                while (
                    parent &&
                    depth < 6
                ) {
                    if (
                        candidateSet.has(
                            parent
                        )
                    ) {
                        return false;
                    }

                    parent =
                        parent.parentElement;

                    depth++;
                }

                return true;
            }
        );
    }

    function extractRepeatedRecords(
        template
    ) {
        const candidates =
            getCandidateElements();

        const scored =
            candidates
                .map(
                    element => ({
                        element,
                        score:
                            scoreRecord(
                                element,
                                template
                            )
                    })
                )
                .filter(
                    item =>
                        item.score >= 7
                )
                .sort(
                    (a, b) =>
                        b.score -
                        a.score
                );

        if (!scored.length) {
            return null;
        }

        const groups =
            new Map();

        for (const item of scored) {
            const signature =
                getSignature(
                    item.element
                );

            if (!signature) {
                continue;
            }

            if (!groups.has(signature)) {
                groups.set(
                    signature,
                    []
                );
            }

            groups.get(signature).push(
                item
            );
        }

        let bestGroup = [];

        for (const group of groups.values()) {
            if (
                group.length >
                bestGroup.length
            ) {
                bestGroup = group;
            }
        }

        if (
            bestGroup.length < 2
        ) {
            return null;
        }

        const selected =
            removeNestedCandidates(
                bestGroup
                    .sort(
                        (a, b) =>
                            a.element.compareDocumentPosition(
                                b.element
                            ) &
                            Node.DOCUMENT_POSITION_FOLLOWING
                            ? -1
                            : 1
                    )
                    .map(
                        item =>
                            item.element
                    )
            );

        const rows = [];

        for (
            const element of
            selected
        ) {
            if (
                rows.length >=
                MAX_RECORDS
            ) {
                break;
            }

            const record =
                extractRecord(
                    element,
                    template
                );

            if (
                record &&
                isGoodRow(record)
            ) {
                rows.push(
                    record
                );
            }
        }

        if (
            rows.length < 2
        ) {
            return null;
        }

        return {
            data:
                deduplicateRecords(
                    rows
                ),
            columns:
                detectColumns(
                    rows
                )
        };
    }


    // ========================================================
    // SIBLING FALLBACK
    // ========================================================

    function extractSiblingRecords(
        template
    ) {
        const anchors =
            safeQuerySelectorAll(
                document,
                "a[href]"
            )
                .filter(isVisible)
                .slice(
                    0,
                    1000
                );

        const groups =
            new Map();

        for (const anchor of anchors) {
            const parent =
                anchor.parentElement;

            if (!parent) {
                continue;
            }

            const signature =
                getSignature(parent) ||
                parent.tagName;

            if (!groups.has(signature)) {
                groups.set(
                    signature,
                    []
                );
            }

            groups.get(signature)
                .push(parent);
        }

        let best = [];

        for (const group of groups.values()) {
            if (
                group.length >
                best.length
            ) {
                best = group;
            }
        }

        if (
            best.length < 2
        ) {
            return null;
        }

        const rows = [];

        for (const element of best) {
            const record =
                extractRecord(
                    element,
                    template
                );

            if (
                record &&
                isGoodRow(record)
            ) {
                rows.push(
                    record
                );
            }

            if (
                rows.length >=
                MAX_RECORDS
            ) {
                break;
            }
        }

        if (
            rows.length < 2
        ) {
            return null;
        }

        return {
            data:
                deduplicateRecords(
                    rows
                ),
            columns:
                detectColumns(
                    rows
                )
        };
    }


    // ========================================================
    // SINGLE RECORD
    // ========================================================

    function extractSingleRecord(
        template
    ) {
        const candidates = [
            document.querySelector(
                "main"
            ),
            document.querySelector(
                "article"
            ),
            document.querySelector(
                "[role='main']"
            ),
            document.body
        ];

        let best = null;
        let bestScore = -Infinity;

        for (const candidate of candidates) {
            if (!candidate) {
                continue;
            }

            const record =
                extractRecord(
                    candidate,
                    template
                );

            if (!record) {
                continue;
            }

            const score =
                Object.keys(record)
                    .length;

            if (
                score >
                bestScore
            ) {
                bestScore = score;
                best = record;
            }
        }

        if (!best) {
            return null;
        }

        return {
            data: [best],
            columns:
                detectColumns(
                    [best]
                )
        };
    }


    // ========================================================
    // ROW QUALITY / DEDUPLICATION
    // ========================================================

    function isGoodRow(row) {
        if (!row) {
            return false;
        }

        const values =
            Object.values(row)
                .map(cleanText)
                .filter(Boolean);

        if (!values.length) {
            return false;
        }

        const useful =
            [
                "Title",
                "URL",
                "Price",
                "Company",
                "Location",
                "Description"
            ]
                .some(
                    key =>
                        cleanText(
                            row[key]
                        )
                );

        return (
            useful ||
            values.length >= 2
        );
    }

    function deduplicateRecords(
        rows
    ) {
        const seen =
            new Set();

        const result = [];

        for (const row of rows) {
            const signature =
                [
                    row.Title,
                    row.URL,
                    row.Price,
                    row.Company,
                    row.Location
                ]
                    .map(
                        value =>
                            cleanText(
                                value
                            ).toLowerCase()
                    )
                    .filter(Boolean)
                    .join("|");

            if (!signature) {
                continue;
            }

            if (
                seen.has(signature)
            ) {
                continue;
            }

            seen.add(signature);
            result.push(row);
        }

        return result;
    }

    function detectColumns(
        rows,
        existing = []
    ) {
        const preferred = [
            "Title",
            "URL",
            "Image",
            "Price",
            "Price per Sq Ft",
            "Rating",
            "Reviews",
            "Company",
            "Location",
            "Author",
            "Date",
            "Availability",
            "Category",
            "Phone",
            "Email",
            "Bedrooms",
            "Bathrooms",
            "Area",
            "Salary",
            "Job Type",
            "Property Type",
            "Description"
        ];

        const available =
            new Set();

        for (const column of existing) {
            if (column) {
                available.add(
                    cleanText(column)
                );
            }
        }

        for (const row of rows) {
            for (const key of Object.keys(row)) {
                available.add(
                    cleanText(key)
                );
            }
        }

        const result = [];

        for (const column of preferred) {
            if (
                available.has(column)
            ) {
                result.push(column);
                available.delete(column);
            }
        }

        for (const column of available) {
            if (
                column &&
                !result.includes(column)
            ) {
                result.push(column);
            }

            if (
                result.length >= 100
            ) {
                break;
            }
        }

        return result;
    }

    
    // ========================================================
    // AMAZON PRODUCT EXTRACTION
    // ========================================================

    
function extractAmazonRecords() {
    if (!/(^|\.)amazon\./i.test(location.hostname)) {
        return null;
    }

    const cards = safeQuerySelectorAll(
        document,
        '[data-component-type="s-search-result"][data-asin], ' +
        'div.s-result-item[data-asin]'
    );

    if (!cards.length) {
        return null;
    }

    const rows = [];
    const seen = new Set();

    for (const card of cards) {
        if (rows.length >= MAX_RECORDS || !isVisible(card)) {
            continue;
        }

        const asin = cleanText(
            card.getAttribute("data-asin") || ""
        );

        // A genuine Amazon result needs an ASIN.
        if (!/^[A-Z0-9]{10}$/i.test(asin) || seen.has(asin)) {
            continue;
        }

        const heading = card.querySelector("h2");

        let title = cleanText(
            heading?.getAttribute("aria-label") ||
            heading?.innerText ||
            heading?.textContent ||
            ""
        );

        // Remove Amazon's sponsored-ad prefix from the title.
        title = title.replace(/^Sponsored\s+Ad\s*[-–:]\s*/i, "").trim();

        if (
            title.length < 3 ||
            /^(sponsored|customers also viewed|results)$/i.test(title)
        ) {
            continue;
        }

        // Prefer the actual product URL when available.
        // Sponsored cards can use /sspa/click redirects.
        const links = safeQuerySelectorAll(card, "a[href]");
        let productUrl = "";

        for (const link of links) {
            const href = link.getAttribute("href") || "";

            try {
                const parsed = new URL(href, location.origin);
                let candidate = parsed.href;

                if (/\/sspa\/click/i.test(parsed.pathname)) {
                    const nestedUrl = parsed.searchParams.get("url");

                    if (nestedUrl) {
                        candidate = new URL(
                            nestedUrl,
                            location.origin
                        ).href;
                    }
                }

                const candidateUrl = new URL(candidate);

                if (
                    candidateUrl.hostname === location.hostname &&
                    /\/(?:dp|gp\/product)\//i.test(candidateUrl.pathname)
                ) {
                    productUrl = candidateUrl.origin +
                        candidateUrl.pathname;
                    break;
                }
            } catch (_) {
                // Ignore malformed or non-product links.
            }
        }

        // Amazon result cards identify products by ASIN.
        // Use the canonical detail URL if the page only exposes
        // a redirect or does not expose a direct product link.
        if (!productUrl) {
            productUrl = location.origin + "/dp/" + asin;
        }

        const imageElement = card.querySelector(
            "img.s-image, img[data-image-latency]"
        );

        const imageUrl = absoluteUrl(
            imageElement?.currentSrc ||
            imageElement?.getAttribute("src") ||
            imageElement?.getAttribute("data-src") ||
            ""
        );

        // Prefer the current selling price over a struck-through price.
        const priceElement =
            card.querySelector(
                ".a-price:not(.a-text-price) .a-offscreen"
            ) ||
            card.querySelector(".a-price .a-offscreen");

        const price = cleanText(
            priceElement?.textContent || ""
        );

        const ratingElements = safeQuerySelectorAll(
            card,
            ".a-icon-star-small .a-icon-alt, " +
            ".a-icon-star .a-icon-alt, " +
            "span[aria-label]"
        );

        let rating = "";

        for (const element of ratingElements) {
            const text = cleanText(
                element.getAttribute("aria-label") ||
                element.textContent ||
                ""
            );

            const match = text.match(
                /([0-5](?:\.\d+)?)\s*out of\s*5/i
            );

            if (match) {
                rating = match[1];
                break;
            }
        }

        const reviewElement =
            card.querySelector(
                'a[href*="customerReviews"] .a-size-base'
            ) ||
            card.querySelector(
                "span.a-size-base.s-underline-text"
            );

        let reviews = cleanText(
            reviewElement?.textContent || ""
        );

        const reviewMatch = reviews.match(/[\d,]+/);
        reviews = reviewMatch ? reviewMatch[0] : "";

        const row = {
            Title: title,
            URL: productUrl,
            Image: imageUrl,
            Price: price,
            Rating: rating,
            Reviews: reviews
        };

        seen.add(asin);
        rows.push(cleanRow(row));
    }

    const data = rows.filter(Boolean);

    if (!data.length) {
        return null;
    }

    return {
        data,
        columns: detectColumns(data)
    };
}


function extractFlipkartRecords() {
    if (!/(^|\.)flipkart\.com$/i.test(location.hostname)) {
        return null;
    }

    const cards = safeQuerySelectorAll(
        document,
        'div[data-id]'
    );

    const rows = [];
    const seen = new Set();

    for (const card of cards) {
        if (rows.length >= MAX_RECORDS || !isVisible(card)) {
            continue;
        }

        const productId = cleanText(
            card.getAttribute("data-id") || ""
        );

        if (!productId || seen.has(productId)) {
            continue;
        }

        const text = cleanText(card.innerText || "");
        const link = card.querySelector('a[href*="/p/"]') ||
                     card.querySelector("a[href]");

        const href = link?.getAttribute("href") || "";

        // Ignore cards without a plausible product detail URL.
        if (
            !href ||
            !/^\/[^/?#]+/i.test(href) ||
            /\/search(?:\?|$)/i.test(href)
        ) {
            continue;
        }

        const url = absoluteUrl(href);

        if (!url || !/flipkart\.com$/i.test(
            new URL(url).hostname
        )) {
            continue;
        }

        const titleElement = card.querySelector(
            "a[title], a[aria-label], .KzDlHZ, .WKTcLC"
        );

        let title = cleanText(
            titleElement?.getAttribute("title") ||
            titleElement?.getAttribute("aria-label") ||
            titleElement?.innerText ||
            titleElement?.textContent ||
            ""
        );

        // Fall back to the visible card text, excluding common controls.
        if (title.length < 5) {
            const lines = (card.innerText || "")
                .split("\n")
                .map(line => cleanText(line))
                .filter(Boolean);

            title = lines.find(line =>
                line.length >= 10 &&
                !/^(add to compare|compare|assured)$/i.test(line) &&
                !/^₹/.test(line) &&
                !/ratings?\s*&\s*.*reviews?/i.test(line)
            ) || "";
        }

        if (title.length < 5) {
            continue;
        }

        const currentPriceElement = card.querySelector(
            ".hZ3P6w.DeU9vF"
        );

        const originalPriceElement = card.querySelector(
            ".kRYCnD.gxR4EY"
        );

        const currentPrice = cleanText(
            currentPriceElement?.innerText ||
            currentPriceElement?.textContent ||
            ""
        );

        const originalPrice = cleanText(
            originalPriceElement?.innerText ||
            originalPriceElement?.textContent ||
            ""
        );

        const imageElement = card.querySelector("img");

        const image = absoluteUrl(
            imageElement?.currentSrc ||
            imageElement?.getAttribute("src") ||
            imageElement?.getAttribute("data-src") ||
            ""
        );

        const ratingMatch = text.match(
            /(?:^|\s)([0-5](?:\.\d+)?)\s*[,·]?\s*([\d,]+)\s+Ratings?/i
        );

        const reviewMatch = text.match(
            /([\d,]+)\s+Reviews?/i
        );

        const discountMatch = text.match(
            /(\d{1,3})%\s*off/i
        );

        const row = {
            Title: title,
            URL: url,
            Image: image,
            Price: currentPrice,
            OriginalPrice: originalPrice,
            Discount: discountMatch
                ? discountMatch[1] + "%"
                : "",
            Rating: ratingMatch
                ? ratingMatch[1]
                : "",
            RatingCount: ratingMatch
                ? ratingMatch[2]
                : "",
            Reviews: reviewMatch
                ? reviewMatch[1]
                : "",
            ProductID: productId
        };

        seen.add(productId);
        rows.push(cleanRow(row));
    }

    const data = rows.filter(Boolean);

    if (!data.length) {
        return null;
    }

    return {
        data,
        columns: detectColumns(data)
    };
}


    // ========================================================
    // PAGE SCAN
    // ========================================================

    async function waitForPageToSettle() {
        const now =
            Date.now();

        if (
            now - lastScanTime <
            500
        ) {
            return;
        }

        lastScanTime = now;

        await new Promise(
            resolve =>
                setTimeout(
                    resolve,
                    300
                )
        );
    }

    function createResult(
        data,
        columns,
        method,
        pageNumber = 1
    ) {
        const rows =
            Array.isArray(data)
                ? data
                    .slice(
                        0,
                        MAX_RECORDS
                    )
                    .filter(Boolean)
                : [];

        return {
            success:
                rows.length > 0,

            data: rows,

            records: rows,

            rows,

            columns:
                detectColumns(
                    rows,
                    columns
                ),

            meta: {
                sourceTitle:
                    cleanText(
                        document.title
                    ),

                sourceUrl:
                    location.href,

                pageCount:
                    pageNumber,

                extractionMethod:
                    method,

                recordCount:
                    rows.length,

                columnCount:
                    detectColumns(
                        rows,
                        columns
                    ).length,

                scannedAt:
                    new Date()
                        .toISOString()
            }
        };
    }

    async function scanPage(
        options = {}
    ) {
        await waitForPageToSettle();

        const template =
            options.template ||
            "general";
        
    // Prefer dedicated product extraction on Amazon.
        const amazon = extractAmazonRecords();

        if (amazon && amazon.data.length) 
            {
            return createResult(
               amazon.data,
               amazon.columns,
               "amazon-product-cards",
              options.pageNumber || 1
            );
        }

    // Prefer dedicated product extraction on Flipkart.
        const flipkart = extractFlipkartRecords();

        if (flipkart && flipkart.data.length) 
            {
            return createResult(
               flipkart.data,
              flipkart.columns,
              "flipkart-product-cards",
              options.pageNumber || 1
             );
        }


            

        // Table has highest confidence.
        const table =
            extractTable();

        if (
            table &&
            table.data.length
        ) {
            return createResult(
                table.data,
                table.columns,
                "table",
                options.pageNumber ||
                1
            );
        }

        const repeated =
            extractRepeatedRecords(
                template
            );

        if (
            repeated &&
            repeated.data.length
        ) {
            return createResult(
                repeated.data,
                repeated.columns,
                "structured-records",
                options.pageNumber ||
                1
            );
        }

        const sibling =
            extractSiblingRecords(
                template
            );

        if (
            sibling &&
            sibling.data.length
        ) {
            return createResult(
                sibling.data,
                sibling.columns,
                "sibling-records",
                options.pageNumber ||
                1
            );
        }

        const single =
            extractSingleRecord(
                template
            );

        if (
            single &&
            single.data.length
        ) {
            return createResult(
                single.data,
                single.columns,
                "single-record",
                options.pageNumber ||
                1
            );
        }

        return {
            success: false,
            data: [],
            records: [],
            rows: [],
            columns: [],
            meta: {
                sourceTitle:
                    cleanText(
                        document.title
                    ),
                sourceUrl:
                    location.href,
                pageCount:
                    options.pageNumber ||
                    1,
                recordCount: 0,
                columnCount: 0,
                scannedAt:
                    new Date()
                        .toISOString()
            },
            error:
                "No usable structured data was found on this page."
        };
    }




    // ========================================================
    // SELECTION MODE
    // ========================================================

    function clearHighlight() {
        if (
            !highlightedElement
        ) {
            return;
        }

        try {
            if (
                highlightSnapshot
            ) {
                highlightedElement.style.outline =
                    highlightSnapshot.outline;

                highlightedElement.style.outlineOffset =
                    highlightSnapshot.outlineOffset;

                highlightedElement.style.cursor =
                    highlightSnapshot.cursor;
            }
        } catch {
            // Ignore.
        }

        highlightedElement = null;
        highlightSnapshot = null;
    }

    function highlightElement(
        element
    ) {
        if (
            !element ||
            !isElement(element)
        ) {
            return;
        }

        if (
            highlightedElement ===
            element
        ) {
            return;
        }

        clearHighlight();

        highlightedElement =
            element;

        highlightSnapshot = {
            outline:
                element.style.outline,

            outlineOffset:
                element.style.outlineOffset,

            cursor:
                element.style.cursor
        };

        try {
            element.style.outline =
                "2px solid #2563eb";

            element.style.outlineOffset =
                "2px";

            element.style.cursor =
                "crosshair";

        } catch {
            // Ignore.
        }
    }

    function selectionScore(
        element
    ) {
        if (!element) {
            return -Infinity;
        }

        if (
            isBadContainer(element)
        ) {
            return -Infinity;
        }

        const text =
            getText(element);

        if (
            text.length < 5
        ) {
            return -Infinity;
        }

        let score = 0;

        const tag =
            element.tagName
                .toLowerCase();

        if (
            [
                "article",
                "li",
                "section"
            ].includes(tag)
        ) {
            score += 3;
        }

        if (
            /product|card|item|listing|result|job|property|post|tile|offer/i
                .test(
                    getAttributeSignal(
                        element
                    )
                )
        ) {
            score += 5;
        }

        if (
            element.querySelector(
                "h1,h2,h3,h4,h5,h6"
            )
        ) {
            score += 4;
        }

        if (
            element.querySelector(
                "a[href]"
            )
        ) {
            score += 2;
        }

        if (
            getPrice(element)
        ) {
            score += 4;
        }

        return score;
    }

    function chooseSelectionContainer(
        target
    ) {
        if (isAdSelection()) return globalThis.Web2SheetAdSelection.choose(target, selectionTemplate);
        if (
            !isElement(target)
        ) {
            return null;
        }

        const candidates = [];

        let current =
            target;

        let depth = 0;

        while (
            current &&
            current !== document.body &&
            depth < 8
        ) {
            if (
                !isBadContainer(
                    current
                )
            ) {
                candidates.push(
                    current
                );
            }

            current =
                current.parentElement;

            depth++;
        }

        if (!candidates.length) {
            return target;
        }

        const scored =
            candidates.map(
                element => ({
                    element,
                    score:
                        selectionScore(
                            element
                        )
                })
            );

        scored.sort(
            (a, b) =>
                b.score -
                a.score
        );

        const best =
            scored[0];

        if (
            best &&
            best.score >= 5
        ) {
            return best.element;
        }

        // Prefer a small useful parent rather than
        // accidentally selecting the entire page.
        for (
            const candidate of
            candidates
        ) {
            const text =
                getText(candidate);

            if (
                text.length >= 10 &&
                text.length <= 5000
            ) {
                return candidate;
            }
        }

        return target;
    }

    function stopSelection() {
        selectionMode = false;

        if (hoverHandler) {
            document.removeEventListener(
                "mouseover",
                hoverHandler,
                true
            );
        }

        if (clickHandler) {
            document.removeEventListener(
                "click",
                clickHandler,
                true
            );
        }

        if (selectionKeyHandler) document.removeEventListener("keydown", selectionKeyHandler, true);
        selectionKeyHandler = null;
        hoverHandler = null;
        clickHandler = null;

        clearHighlight();
    }

    function sendRuntimeMessage(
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
                                        error.message
                                });

                                return;
                            }

                            resolve(
                                response || {
                                    success: true
                                }
                            );
                        }
                    );
                } catch (error) {
                    resolve({
                        success: false,
                        error:
                            error.message
                    });
                }
            }
        );
    }

    function startSelection(
        template
    ) {
        stopSelection();
        if (["meta_ad_library","google_ads_transparency"].includes(template) && globalThis.Web2SheetAds.sourceOf(location.href) !== template) throw new Error("Open the selected ad library first.");

        selectionMode = true;
        selectionTemplate =
            template ||
            "general";

        hoverHandler =
            event => {
                if (
                    !selectionMode
                ) {
                    return;
                }

                const target =
                    event.target;

                if (
                    !isElement(target)
                ) {
                    return;
                }

                const container =
                    chooseSelectionContainer(
                        target
                    );

                if (!container && isAdSelection()) clearHighlight();
                else highlightElement(container);
            };

        clickHandler =
            async event => {
                if (
                    !selectionMode
                ) {
                    return;
                }

                const target =
                    event.target;

                if (
                    !isElement(target)
                ) {
                    return;
                }

                event.preventDefault();
                event.stopPropagation();
                event.stopImmediatePropagation();

                const container =
                    chooseSelectionContainer(
                        target
                    );

                if (!container) {
                    if (isAdSelection()) globalThis.Web2SheetAdSelection.notify("Select one ad with its ID or open its detail page. Escape cancels.",true);
                    return;
                }

                const record = isAdSelection() ? globalThis.Web2SheetAdSelection.extract(container,selectionTemplate) : extractRecord(container,selectionTemplate);

                if (!record) {
                    if (isAdSelection()) globalThis.Web2SheetAdSelection.notify("Could not read this ad. Use the manual paste option.",true);
                    stopSelection();

                    await sendRuntimeMessage({
                        type:
                            "SELECTION_RESULT",
                        success: false,
                        error:
                            "The selected element did not contain enough usable data."
                    });

                    return;
                }

                const result = {
                    type:
                        "SELECTION_RESULT",

                    success: true,

                    data: [
                        record
                    ],

                    records: [
                        record
                    ],

                    rows: [
                        record
                    ],

                    columns:
                        detectColumns(
                            [record]
                        ),

                    meta: {
                        sourceTitle:
                            cleanText(
                                document.title
                            ),

                        sourceUrl:
                            location.href,

                        pageCount: 1,

                        extractionMethod:
                            isAdSelection() ? "ad-selected" : "selected-record",

                        recordCount: 1,

                        columnCount:
                            detectColumns(
                                [record]
                            ).length,

                        scannedAt:
                            new Date()
                                .toISOString()
                    }
                };

                const adSelection = isAdSelection();
                stopSelection();
                const saved = await sendRuntimeMessage(result);
                if (adSelection) globalThis.Web2SheetAdSelection.notify(saved?.success ? "Ad saved. Reopen Web2Sheet." : (saved?.error || "Ad could not be saved."), !saved?.success);
            };

        if (isAdSelection()) {
            selectionKeyHandler = event => { if (event.key === "Escape") { stopSelection(); globalThis.Web2SheetAdSelection.notify("Ad selection cancelled."); } };
            document.addEventListener("keydown",selectionKeyHandler,true);
        }
        document.addEventListener(
            "mouseover",
            hoverHandler,
            true
        );

        document.addEventListener(
            "click",
            clickHandler,
            true
        );
    }


    // ========================================================
    // NEXT PAGE DETECTION
    // ========================================================

    function isDisabled(
        element
    ) {
        if (!element) {
            return true;
        }

        const ariaDisabled =
            element.getAttribute(
                "aria-disabled"
            );

        const disabled =
            element.hasAttribute(
                "disabled"
            );

        const className =
            typeof element.className ===
            "string"
                ? element.className
                : "";

        return (
            disabled ||
            ariaDisabled === "true" ||
            /\bdisabled\b/i.test(
                className
            )
        );
    }

    function findNextPageUrl() {
        // 1. rel=next
        const relNext =
            document.querySelector(
                'a[rel~="next" i][href]'
            );

        if (
            relNext &&
            !isDisabled(relNext)
        ) {
            const url =
                absoluteUrl(
                    relNext.getAttribute(
                        "href"
                    )
                );

            if (url) {
                return url;
            }
        }

        // 2. Strong semantic next controls.
        const selectors = [
            "a[aria-label]",
            "button[aria-label]",
            "a[title]",
            "button[title]",
            "a[class]",
            "button[class]"
        ];

        for (const selector of selectors) {
            const elements =
                safeQuerySelectorAll(
                    document,
                    selector
                )
                    .filter(isVisible);

            for (const element of elements) {
                if (
                    isDisabled(element)
                ) {
                    continue;
                }

                const signal =
                    [
                        element.getAttribute(
                            "aria-label"
                        ),
                        element.getAttribute(
                            "title"
                        ),
                        element.className
                    ]
                        .filter(Boolean)
                        .join(" ");

                if (
                    /\bnext\b|\bnext-page\b|\bpagination-next\b/i
                        .test(signal)
                ) {
                    const href =
                        element.getAttribute(
                            "href"
                        );

                    if (href) {
                        const url =
                            absoluteUrl(
                                href
                            );

                        if (url) {
                            return url;
                        }
                    }
                }
            }
        }

        // 3. Visible anchor text.
        const anchors =
            safeQuerySelectorAll(
                document,
                "a[href]"
            )
                .filter(isVisible);

        for (const anchor of anchors) {
            if (
                isDisabled(anchor)
            ) {
                continue;
            }

            const text =
                getText(anchor)
                    .toLowerCase();

            if (
                [
                    "next",
                    "next page",
                    "›",
                    "»",
                    "→"
                ].includes(text)
            ) {
                const url =
                    absoluteUrl(
                        anchor.getAttribute(
                            "href"
                        )
                    );

                if (url) {
                    return url;
                }
            }
        }

        return "";
    }


    // ========================================================
    // MESSAGE HANDLER
    // ========================================================

    chrome.runtime.onMessage.addListener(
        (message, sender, sendResponse) => {
            (async () => {
                try {
                    switch (
                        message?.type
                    ) {

                        case "PING":
                            sendResponse({
                                success: true,
                                version: VERSION
                            });
                            return;

                        case "SCAN_META_AD_LIBRARY": {
                            if (message.authorized !== true) throw new Error("Authorized ad collection must be enabled.");
                            const result = await globalThis.Web2SheetAdSelection.scanMetaPage({scroll:true});
                            sendResponse(result);
                            return;
                        }

                        case "SCAN_PAGE": {
                            const result =
                                await scanPage(
                                    {
                                        template:
                                            message.template ||
                                            "general",

                                        multiPage:
                                            message.multiPage === true,

                                        pageNumber:
                                            Number(
                                                message.pageNumber
                                            ) || 1
                                    }
                                );

                            sendResponse(
                                result
                            );

                            return;
                        }

                        case "START_SELECTION": {
                            startSelection(
                                message.template ||
                                "general"
                            );

                            sendResponse({
                                success: true
                            });

                            return;
                        }

                        case "GET_NEXT_PAGE": {
                            const url =
                                findNextPageUrl();

                            sendResponse({
                                success:
                                    Boolean(url),

                                url:
                                    url || ""
                            });

                            return;
                        }

                        default:
                            sendResponse({
                                success: false,
                                error:
                                    "Unknown Web2Sheet message."
                            });
                    }

                } catch (error) {
                    console.error(
                        "Web2Sheet content error:",
                        error
                    );

                    sendResponse({
                        success: false,
                        error:
                            error?.message ||
                            "Page extraction failed."
                    });
                }
            })();

            return true;
        }
    );

    console.log(
        `Web2Sheet content engine ${VERSION} loaded.`
    );
})();