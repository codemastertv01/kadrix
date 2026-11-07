---
name: Kadrix
description: An AI producer for YouTube channels — the whole production line in one Telegram chat.
colors:
  lapis-night: "#0B1220"
  lapis-deep: "#0E1729"
  slate-surface: "#121C2E"
  slate-raised: "#19253B"
  frost-ink: "#EAF0F7"
  haze-muted: "#93A4BC"
  haze-dim: "#7E90A9"
  samarkand-turquoise: "#1FB6C1"
  turquoise-ink: "#03161A"
  tilework-gold: "#F4B740"
  signal-green: "#3DD68C"
  signal-red: "#FF6B6B"
  signal-blue: "#7AA7FF"
  chart-teal: "#17A3AE"
  day-bg: "#F3F5F9"
  day-surface: "#FFFFFF"
  day-raised: "#EDF1F7"
  day-ink: "#0F1B2D"
  day-muted: "#56677F"
  day-turquoise: "#0B7C86"
  day-gold: "#9A6400"
  day-chart: "#008C99"
typography:
  display:
    fontFamily: "Unbounded, Onest, system-ui, sans-serif"
    fontSize: "clamp(34px, 5.6vw, 66px)"
    fontWeight: 700
    lineHeight: 1.04
    letterSpacing: "-0.035em"
  headline:
    fontFamily: "Unbounded, Onest, system-ui, sans-serif"
    fontSize: "clamp(28px, 3.8vw, 44px)"
    fontWeight: 700
    lineHeight: 1.08
    letterSpacing: "-0.03em"
  title:
    fontFamily: "Unbounded, Onest, system-ui, sans-serif"
    fontSize: "clamp(20px, 2vw, 24px)"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  body:
    fontFamily: "Onest, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.6
  app-body:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, Noto Sans, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
  app-title:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, Noto Sans, sans-serif"
    fontSize: "20px"
    fontWeight: 750
    letterSpacing: "-0.01em"
  label:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, Noto Sans, sans-serif"
    fontSize: "13px"
    fontWeight: 650
rounded:
  sm: "10px"
  md: "14px"
  lg: "18px"
  xl: "24px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "14px"
  lg: "18px"
  xl: "22px"
components:
  button-primary:
    backgroundColor: "{colors.samarkand-turquoise}"
    textColor: "{colors.turquoise-ink}"
    rounded: "{rounded.md}"
    padding: "12px 16px"
    height: "46px"
  button-secondary:
    backgroundColor: "{colors.slate-raised}"
    textColor: "{colors.frost-ink}"
    rounded: "{rounded.md}"
    padding: "12px 16px"
    height: "46px"
  button-danger:
    backgroundColor: "rgba(255, 107, 107, .14)"
    textColor: "{colors.signal-red}"
    rounded: "{rounded.md}"
  button-site-primary:
    backgroundColor: "{colors.samarkand-turquoise}"
    textColor: "{colors.turquoise-ink}"
    rounded: "{rounded.pill}"
    padding: "0 20px"
    height: "46px"
  card:
    backgroundColor: "{colors.slate-surface}"
    rounded: "{rounded.lg}"
    padding: "14px"
  input:
    backgroundColor: "{colors.slate-raised}"
    textColor: "{colors.frost-ink}"
    rounded: "{rounded.sm}"
    padding: "11px 12px"
  chip:
    backgroundColor: "{colors.slate-raised}"
    textColor: "{colors.haze-muted}"
    rounded: "{rounded.pill}"
    padding: "3px 9px"
  segmented:
    backgroundColor: "{colors.slate-raised}"
    rounded: "{rounded.md}"
    padding: "4px"
---

# Design System: Kadrix

## Overview

**Creative North Star: "The Night Rundown"**

Kadrix is a broadcast desk that works while the channel owner is away: a lapis night sky, Samarkand turquoise for everything that is done or actionable, and tilework gold for the one thing happening *now*. The name comes from *kadr* (a film frame), and the system behaves like a studio rundown sheet: times on a rail, stations in order, one live row lit.

There are two registers on one palette. The panel and Telegram Mini App are an operating tool used on a phone inside Telegram: system fonts, compact rounded-rectangle controls, Telegram's own light/dark scheme honoured. The public site and legal pages are a statement: the Unbounded display face, pill buttons, generous scale, and committed dark lapis. Both share the colour roles, the icon set, and the rule that gold means "live".

The brand never decorates with glow, gradient text or emoji icons. Depth comes from tonal surfaces and a single soft neutral shadow; emphasis comes from weight and size.

