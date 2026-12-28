# Web2Sheet Intelligence Studio — Decision Studio update

A single Windows update for the existing Studio. This package replaces application code, not your research database, extension, reports, saved keys or pairing. It contains the six existing research modules, the AI agent, the redesigned dashboard, and a new optional free-only structured decision reviewer. No extra local model download is required.

## Install once

1. Let any existing research finish or cancel it using Studio. Close the Studio tab.
2. Extract the entire ZIP with Windows **Extract All**.
3. Inside the extracted `Web2Sheet_Decision_Studio` folder, double-click **INSTALL_STUDIO_UPDATE.bat**. Do not run individual Python files.
4. If prompted, permit the installer to stop the old Studio and choose Yes to reuse your existing database and report history. Keep your current Windows startup choice. Select your old `research.sqlite` only if asked. The installer backs up the old app directory.
5. Open **Web2Sheet Intelligence Studio** from the desktop or Windows Start menu. Your existing extension does not need to be replaced or paired again unless it was already disconnected.

## Using the redesigned app

- **Product workspaces:** capture ads as before with the Web2Sheet extension. Each exact search and country has its own local report. Background refresh does not use cloud AI.
- **Decision studio:** open a product workspace. Next action is the default tab. It shows observed copy-group counts, source references, a proposed research/test action, and missing evidence. Click **Refresh with latest captures** to open the newest local report or queue a refresh.
- **Review with free AI:** check the public-aggregate authorization checkbox, then click **Run free AI decision**. This uses the existing encrypted OpenRouter key and **public text** permission; no new API key is needed. If disabled, open AI Provider Setup in Windows Start and check the existing authorized settings. You do not need to run the AI text agent to use this decision review.
- **Evidence overview / Ad concepts / Deep AI research:** secondary tabs within Decision studio. Original ad concepts, comparison against your own draft, the agent's verification and feedback, and sample-size calculator remain available. The older standalone strategy draft is only shown if a historical report actually contains one and a newer agent result does not supersede it.
- **Product brief:** hypotheses about audience and positioning; your own factual feature/offer, aggregate audience data and unit economics. Existing browser-local brief storage is unchanged.
- **Ad library:** individual captured cards and source links. Same IDs are deduplicated by the existing collector/report layer, while observations are retained. Repeated copy groups are counted once in angle summaries.
- **Creative library:** saved media and linked Creative analysis tab; authorized image/frame analysis requires a working provider and permissions.
- **Market research:** Google Trends CSV, customer evidence and the Competitors tab. Unconfigured live adapters are not promoted as available. Import Trends data manually if a live connector is unavailable.
- **History / Sources & settings:** retained reports, source status, manual links and provider diagnostics. AI Provider Setup has a shorter selector; the old mass test and unreliable fixed-model shortcuts are removed from the displayed menu.

## Decision engine behavior

Local calculations always work from stored evidence. Five distinct eligible copy groups and linked examples are required before an optional cloud review; this is a conservative routing heuristic, not proof of statistical sufficiency. Local recommendations use observed angle frequency, not revenue or ROAS. New or substantively changed ad evidence generates a different local fingerprint and invalidates the previously cached decision. Repeated identical evidence can reuse its prior verdict. Cache keys include exact product/country scope and evidence content; no cloud requests run automatically.

The structured model may pick an original test or further research, not an arbitrary action. Free-only models:
- `perplexity/pplx-decider-v1.3:free`
- `antdigital/lingdt-decision-fast-1.0:free` (fallback)

The OpenRouter Decisions endpoint is distinct from chat. Zero-price routing limits, exact free model allowlist, zero reported cost, choice validation, shared usage caps and cooldowns protect this review. A missing or invalid response, unavailable model, rate limit or payment requirement leaves the local recommendation intact. No paid fallback; no spending, publication or account changes. Model confidence, if returned, is about the typed choice and does not predict sales. If no cost is reported the result is rejected conservatively.

Only coded classifier angle names/counts, sample counts and action IDs are submitted for this optional review; neither raw copy, exact product names, advertiser names, ad IDs, source URLs, customer text, media nor private product details are sent. The separate existing deep AI research workflow has its own permission and sends its own approved inputs.

Official documentation:
- https://openrouter.ai/docs/guides/features/decisions
- https://openrouter.ai/perplexity/pplx-decider-v1.3:free
- https://openrouter.ai/antdigital/lingdt-decision-fast-1.0:free

## Limitations

Private competitor spend, reach, sales, audience demographics and ROAS cannot be inferred from ad duration or frequency. Longer-running ads may be useful research leads, not guaranteed winning ads. Google Trends supplies relative search interest, not absolute sales. Reddit requires authorized access; visual analysis depends on actual media and provider access. Use original ads and verified product claims. This app reviews saved evidence; it does not magically collect every advertisement on the internet.

The update was verified against synthetic data and mocked free-provider responses, not your actual credentials. Windows installation and visual layout on your device still need verification. See TEST_RESULTS.md.
