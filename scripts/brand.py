#!/usr/bin/env python3
"""
NXS Vault branding for the open-source Bitwarden browser extension.

Usage:  python scripts/brand.py <path-to-bitwarden-clients-source>

What it changes:
  1. Server is locked to our own vault (re-applied on every start if changed)
  2. Install welcome page opens our vault instead of bitwarden.com
  3. Manifest: short name, author, homepage, toolbar title
  4. All interface texts (all languages) and page titles: "Bitwarden" -> "NXS Vault" (web addresses untouched)
  5. All toolbar / extension icons -> NXS icon (normal, gray = logged out, locked)
  6. All logos inside the extension (popup header logo, small icons, autofill menu button,
     save/update notification bar) -> NXS logo / "NXS Vault"

Safety: if an expected piece of code is missing (e.g. after a Bitwarden version change),
the script stops with "PATCH FAILED" so a broken extension is never built.
"""
import base64
import io
import json
import re
import sys
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageOps

NAME = "NXS Vault"
VAULT = "https://vault.nxsinfotech.com"
# NXS icon (512x512) served by our own vault server
ICON_URL = VAULT + "/images/android-chrome-512x512.png"

SRC = Path(sys.argv[1]).resolve()
APP = SRC / "apps" / "browser"


def patch(rel, old, new):
    p = SRC / rel
    text = p.read_text(encoding="utf-8")
    if old not in text:
        sys.exit(f"PATCH FAILED: pattern not found in {rel}: {old[:70]!r}")
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    print("patched", rel)


def must_exist(rel):
    p = SRC / rel
    if not p.exists():
        sys.exit(f"PATCH FAILED: file not found: {rel}")
    return p


# 1. Lock the server to our vault -------------------------------------------
patch(
    "apps/browser/src/platform/services/browser-environment.service.ts",
    "getManagedEnvironment(): Promise<GroupPolicyEnvironment> {",
    "getManagedEnvironment(): Promise<GroupPolicyEnvironment> {\n"
    "    // NXS Vault: the server is always our own vault\n"
    f'    return Promise.resolve({{ base: "{VAULT}" }} as GroupPolicyEnvironment);\n'
    "  }\n\n"
    "  originalGetManagedEnvironment(): Promise<GroupPolicyEnvironment> {",
)
patch(
    "apps/browser/src/background/runtime.background.ts",
    "void this.autofillService.loadAutofillScriptsOnInstall();",
    "void this.autofillService.loadAutofillScriptsOnInstall();\n\n"
    "      // NXS Vault: put our server back if it was changed\n"
    "      if (await this.environmentService.settingsHaveChanged()) {\n"
    "        await this.environmentService.setUrlsToManagedEnvironment();\n"
    "      }",
)

# 2. Welcome page ---------------------------------------------------------------
patch(
    "apps/browser/src/platform/services/browser-initial-install.service.ts",
    '"https://bitwarden.com/browser-start/"',
    f'"{VAULT}/"',
)

# 3. Manifest ---------------------------------------------------------------------
for mf in ["manifest.json", "manifest.v3.json"]:
    p = APP / "src" / mf
    if not p.exists():
        continue
    m = json.loads(p.read_text(encoding="utf-8"))
    m["short_name"] = NAME
    m["author"] = "NXS Infotech"
    m["homepage_url"] = VAULT
    for key in ["action", "browser_action", "__firefox__sidebar_action", "__opera__sidebar_action"]:
        if isinstance(m.get(key), dict):
            m[key]["default_title"] = NAME
    p.write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("patched manifest", mf)

# 4. Interface texts (all languages) + page titles ----------------------------------
rx = re.compile(r"Bitwarden(?![.](com|eu|net))")
changed = 0
for f in sorted((APP / "src" / "_locales").glob("*/messages.json")):
    data = json.loads(f.read_text(encoding="utf-8"))
    for key, val in data.items():
        if isinstance(val, dict) and isinstance(val.get("message"), str):
            new = NAME if key == "extName" else rx.sub(NAME, val["message"])
            if new != val["message"]:
                val["message"] = new
                changed += 1
    f.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("texts changed:", changed)

