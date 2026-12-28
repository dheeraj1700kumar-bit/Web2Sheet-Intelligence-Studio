# Web2Sheet Intelligence Studio — Friends & Early Access

A shareable **Windows 10/11** beta bundle containing the desktop Studio (six research skills, Decision Studio, creative library, market research, local SQLite, AI agent) plus the Web2Sheet Chrome/Edge extractor extension. No personal data, pairing code, user credentials, API keys or cached advertising results from the original owner's computer are included.

## Start here — send this entire ZIP to your friend

1. Extract the ZIP to any ordinary folder using **Extract All**. Do not open files directly inside the compressed ZIP.
2. Double-click **SETUP_WEB2SHEET.bat**. Internet is needed on first setup to install free Python dependencies. Existing supported Python is reused. If Python 3.10+ with Tkinter is unavailable, setup asks permission to install Python 3.12 via Windows Package Manager. If WinGet is unavailable, install Python from https://www.python.org/downloads/windows/ (with Tkinter), then run setup again.
3. On the friend's first install, answer **No** to importing an existing database. Studio creates a private empty SQLite database for that Windows user. On an upgrade, choose **Yes** to keep your previous database and reports.
4. Use the installed **Web2Sheet Intelligence Studio** desktop shortcut. It starts the local service automatically, with an Edge app window when available; otherwise your default browser. No separate database command prompt is required after installation.

## Install the included extractor

Chrome/Edge does not allow normal apps to silently install unpacked extensions. This beta is deliberately not yet Chrome Web Store published.

- Windows Start menu → **Web2Sheet Studio → Install Web2Sheet Extractor**.
- Use **Copy folder path** and **Open browser extensions**.
- In Chrome or Edge enable **Developer mode**, click **Load unpacked**, and select the installed *extractor_extension* folder.
- In Studio select **Extension connection → Reveal pairing code**. Copy the new user's own code to the extension's **Local database → Connect SQLite** panel.
- Scan an authorized Meta Ad Library page. The extracted evidence is automatically sent to the local Studio; a matching product workspace will appear after processing. Google Ads Transparency supports its existing authorized single-ad/manual collection workflow. General webpage extraction continues to work.

The extension uses broad website permissions for its existing general webpage-extraction features; only install it if you trust the bundled code. No permission expansion was made. The scanner needs accessible rendered ad evidence, not a hidden/private competitor API. Media references can expire and actual spend or reach may be undisclosed. Saving/analyzing media requires the applicable permissions. Existing users can keep their current working extension and pairing, or install/reload the bundled copy after backing up captures. Do not remove a working older copy until you have backed up its data.

## AI

Local research and decisions work without a cloud model. For optional free cloud AI, each friend opens **AI Provider Setup** from the Start menu, creates their own OpenRouter API key and authorizes eligible inputs. Google cloud vision is optional and depends on provider availability and authorization. Your keys are never distributed. No paid fallback or automatic spend.

## Optional: build a single Windows setup EXE on your laptop

The ZIP already works as the early-access distribution package. If you prefer to send one executable:

1. On a Windows PC install Inno Setup 6 from the official site: https://jrsoftware.org/isdl.php
2. Double-click **BUILD_SETUP_EXE.bat** in the extracted folder.
3. When compilation succeeds, the builder opens **dist**, containing **Web2Sheet_Setup.exe**.
4. Test it on a clean Windows computer before sharing. The unsigned bootstrap installer may trigger Windows SmartScreen; explain its origin and let your friend decide whether to proceed. It installs prerequisite Python/dependencies if necessary; it is not an offline frozen binary.

The executable was not compiled in this Linux development environment. The source/build recipe is included; Windows installation itself remains to be tested. A Chrome Web Store listing, code signing and a full commercial uninstaller are not provided yet.

## Branding

`branding/web2sheet-logo.svg` — original orange 3-bar mark and wordmark reconstructed from Studio's existing design, with lettering converted to vector outlines.
`branding/web2sheet-logo-1740.png` — crisp 1740×615 PNG, 7.5× the screenshot's pixel width/height.
`branding/web2sheet-icon-512.png` — 512 px transparent-background square mark.
`branding/favicon.ico` — multi-resolution 16, 32, 48, 64, 128 and 256 px Windows/browser icon.

Matching icon is installed in the Windows shortcut, dashboard browser tab, in-app sidebar, and extension toolbar. The extractor's capture workflow is not redesigned; the release includes the later media-reference scanner and new icons.

## Stop or remove the beta

Use Windows Start → **Web2Sheet Studio → Stop Web2Sheet Studio**. Remove/disable the extension in your browser if desired (export its saved captures before removing it). The app is installed per-user in `%LOCALAPPDATA%\Web2Sheet Studio`. Its data is kept deliberately. Before manually removing any folders, back up the research database and reports; do not remove shared Python or other users' installations. The bootstrap does not silently erase or uninstall evidence.

For full feature details see DECISION_STUDIO_GUIDE.md; follow this README for installation, not the older update steps there. TEST_RESULTS.md lists validation and limitations.
