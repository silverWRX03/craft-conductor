# Craft Conductor UI Style Guide (Refined Hybrid Modern UI)

This document defines the visual language, accessibility rules, and component conventions for Craft Conductor's web UI (`src/craft_conductor/webui/`). It is written for both humans and AI coding assistants designing or building new screens.

**How to use this guide:** Follow the **Non-Negotiable Rules** and **Color & Surface Tokens** strictly so every screen feels like part of one cohesive product and passes automated tests. Inside those guardrails, use the **Creative Freedom** section to design thoughtful, task-tailored layouts and interactive widgets.

---

## 1. Design Philosophy

Craft Conductor is a **Refined Hybrid Modern UI** (Material 3 tonal structure paired with calm, high-legibility server tooling):

- **Calm tonal depth over borders and neon.** Group content with subtle surface steps (`canvas -> card -> tonal well`) instead of heavy outlines, drop shadows, or glowing accents.
- **Scannable at a glance, uncluttered by default.** Keep pages focused on what a server host needs right now. Put multi-sentence explanations inside `i` tooltips (`infoTip`) and secondary detail inside popups/drawers (like *What was backed up?* or *Advanced*).
- **Zero visual noise.** Never repeat information in prose when a clean visual widget right above already communicates it, and avoid stamping identical action buttons (`Edit`, `Kick`, `Manage`) onto every row of a list.
- **Friendly for newcomers, fast for power users.** Plain, concrete English labels first; technical details (cron expressions, raw paths, flags) tucked cleanly one click away.

---

## 2. Non-Negotiable Rules (Enforced by Automated Tests)

Breaking any of these will fail `tests/test_styles.py`, `tests/test_ui_styles.py`, or `tests/test_i18n.py`:

1. **Scope every Modern rule to `:root[data-style="modern"]`.**
   - `craft-conductor-modern.css` sits on top of `style.css` and `craft-conductor-theme.css` (Classic). Every selector in `craft-conductor-modern.css` **must** begin with `:root[data-style="modern"]` so Classic is never altered (`test_every_modern_rule_is_only_for_modern`).
   - Always check new UI in **Modern Dark**, **Modern Light**, **Classic**, **High Contrast**, and **Mobile (`390px`)**.
2. **WCAG AAA text readability (`>= 7:1`) and crisp UI boundaries (`>= 3:1`).**
   - Every text/surface pair in Modern (Dark, Light, and High Contrast) must meet **>= 7:1** contrast (`test_colours_stay_readable`, `test_modern_high_contrast_is_aaa_too`).
   - Interactive borders, focus rings, and metric/progress bars must meet **>= 3:1** contrast against their surrounding surface.
   - Body copy stays `16px/1.5 var(--sans)` (self-hosted Roboto); console and code/cron editors stay monospace (`13px/1.5 var(--mono)`) on a dark well in both Light and Dark themes.
3. **`44x44px` minimum hit targets everywhere (mouse and touch).**
   - Every clickable control—buttons, inputs, selects, checkboxes/radio labels, segmented tabs, day chips, clickable list rows, icon buttons, and close/cancel buttons—must be at least `44px` tall (and `44px` wide for icon/chip targets) (`test_modern_targets_light_and_motion`).
4. **Flat elevation and calm motion.**
   - **No page-level box shadows, no neon glow, and no hover lift (`translateY`).** Only floating layers (`.modal`, `.info-bubble`, dropdown menus) cast `--shadow-pop`.
   - Hover states change background/border smoothly (`140ms ease`) and disable transitions under `@media (prefers-reduced-motion: reduce)`.
5. **Button & CTA restraint.**
   - **Never use solid blinding neon cyan (`#5CE7F7` / `#00E5FF`) as a filled button, chip, or large chart/bar background.**
   - Only flagship launch/create/confirm actions (`Start`, `Create my server`, dialog confirmations) carry `.cta` (which uses calm accent-tonal `--selected-bg` + `--selected-fg`).
   - Ordinary primary actions (`Save`, `Save settings`, `Back up now`, `Copy`) use `.btn.primary` *without* `.cta` (rendered as calm standard tonal `--tonal-btn-bg`) (`test_only_cta_buttons_keep_the_filled_accent`).
6. **Complete translations & documentation.**
   - Every new user-visible English string must be added to all 9 catalogs in `src/craft_conductor/webui/i18n/*.json` (`tests/test_i18n.py`).
   - New pages require a matching section in `src/craft_conductor/webui/manual.md` and refreshed screenshots via `tests/test_screenshots.py`.

---

## 3. Color Tokens & Semantic Roles

