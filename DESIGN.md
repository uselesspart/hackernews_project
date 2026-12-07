---
name: Hacker News Tech Analytics
description: Russian-language technology discussion analytics
colors:
  bg: "#f3f5f3"
  surface: "#fcfdfb"
  surface-sunken: "#e8ede8"
  border: "#d7dfd8"
  border-strong: "#acb9ae"
  text: "#202b25"
  text-secondary: "#4a594e"
  text-muted: "#637166"
  accent: "#b8421d"
  accent-hover: "#913014"
  accent-soft: "#fae9df"
  on-accent: "#fff"
  focus-ring: "#b8421d"
  data-bar: "#356e61"
  data-bar-muted: "#b9c5ba"
  sent-pos: "#356e61"
  sent-neu: "#b9c5ba"
  sent-neg: "#ba5146"
  grid: "#d7dfd8"
  note-bg: "#f2ecdc"
  note-border: "#d6c99e"
  danger-text: "#ad3127"
  dark-bg: "#171f1b"
  dark-surface: "#1d2821"
  dark-surface-sunken: "#26332a"
  dark-border: "#344439"
  dark-border-strong: "#536959"
  dark-text: "#edf2e9"
  dark-text-secondary: "#bbc9bb"
  dark-text-muted: "#a0b29f"
  dark-accent: "#ffa477"
  dark-accent-hover: "#ffbf9e"
  dark-accent-soft: "#433126"
  dark-on-accent: "#202b25"
  dark-focus-ring: "#ffa477"
  dark-data-bar: "#75b8a2"
  dark-data-bar-muted: "#536959"
  dark-sent-pos: "#75b8a2"
  dark-sent-neu: "#536959"
  dark-sent-neg: "#ed8b7b"
  dark-grid: "#344439"
  dark-note-bg: "#332f23"
  dark-note-border: "#6a5e3d"
  dark-danger-text: "#ff9a8b"
typography:
  display:
    fontFamily: "Golos Text, Segoe UI, Arial, sans-serif"
    fontSize: "3.5rem"
    fontWeight: 500
    lineHeight: 1.08
    letterSpacing: "-0.04em"
  headline:
    fontFamily: "Golos Text, Segoe UI, Arial, sans-serif"
    fontSize: "1.75rem"
    fontWeight: 500
    lineHeight: 1.1
    letterSpacing: "-0.01em"
  title:
    fontSize: "1.125rem"
    fontWeight: 500
    lineHeight: 1.1
  body:
    fontFamily: "Golos Text, Segoe UI, Arial, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.65
  label:
    fontSize: "0.875rem"
  figure:
    fontSize: "2.5rem"
    fontWeight: 500
    lineHeight: 1.1
    letterSpacing: "-0.02em"
  numeric:
    fontFamily: "Cascadia Mono, SFMono-Regular, Consolas, monospace"
    fontSize: "13px"
rounded:
  sm: "4px"
  default: "8px"
  chip: "3px"
  pill: "999px"
spacing:
  "1": "4px"
  "2": "8px"
  "3": "12px"
  "4": "16px"
  "5": "24px"
  "6": "32px"
  "7": "48px"
  "8": "64px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    rounded: "{rounded.sm}"
    padding: "0.7rem 1rem"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
  button-neutral:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.default}"
    padding: "0 24px"
    height: "44px"
  search-field:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.default}"
    height: "44px"
    padding: "0 32px 0 40px"
  chip:
    textColor: "{colors.text-secondary}"
    rounded: "{rounded.chip}"
    padding: "2px 12px"
  quote:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.sm}"
    padding: "16px"
---
# Design System: Hacker News Tech Analytics

## Overview

Hacker News orange identifies navigation, links and selection within a muted green neutral interface. The application uses compact analysis surfaces, readable Russian text and visible methodological qualifications.

Golos Text is served locally, including Cyrillic; the interface can be demonstrated without remote asset requests. The semantic atlas uses stored coordinates and model neighbors, with the same selection response for keyboard focus and pointer hover.

**Key Characteristics:**

- HN orange with green-tinted neutrals.
- Flat data rows and bordered analytical surfaces.
- Self-hosted Cyrillic typography and shared navigation.
- Data-derived atlas with focus and hover selection.

## Colors

### Primary

HN orange (`accent`) marks the header rule, HN block, links, focus and selected atlas relationships. `accent-hover` deepens interactive links; `accent-soft` supports selected suggestions and atlas halos. `on-accent` is the foreground for filled actions.

### Secondary

Analytical green (`data-bar` and `sent-pos`) carries data bars and positive sentiment. Muted green (`sent-neu`) and restrained red (`sent-neg`) encode the other sentiment classes. `danger-text` is reserved for errors.

### Neutral

`bg`, `surface` and `surface-sunken` separate page, content and recessed controls. `border` and `border-strong` define data rows and stronger boundaries. The three text tokens separate primary content, explanations and metadata. `note-bg` and `note-border` distinguish low-data qualifications.

The `dark-` frontmatter entries record the corresponding dark-theme values. In CSS the same semantic property names change under explicit dark mode or the system preference; components do not hardcode a separate palette.