**Key Characteristics:**
- Night-lapis ground with tonal slate surfaces, one turquoise accent, gold reserved for the live moment.
- Two registers: system-font operating UI (panel) and Unbounded/Onest statement pages (site, legal).
- Authored stroke icons (1.9px stroke, round caps) everywhere; never emoji or glyph icons.
- Times and numbers in tabular figures.
- Three interface languages (Uzbek, Russian, English); every face covers Latin, Latin-ext and Cyrillic.

## Colors

A night palette: deep lapis neutrals, one saturated turquoise, one warm gold, and muted signal colours for status.

### Primary
- **Samarkand Turquoise** (`samarkand-turquoise`): primary buttons, active tab, selected toggles, completed rundown stations, links on legal pages, focus border on inputs. Text on it is the near-black `turquoise-ink`. In the light theme it deepens to `day-turquoise` for contrast.

### Secondary
- **Tilework Gold** (`tilework-gold`): the *live* marker only — the current station on the rundown, the playhead chip, the "needs review" callout, text selection on the site, keyboard focus rings on the site, quota warnings. Light theme: `day-gold`.

### Tertiary
- **Chart Teal** (`chart-teal` / `day-chart`): data marks in admin charts and meters. Validated for contrast against both surfaces; it is a separate token so charts never borrow the button accent.

### Neutral
- **Lapis Night** (`lapis-night`): page background in the dark theme and on all public pages.
- **Lapis Deep** (`lapis-deep`): alternate section band on the site (languages, plans).
- **Slate Surface** (`slate-surface`): cards, boards, plan cards, chart cards.
- **Slate Raised** (`slate-raised`): inputs, segmented controls, secondary buttons, chips, skeletons.
- **Frost Ink** (`frost-ink`): primary text.
- **Haze Muted** (`haze-muted`): secondary text, labels, axis text.
- **Haze Dim** (`haze-dim`): tertiary notes on the site and legal pages (≥4.5:1 on Slate Surface).
- Hairline borders are `rgba(150, 175, 210, .13–.14)` on dark and `rgba(15, 27, 45, .10)` on light.
- **Signals**: `signal-green` (ok, QA pass), `signal-red` (danger, failures), `signal-blue` (info). Each has a ~14% soft fill for chips and callouts and always ships with an icon or label.

### Named Rules
**The Live Gold Rule.** Gold marks the single thing happening now (or the single thing that needs the owner). Never use it for a second series, a decorative accent, or more than one element per view.

**The Two Themes, One Meaning Rule.** The panel follows Telegram's colour scheme (`day-*` tokens in light); roles never change meaning between themes. Public pages stay on Lapis Night.

## Typography

**Display Font:** Unbounded (fallback Onest, system-ui) — site and legal headings, rundown times.
**Body Font:** Onest (fallback system-ui) — site and legal body.
**App Font:** the platform system stack — panel and Mini App, so it feels native inside Telegram.

**Character:** Unbounded is wide and confident, a broadcast-graphics voice; Onest is a calm grotesk that sets Uzbek Latin and Russian Cyrillic equally well. Both are self-hosted (`/static/*.woff2`, Latin, Latin-ext and Cyrillic subsets).

### Hierarchy
- **Display** (700, clamp 34–66px, 1.04, -0.035em): the site's single hero headline.
- **Headline** (700, clamp 28–44px, 1.08, -0.03em): site section heads; legal page title (clamp 30–46px).
- **Title** (600, clamp 20–24px, 1.2, -0.02em): rundown stations, FAQ questions (18px), legal section heads (21px).
- **Body** (400, 16–17px, 1.6–1.7): site and legal copy; measure capped near 40–44em.
- **App title** (750, 20px) / **app body** (400, 15px, 1.45): panel screens.
- **Label** (650, 13px): form labels and section labels in the panel, sentence case.

### Named Rules
**The No Kicker Rule.** Headings carry their own weight. No eyebrow or tracked-caps label above a heading.

**The Tabular Time Rule.** Every time, count, price and quota number uses tabular figures.

## Layout

Mobile-first. The panel is a single column (max 480px tab bar, 16px gutters) with a fixed bottom tab bar respecting safe-area insets, stacks spaced 10px (`stack`) or 18px (`stack-lg`), and section labels with 22px above and 8px below.

The site uses a 1180px container with fluid gutters `clamp(16px, 4vw, 40px)` and section padding `clamp(56px, 8vw, 112px)`. The hero is two columns (text 1.08fr, board 0.92fr) collapsing to one below 900px. The rundown is a four-column grid (time · pin · text · artifact) that collapses to a two-column rail layout on phones. Legal pages use a 240px sticky table of contents beside a 44em article, stacking below 860px.

## Elevation & Depth

Mostly flat with tonal layering: Lapis Night → Slate Surface → Slate Raised. One neutral soft shadow lifts floating things (active segmented button, hero board, playhead chip); nothing glows.