Always reference CSS custom properties from `craft-conductor-modern.css`—never hardcode colors that break Light mode or High Contrast.

### Surface & Text Palette

| Token | Modern Dark | Modern Light | Role |
|---|---|---|---|
| `--bg` | `#0B0E11` | `#EDF2F5` | App canvas & seamless top bar |
| `--nav` | `#10151A` | `#E4ECF1` | Sidebar navigation rail |
| `--panel` | `#151B22` | `#FFFFFF` | Primary borderless content cards |
| `--panel-2` | `#1F2731` | `#E8F0F4` | Tonal wells, sub-panels, field fills, segmented tracks |
| `--track` | `#293340` | `#D5E1E8` | Progress tracks, inactive timeline rails |
| `--border` | `#202831` | `#D2DCE3` | Hairline dividers (tables, sidebar edge, subtle separators) |
| `--field-border` | `#7E8E9E` | `#5E7280` | Accessible `>= 3:1` outlines on inputs & selects |
| `--text` / `--bright` | `#EEF3F7` | `#13222C` / `#10181C` | Primary headings & body text |
| `--muted` | `#B8C5D1` | `#344A58` | Secondary labels, hints, inactive nav (`>= 7:1` AAA) |
| `--console-bg` / `--console-fg` | `#080B0E` / `#E3ECF2` | `#0D1317` / `#E3ECF2` | Console & code wells (always dark) |

### Interactive & Semantic Tokens

| Semantic Meaning | Dark Tokens | Light Tokens | Use For |
|---|---|---|---|
| **Standard tonal action** | `--tonal-btn-bg: #24303B` / `--tonal-btn-fg: #E6EFF6` | `--tonal-btn-bg: #DFEAF0` / `--tonal-btn-fg: #10232E` | `Save`, `Restart`, presets, secondary controls |
| **Selected / active / CTA** | `--selected-bg: #13343E` / `--selected-fg: #B8F4FF` | `--selected-bg: #D5EFF5` / `--selected-fg: #052B34` | Active nav pill, active tab, selected day chips, `.cta` buttons, active schedule bars |
| **Accent bar / focus / indicator** | `--accent-bar: #00E5FF` / `--accent: #5CE7F7` / `--metric-bar: #74DBEE` | `--accent-bar: #005364` / `--accent: #005364` / `--metric-bar: #004D5D` | Focus rings, `3px` active sidebar bar, metric bars, vertical resize grips, inline links, checkbox fills |
| **Healthy / safe / running** | `--ok-bg: #123421` / `--ok-fg: #A8F5C2` / `--ok-dot: #4ADE80` | `--ok-bg: #D1F2DC` / `--ok-fg: #093317` / `--ok-dot: #15803D` | `Running` pill, verified backups, safe scheduled backup markers |
| **Warning / attention** | `--warn-bg: #3E2D0F` / `--warn-fg: #FFE2A8` / `--warn: #FFD06B` | `--warn-bg: #FDE5B4` / `--warn-fg: #3B2200` / `--warn: #5E3A00` | **Warnings & pending states only** (`Starting`, `Beta`, lag/setup notices). Do **not** use amber/gold for neutral or positive items like backups. |
| **Danger / stop / error** | `--bad-bg: #4F1B1D` / `--bad-fg: #FFDAD8` / `--danger: #FFB0B8` | `--bad-bg: #FDE0DD` / `--bad-fg: #540B0E` / `--danger: #7F1228` | `Stop`, `Delete`, crash/error notices |

---

## 4. Radii, Spacing & Surface Hierarchy

Stick to the established "halfway rounded" corner scale:

- **Primary cards (`.card`, `.modal`):** `var(--radius)` = `17px`, borderless on `--bg`, padding `20px 22px`, stacked with `14px–16px` gap.
- **Controls (`.btn`, `input`, `select`, segmented container):** `var(--cc-control-radius)` = `14px`, `min-height: 44px`.
- **Inner wells & sub-panels (notices, recessed timeline/code wells, nested groups):** `var(--cc-inner-radius)` = `13px`, `background: var(--panel-2)` (or a deeper recessed well like `#0D1217` dark / `#EFF4F7` light when hosting visual charts/timelines).
- **Active nav items, status pills, tab items, day chips:** `var(--cc-nav-radius)` = `12px`.
- **Player avatars / small thumbnails:** `var(--cc-avatar-radius)` = `8px` squircle.

---

## 5. Canonical Component Patterns (Reuse Before Inventing)