for f in sorted(list((APP / "src").rglob("*.html")) + list((APP / "src").rglob("*.ejs"))):
    t = f.read_text(encoding="utf-8")
    n = re.sub(r"<title>[^<]*Bitwarden[^<]*</title>", f"<title>{NAME}</title>", t)
    if n != t:
        f.write_text(n, encoding="utf-8")
        print("title patched", f.relative_to(SRC))

# 5. Icons ------------------------------------------------------------------------------
req = urllib.request.Request(ICON_URL, headers={"User-Agent": "Mozilla/5.0 (NXS-Vault-build)"})
raw = urllib.request.urlopen(req, timeout=60).read()
src = Image.open(io.BytesIO(raw)).convert("RGBA")
box = src.getchannel("A").point(lambda a: 255 if a > 10 else 0).getbbox() or src.getbbox()
src = src.crop(box)
w, h = src.size
s = int(max(w, h) * 1.05)
square = Image.new("RGBA", (s, s), (0, 0, 0, 0))
square.paste(src, ((s - w) // 2, (s - h) // 2), src)


def make_gray(img):
    g = ImageOps.grayscale(img.convert("RGB")).convert("RGBA")
    g.putalpha(img.getchannel("A"))
    return ImageEnhance.Brightness(g).enhance(0.75)


def add_lock(img):
    img = img.copy()
    d = ImageDraw.Draw(img)
    W = img.size[0]
    r = W * 0.45
    x0, y0 = W - r, W - r
    col = (40, 40, 40, 255)
    d.rounded_rectangle([x0, y0 + r * 0.42, W - 1, W - 1], radius=max(1, int(r * 0.15)), fill=col)
    d.arc([x0 + r * 0.22, y0, W - 1 - r * 0.22, y0 + r * 0.8], 180, 360, fill=col, width=max(1, int(r * 0.16)))
    return img


count = 0
for f in sorted((APP / "src" / "images").glob("icon*.png")):
    m = re.match(r"icon(\d+)(_gray|_locked)?(_gray)?(_beta)?\.png$", f.name)
    if not m:
        continue
    size = Image.open(f).size[0]
    icon = square.resize((size, size), Image.LANCZOS)
    if "_gray" in f.name:
        icon = make_gray(icon)
    if "_locked" in f.name:
        icon = add_lock(icon)
    icon.save(f)
    count += 1
print("icons replaced:", count)

# 6. Logos inside the extension ------------------------------------------------------------


def b64png(img, size):
    buf = io.BytesIO()
    img.resize((size, size), Image.LANCZOS).save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


ICON = b64png(square, 96)
ICON_LOCKED = b64png(add_lock(square.resize((96, 96), Image.LANCZOS)), 96)
FONT = "Segoe UI, Helvetica, Arial, sans-serif"

# 6a. Big wordmark logo (popup header, intro, login pages)
wordmark = (
    '<svg viewBox="0 0 290 45" xmlns="http://www.w3.org/2000/svg">'
    f"<title>{NAME}</title>"
    f'<image href="data:image/png;base64,{ICON}" x="0" y="0" width="45" height="45"/>'
    f'<text x="56" y="33" font-family="{FONT}" font-size="31" font-weight="700" '
    f'class="tw-fill-marketing-logo">{NAME}</text>'
    "</svg>"
)
for rel, const in [
    ("libs/assets/src/svg/svgs/bitwarden-logo.icon.ts", "BitwardenLogo"),
    ("libs/assets/src/svg/svgs/bitwarden-logo-beta.icon.ts", "BitwardenLogoBeta"),
]:
    must_exist(rel).write_text(
        'import { svg } from "../svg";\n\n'
        f"// NXS Vault logo\nexport const {const} = svg`{wordmark}`;\n",
        encoding="utf-8",
    )
    print("logo replaced", rel)

# 6b. Small square icon
must_exist("libs/assets/src/svg/svgs/bitwarden-icon.ts").write_text(
    'import { svg } from "../svg";\n\n'
    "// NXS Vault icon\nexport const BitwardenIcon = svg`"
    '<svg width="20" height="20" viewBox="0 0 20 20" xmlns="http://www.w3.org/2000/svg">'
    f'<title>{NAME}</title><image href="data:image/png;base64,{ICON}" x="0" y="0" width="20" height="20"/></svg>'
    "`;\n",
    encoding="utf-8",
)
print("icon replaced libs/assets/src/svg/svgs/bitwarden-icon.ts")

# 6c. Autofill menu button icons (shown inside login fields)
rel = "apps/browser/src/autofill/utils/svg-icons.ts"
p = must_exist(rel)
t = p.read_text(encoding="utf-8")
for const, data in [("logoIcon", ICON), ("logoLockedIcon", ICON_LOCKED)]:
    new_val = (
        f"export const {const} =\n  '<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"14\" height=\"14\" "
        f'viewBox=\"0 0 14 14\"><image href=\"data:image/png;base64,{data}\" x=\"0\" y=\"0\" '
        f"width=\"14\" height=\"14\"/></svg>';"
    )
    t, n = re.subn(rf"export const {const} =\s*'.*?';", lambda _m: new_val, t, count=1, flags=re.S)
    if n != 1:
        sys.exit(f"PATCH FAILED: {const} not found in {rel}")
p.write_text(t, encoding="utf-8")
print("autofill icons replaced", rel)

# 6d. Save/update notification bar logo
must_exist("apps/browser/src/autofill/content/components/icons/shield.ts").write_text(
    'import { html } from "lit";\n\n'
    'import { IconProps } from "../common-types";\n\n'
    "// NXS Vault logo\n"
    "export function Shield({ ariaHidden = true }: IconProps) {\n"
    "  return html`<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 16 16\" "
    'aria-hidden="${ariaHidden}">'
    f'<image href="data:image/png;base64,{ICON}" x="0" y="0" width="16" height="16"/></svg>`;\n'
    "}\n",
    encoding="utf-8",
)
print("notification logo replaced")

print("NXS Vault branding applied OK")

# 7. Links to bitwarden.com (download, help, marketing) -> our own page --------------------
#    Server addresses like vault./api./identity.bitwarden.com are NOT touched (not used anyway).
LINK = VAULT + "/download/"
link_rx = re.compile(r"https://(?:www\.)?bitwarden\.com(?:/[^\s\"'`)<>\\]*)?")
nlinks = nfiles = 0
for root in [APP / "src", SRC / "libs"]:
    for f in root.rglob("*"):
        if (
            not f.is_file()
            or f.suffix not in (".ts", ".html", ".json")
            or f.name.endswith(".spec.ts")
            or "node_modules" in f.parts
        ):
            continue
        t = f.read_text(encoding="utf-8", errors="ignore")
        n, k = link_rx.subn(LINK, t)
        if k:
            f.write_text(n, encoding="utf-8")
            nlinks += k
            nfiles += 1
print(f"bitwarden.com links redirected to {LINK}: {nlinks} in {nfiles} files")

# 8. Audit: list any remaining 'Bitwarden' text in extension page templates (for review in log)
print("---- remaining 'Bitwarden' in templates (review) ----")
shown = 0
for f in sorted((APP / "src").rglob("*.html")):
    for i, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
        if "Bitwarden" in line and shown < 60:
            print(f"{f.relative_to(SRC)}:{i}: {line.strip()[:140]}")
            shown += 1
print("---- end of audit ----")
print("ALL NXS Vault branding steps finished")

# 9. Remaining visible 'Bitwarden' texts in page templates + hide Bitwarden-only menus -------


def patch_all(rel, old, new):
    p = must_exist(rel)
    t = p.read_text(encoding="utf-8")
    if old not in t:
        sys.exit(f"PATCH FAILED: pattern not found in {rel}: {old[:70]!r}")
    p.write_text(t.replace(old, new), encoding="utf-8")
    print("patched", rel)


def patch_re(rel, pattern, repl):
    p = must_exist(rel)
    t = p.read_text(encoding="utf-8")
    t2, n = re.subn(pattern, repl, t, flags=re.S)
    if n == 0:
        sys.exit(f"PATCH FAILED: pattern not found in {rel}: {pattern[:70]!r}")
    p.write_text(t2, encoding="utf-8")
    print("patched", rel, f"({n}x)")


ABOUT = "apps/browser/src/tools/popup/settings/about-dialog/about-dialog.component.html"
patch_all(ABOUT, ">Bitwarden</div>", f">{NAME}</div>")
patch_re(ABOUT, r"&copy; Bitwarden Inc\. 2015-", "&copy; NXS Infotech ")
patch_all(
    "apps/browser/src/dirt/phishing-detection/popup/protected-by-component.html",
    '"Bitwarden phishing blocker"',
    f'"{NAME} phishing blocker"',
)
patch_all("apps/browser/src/autofill/popup/webmapper/webmapper.component.html", " Bitwarden ", f" {NAME} ")

# Settings: remove "Download Bitwarden apps" and "More from Bitwarden" (Bitwarden products only)
SETTINGS = "apps/browser/src/tools/popup/settings/settings-v2.component.html"
patch_re(SETTINGS, r"<bit-item>\s*<a bit-item-content routerLink=\"/download-bitwarden\".*?</bit-item>", "")
patch_re(SETTINGS, r"<bit-item>\s*<a bit-item-content routerLink=\"/more-from-bitwarden\".*?</bit-item>", "")

# Intro screen: hide "Create account" (our vault is invitation-only)
patch_re(
    "apps/browser/src/vault/popup/components/vault/intro-carousel/intro-carousel.component.html",
    r'(\(click\)="navigateToSignup\(\)"\s*class=")',
    r"\1tw-hidden ",
)

print("---- second audit: visible 'Bitwarden' text left in templates / code (review) ----")
shown = 0
for f in sorted((APP / "src").rglob("*")):
    if not f.is_file() or f.suffix not in (".html", ".ts") or f.name.endswith(".spec.ts"):
        continue
    for i, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
        if re.search(r"(>|\"|')[^<>\"']*\bBitwarden\b[^<>\"']*(<|\"|')", line) and "i18n" not in line and shown < 80:
            if re.search(r"import |@bitwarden/|BitwardenLogo|BitwardenIcon", line):
                continue
            print(f"{f.relative_to(SRC)}:{i}: {line.strip()[:140]}")
            shown += 1
print("---- end of second audit ----")

# 10. Right-click (context) menu title
patch_all("apps/browser/src/autofill/browser/main-context-menu-handler.ts", 'title: "Bitwarden",', f'title: "{NAME}",')
print("NXS Vault branding complete")
# 11. Hide personal Folders (NXS uses collections only) ---------------------------------------
VP = "apps/browser/src/vault/popup"
# 11a. Vault filters: no "Folder" filter chip
patch_all(f"{VP}/components/vault/vault-list-filters/vault-list-filters.component.html",
          "@if (folders.length) {", "@if (false && folders.length) {")
# 11b. "New" menu (top) and "+" button menu: no "Folder" option
patch_re(f"{VP}/components/vault/new-item-dropdown/new-item-dropdown.component.html",
         r"@if \(\(cipherMenuItems\$ \| async\)\?\.length\) \{\s*<bit-menu-divider></bit-menu-divider>\s*\}\s*"
         r"<button type=\"button\" bitMenuItem \(click\)=\"openFolderDialog\(\)\">.*?</button>", "")
patch_re(f"{VP}/components/vault/vault-fab/vault-fab.component.html",
         r"<button type=\"button\" bitMenuItem \(click\)=\"openFolderDialog\(\)\" slot=\"footer\">.*?</button>", "")
# 11c. Settings > Vault: no "Folders" page link
patch_re(f"{VP}/settings/vault-settings.component.html",
         r"<bit-item>\s*<a bit-item-content routerLink=\"/folders\">.*?</bit-item>", "")
# 11d. Add / edit item: no "Folder" field
patch_re("libs/vault/src/cipher-form/components/item-details/item-details-section.component.html",
         r"@if \(!config\.hideIndividualVaultFields\) \{(\s*<bit-form-field disableMargin>\s*<bit-label>\{\{ \"folder\")",
         r"@if (false) {\1")
# 11e. Item view: no "No folder" line
patch_all("libs/vault/src/cipher-view/item-details/item-details-v2.component.html",
          "@if (allItems().length === 0) {", "@if (false && allItems().length === 0) {")
print("folders hidden")