### Shadow Vocabulary
- **Panel lift** (`box-shadow: 0 8px 24px -12px rgba(0,0,0,.55)`; light `0 8px 22px -14px rgba(15,27,45,.35)`): active segment, toasts, sheets.
- **Board lift** (`box-shadow: 0 30px 60px -30px rgba(0,0,0,.6)`): the hero rundown board on the site.
- **Chip lift** (`box-shadow: 0 10px 20px -12px rgba(0,0,0,.7)`): the sticky playhead chip.

### Named Rules
**The No Glow Rule.** Shadows are neutral and offset. Live state is shown with a solid fill and a crisp outline ring (`outline: 2px solid` gold at 35–40% with 2–3px offset), never a coloured blurred halo.

## Shapes

Soft rounded rectangles in the panel (10px inputs and small buttons, 14px buttons and segmented controls, 18px cards, 13px avatars); the site adds 24px boards, 22px plan cards, 28px CTA box, and pill buttons. Chips, language switchers and status dots are full pills or circles. Borders are 1px hairlines; no coloured side stripes.

## Components

### Buttons
- **Panel shape:** gently rounded rectangle (14px; small 10px), min-height 46px (small 36px), weight 700.
- **Primary:** Samarkand Turquoise with Turquoise Ink text. **Secondary:** Slate Raised with Frost Ink. **Danger:** red soft fill with red text. **Gold:** reserved for a single live/review action.
- **Press:** scale to 0.97; disabled at 50% opacity. A busy state swaps the label for a spinner.
- **Site shape:** pill (999px), 46px tall (small 38px); primary hovers to a lighter turquoise; secondary is Slate Surface with a hairline border.

### Chips
- **Style:** pill, Slate Raised fill, Haze Muted text, 12px/650, with a 6px leading dot in the current colour. Status variants use the signal soft fills. On the site, `on` chips use a turquoise soft fill.

### Cards / Containers
- **Corner Style:** 18px (panel), 22–24px (site boards and plans).
- **Background:** Slate Surface on Lapis Night; hairline border.
- **Shadow Strategy:** flat; see Elevation.
- **Internal Padding:** 14px (panel), 16–24px (site).

### Inputs / Fields
- **Style:** Slate Raised fill, transparent 1px border, 10px radius, 11×12px padding.
- **Focus:** border turns Samarkand Turquoise; no outline glow.
- **Placeholder:** Haze Muted.

### Navigation
- **Panel:** fixed bottom tab bar, icon above 12px/600 label; active tab turns turquoise with a heavier stroke. Telegram BackButton drives back navigation; views slide in 18px with an ease-out (`cubic-bezier(.16, 1, .3, 1)`, 0.32s).
- **Segmented control:** Slate Raised track, 4px inset; the active segment becomes Slate Surface with the panel lift.
- **Site header:** sticky, blurred Lapis Night with a hairline that appears once scrolled; text links in Haze Muted, UZ/RU/EN pill switcher.

### Rundown (signature)
A broadcast rundown sheet: tabular times on a hairline rail, a pin per station, the station title and copy, and an artifact mock (idea scores, hook, code, waveform, caption frame, QA list, Telegram review message, SEO tags, week strip, report). Completed stations fill turquoise; the live station turns gold with an outline ring; on the site a gold playhead chip shows the time of day as the visitor scrolls, and the hero board marks the current station from real Tashkent time.

### Charts (admin)
Single-series columns in Chart Teal, at most 24px wide with a 4px rounded top, hairline grid, a muted limit line, one direct label on the latest value, hover tooltip, and a "table view" toggle. KPI tiles use a meter whose fill turns gold at 80% and red at 95%.

## Do's and Don'ts

### Do:
- **Do** keep gold for one live or needs-attention element per view (The Live Gold Rule).
- **Do** use the authored stroke icon set (24px grid, 1.9px stroke, round caps and joins) for every icon.
- **Do** set times, counts and prices in tabular figures.
- **Do** honour Telegram's colour scheme in the panel via the `day-*` tokens; keep public pages on Lapis Night.
- **Do** self-host fonts with Latin, Latin-ext and Cyrillic subsets so Uzbek, Russian and English render identically.
- **Do** theme browser surfaces on the site: gold selection, gold focus ring, slate scrollbar.

### Don't:
- **Don't** use coloured glow shadows or zero-offset halos (The No Glow Rule).
- **Don't** use emoji or Unicode glyphs as icons in the UI.
- **Don't** put an eyebrow or kicker label above a heading.
- **Don't** use gradient text or coloured side-stripe borders on cards and callouts.
- **Don't** reuse status colours (green, red) as chart series.
- **Don't** pulse or animate indicators that are not tied to live data.