- **App Frame & Navigation:** Never invent inline breadcrumbs (`Server > Settings`). Every server page lives inside the shared shell: sidebar on the left (`Maintenance -> ...` for server operations) and the seamless top bar (`Running` pill, server name, `Start / Restart / Stop`, bell).
- **Mode & View Switchers:** Use the borderless tonal segmented pill (`.setup-tabs` / `.cc-style-switch`: `--panel-2` track with `--selected-bg` active pill). Do **not** draw outlined radio cards for simple 2–3-way mode toggles.
- **Lists & Repeated Rows:** Avoid putting identical buttons (`Edit`, `Kick`, `Ban`) on every row. Make rows cleanly tappable/clickable:
  - Desktop/inline actions: click-to-expand inline action trays (as on the **Players** page).
  - Drill-down / mobile lists: full-width `48px` `--panel-2` rows with a subtle right chevron `›` that open a dedicated sub-view or modal.
- **Modals & Option Lists:**
  - Use `.modal` (`17px` radius, `--panel`, `--shadow-pop`) over `--backdrop`.
  - For **1-click action choices** (e.g., *Start outside scheduled hours*, *Quick start*), use **borderless** tonal cards: `--selected-bg` for the recommended default and `--panel-2` for the others—no bright cyan outline.
  - Reserve `border-color: var(--accent-bar)` strictly for stateful radio `.choice.selected` pickers that wait for a separate Confirm button.
- **Tooltips & Help Copy:** Use the `20px` circular `i` badge (`infoTip(...)`) next to section headings or checkboxes for explanatory text instead of paragraphs under labels.
- **Visual Timelines & Data Widgets:**
  - Prefer calm, direct-manipulation visuals (borderless `--selected-bg` bars with crisp `3px–3.5px` vertical `--accent` edge grips, clean sparklines, M3 metric bars) over dense checkerboard grids.
  - Keep event pins aligned on a consistent baseline using semantic tokens (`--ok-dot` for backups, `--text`/`--muted` for restarts) and position inline bar labels so they never collide with pins.
  - On mobile (`< 768px`), adapt interaction models thoughtfully rather than shrinking a desktop drag widget—use clean tappable rows leading into native/dial pickers.
- **Icons & Brand Mark:**
  - App icon: unified smoked-chrome `CC` generated from `packaging/icon-source.png` via `packaging/icon_from_picture.py`.
  - UI icons: clean `1.8px`-stroke monochrome SVGs (`stroke="currentColor"`, `fill="none"`, `stroke-linecap="round"`, `stroke-linejoin="round"`).

---

## 6. Where You Have Artistic & Creative Freedom

This guide is a shared design language, **not a rigid template**. You are encouraged to be creative with:

- **Page composition & card choreography:** Choose the card grouping, column split (e.g., 2-column sub-panels, full-width hero widgets, compact side-by-side cards), and visual hierarchy that best fits the feature's mental model.
- **Purpose-built interactive widgets:** Timelines, range sliders, sparklines, dial pickers, status matrices, search/filter bars, and live previews are welcome whenever they make a task clearer than raw form fields—as long as they are built from our surface, accent, and semantic tokens.
- **Progressive disclosure:** Feel free to introduce clean popups, inline expanders, summary strips, or `Advanced` drawers to keep the primary view effortless while keeping power features close at hand.
- **Thoughtful micro-details:** Subtle inline computed feedback (e.g., *"Stops automatically at 3:00 PM"*, *"Next: starts today 6:00 PM"*, pin-free label positioning, smart presets) elevates the UX far more than decorative chrome ever could.

**The litmus test:** If you drop your new page between **Dashboard**, **Backups**, **Players**, and **Settings** in both Modern Dark and Modern Light, it should feel unmistakably designed by the same hand—calm, legible, borderless, and purposeful.

---

## 7. Quick Pre-PR Checklist for New UI

- [ ] Uses CSS variables from `craft-conductor-modern.css` (zero hardcoded dark-only hexes or neon cyan button fills).
- [ ] Every new Modern CSS rule starts with `:root[data-style="modern"]`; Classic stays intact.
- [ ] Checked visually in **Modern Dark**, **Modern Light**, and **Mobile (`390px`)**.
- [ ] All interactive controls are `>= 44x44px`; all text passes `>= 7:1` WCAG AAA.
- [ ] Only true launch/create/confirm actions carry `.cta`.
- [ ] All new strings added to all 9 `i18n/*.json` files; `manual.md` and screenshots updated.
- [ ] `pytest tests/test_styles.py tests/test_ui_styles.py tests/test_i18n.py -q` passes with `CRAFT_UI_NODE` and `CRAFT_UI_PLAYWRIGHT` set.
