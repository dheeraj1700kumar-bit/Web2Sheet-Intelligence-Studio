# SQLite-integrated extension (3.4.0)

For installation, follow README.md in the enclosing package and select this extension folder. Start START_DATABASE.bat in the parent folder and pair the Local database panel. Existing capture functions and limitations below are unchanged.

# Web2Sheet — Meta Ad Library page scanner (3.3.0)

Complete Chrome extension, based on the previous Web2Sheet Ad Research package. Original icons, Google Ads research panel and ordinary webpage extraction are retained. No PowerShell or other installation dependency.

## Install

1. Extract the ZIP to a folder.
2. Open chrome://extensions in Chrome and enable Developer mode.
3. Disable your older Web2Sheet copy temporarily. Click Load unpacked and select the extracted Web2Sheet_Ad_Library_Scanner folder (the folder containing manifest.json).
4. If you prefer to keep the existing extension ID and its local storage, back up the existing extension source folder and export your data, then replace its contents with the new folder's contents. Reload that extension instead of installing a second copy.
5. Refresh the Meta Ad Library tab. Pin the Web2Sheet icon in Chrome if necessary.

A separate installation has separate local storage. Do not delete your existing extension if you want to preserve its data.

## Scan all loaded Meta ad cards

1. Open Meta Ad Library and search for a product (for example: massager), choose a country and set the preferred active/inactive filter.
2. Click Web2Sheet, then Scan Page. The extension recognizes Meta automatically; no template selection is needed.
3. Only if you have Meta's authorization for automated collection, confirm the checkbox/first scan prompt. The local choice can be revoked by unchecking the Meta permission checkbox.
4. Keep the results tab open. The scanner identifies rendered ad cards by Library ID, scrolls to discover additional loaded results, captures each ID once in the scan, and restores the previous scroll position.
5. Review the captured count and dataset. The default auto-deduplication setting merges repeat scans by provider and Ad ID. Export CSV, JSON, copy to Sheets, or use Export ads JSON.

A scan stops when the loaded results stabilize, or after 45 scrolling steps, about 25 seconds or a 1,000-row scan limit. It may stop earlier if the page changes, rendering is slow, or the site restricts access. A result can be partial; the count is NOT a guarantee of every matching ad. If needed, load more results and scan again. No hidden endpoints, CAPTCHA bypass or background crawling are used. Meta's published rules require prior permission for automated collection: https://about.fb.com/news/2021/04/how-we-combat-scraping/.

## Fields

- Library ID, individual Ad URL, advertiser, status, started running on, end date, platforms (including identifiable platform icon labels), multiple versions and EU targeting label.
- Transparency by location section and visible disclosure details.
- Ad spend and currency, reach, potential reach, impressions, separately labelled EU reach and EU impressions.
- Ad text, labelled headline and description, CTA, format, image URLs, video URLs, poster URLs, embedded video links and visible link candidates.
- Raw displayed evidence, source page URL, capture time and metric observation timestamps.

The scanner uses only rendered text and identifiable attributes/media links. Expand any disclosure or open ad details before scanning or use the existing authorized single-ad selection/manual import to add those values. It does NOT automatically open every ad's detail modal or expand collapsed transparency sections. A multiple-versions label is recorded as Yes; individual hidden versions are not enumerated. A missing label is not assumed to mean No. General impressions are not reclassified as EU impressions without explicit evidence.

N/A (displayed) is distinct from Not disclosed in captured evidence. Neither is a zero. Spend and performance metrics are never estimated or invented. Displayed metrics may come from a third-party overlay and are not independently verified Meta figures. Earlier observed values remain on a repeat scan when later values are unavailable, with their original observation times. Direct creative URLs may expire; restricted, blob-only or inaccessible streams will not be captured. Media links are saved as references, not downloaded or played.

## Google Ads Transparency and ordinary sites

Google's single-ad manual import and authorized single-ad selection remain available from the Google panel. Search by advertiser or domain, open a creative, then import or select its visible details and source URL. The whole-page multi-card scanner is for Meta Ad Library only. Ordinary sites keep the existing Scan Page, Select Data, and Multi-Page functions. The default behavior of an unrelated standard scan is to replace the dataset, so export saved ads first.

## Tests and limitations

Run node tests/test-page-scan.js and node tests/test-ads.js if Node.js is available. Neither is required for installation. Tests use synthetic DOM and mock Chrome APIs; no live Meta results or real Chrome installation on your laptop were verified. Page layout changes or additional third-party extensions may affect detection. The original extension permission set is unchanged.

## Rollback

Disable the new copy and re-enable the prior extension, or restore your source backup and reload.