**The Data Color Rule.** Use orange for identity and selection, green for ordinary quantitative bars and positive sentiment, and the negative sentiment token for negative values.

## Typography

Golos Text is the single display and body family, with Segoe UI, Arial and sans-serif fallbacks. The local variable font supports weights 400-900. Cascadia Mono, SFMono-Regular, Consolas and monospace form the numeric/keyboard fallback stack.

The frontmatter records the desktop hierarchy. Large page names use the display role; section headings use headline; small subheadings use title. Body prose is limited to 70ch where applicable. Metadata uses the small scale (0.875rem or 0.8125rem). Ranking values use the numeric role; table columns use tabular figures. Standalone large statistics use proportional figures.

Display size becomes 3rem at 1000px and 2.25rem at 600px. At 600px, section headings become 1.5rem and statistics 2rem. Secondary route headings use 2.5rem desktop and 2rem mobile.

## Layout

A centered container (maximum 1280px) shares edges across header, main and footer. Desktop main padding is 40px 32px 80px; at 600px it becomes 28px 20px 56px. Sections use a top divider, 48px margin and 48px top padding, with 16px internal gaps. The spacing scale is based on 4px.

The overview uses a 1.15:1 two-column intro/atlas grid with a 48px gap, stacked at 1100px, with its gap reduced to 32px at 1000px. Analysis pairs use auto-fit columns with a 420px minimum capped at available width. Tables scroll within their container. Metric rows become two columns at 600px. Ranking bars reflow below labels at 560px.

The sticky header is 76px tall. At 1000px it becomes 116px with a second, horizontally scrolling navigation row. At 600px the wordmark is hidden and the HN block remains. Anchor scroll padding includes header height plus 16px.

## Elevation & Depth

Most surfaces are flat, separated by borders, neutral tones and whitespace. Search suggestions use an overlay shadow (`0 12px 32px rgb(0 0 0 / 0.12)`); chart tooltips use `0 4px 16px rgb(0 0 0 / 0.12)`. Selected segmented options use `0 1px 2px rgb(0 0 0 / 0.12)`.

**The Flat Data Rule.** Ranking, story and metric rows use dividers and tonal hover states; shadows belong to overlays or a selected segmented control.

## Shapes

Analytical tables, the atlas frame and data rows are square. Notes, quotes, hero search and filled methodology actions use small corners. Standard search and neutral buttons use the default radius. Category chips have compact corners; related-technology links retain pill shapes. Do not apply a blanket radius rule across these distinct roles.

## Components

### Buttons

Neutral actions have a surface fill, strong border, 600 weight and minimum 44px height. Hover changes to the recessed surface and muted-text border. Methodology inference uses an orange filled action, 4px corners and the primary hover token. Buttons depress 1px on activation; disabled controls have 0.65 opacity.

### Chips

Category chips are bordered, transparent metadata labels with a 28px minimum height. Related-technology links are interactive pills (36px minimum height), turning orange at hover.

### Cards / Containers

Quotes have a bordered surface with small corners and 16px padding. Metrics remain a shared flat row with strong top/bottom borders and vertical separators; desktop cells use 24px padding. Tables use bordered surfaces and recessed headers.

### Inputs / Fields

Search inputs use strong borders, a left SVG icon and a 44px minimum height; hero search increases to 60px and small corners. Hover strengthens the border. Search focus uses a 2px orange outline with no offset. Selected suggestions use the soft accent surface and underline matched text. Popovers fade in over 120ms.

### Navigation

Shared navigation has 13px text, 44px minimum targets and a 2px orange underline on hover/current route. The underline animates over 160ms. All ordinary keyboard focus uses a 2px semantic focus ring with a 2px offset. Theme cycling supports system, light and dark.

### Ranking rows and charts

Ranking rows are at least 52px high with a rank, technology label, square 10px bar and right-aligned numeric value. Hover adds a recessed surface. Story rows use top dividers and 24px vertical padding. Sentiment bars have text legends; quantitative charts retain table alternatives.

### Context atlas

The overview atlas is an SVG on a bordered surface. Actual stored coordinates place the points. Pointer entry or keyboard focus selects a technology, displays its halo, highlights model neighbors and updates the footer. Links open technology profiles. Selected labels have greater weight; focus adds a text-colored point stroke. The plot height is capped at 360px. Atlas text uses 13px SVG units on desktop, 20px at 600px and 24px at 360px; these scale with the SVG viewBox. Label collision checks estimate width as 12 times the name length plus 12 SVG units. The atlas header/footer use 20px 24px padding, reduced to 12px 16px at 600px.

State transitions use the standard easing and short durations recorded in the sidecar. Reduced-motion mode limits animation and transition durations to 0.01ms and disables smooth scrolling.

## Do's and Don'ts

### Do:

- **Do** use semantic CSS custom properties so light, dark and system themes stay consistent.
- **Do** preserve keyboard focus, reduced motion and responsive navigation.
- **Do** render measured values and model relationships from the existing API.
- **Do** keep preliminary AI labels and methodological limitations visible.

### Don't:

- **Don't** turn ranking or metric rows into a repeated grid of raised cards.
- **Don't** introduce remote font or decorative asset dependencies into the local demo.
- **Don't** communicate sentiment or map selection through color alone.
