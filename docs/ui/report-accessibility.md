# Report page accessibility (M1-10) — UI spec

Date: 2026-12-07 — Design note: n/a — small item — Status: approved by the PM on 2026-12-07

Source: QA findings F1, F2, F3 (Major) and F4 (Minor) in `docs/qa/M0.md`.
Target: WCAG 2.2 AA. The page is `output/report.html`, written by `write_html`
in `scraper.py`. It is one static, self-contained page with no external files.

## User and task
- User: a person reading their job report, including people who use only a keyboard or a screen reader.
- Task: find the roles worth opening by searching, filtering to new or remote roles, and sorting by a column.
- Success: every control can be reached and used with the keyboard alone; a screen reader names every control and says how the table is sorted and how many roles are shown.

## Flow

```mermaid
flowchart LR
  A[Report opens: all roles, new first] --> B[Type in search]
  A --> C[Tick New only or Remote only]
  A --> D[Press a column header]
  B --> E[Rows filtered, count announced]
  C --> E
  D --> F[Rows sorted, direction announced]
  E -->|no rows match| G[Empty message]
  G -->|clear search or untick| A
  E --> H[Open a role in a new tab]
  F --> H
```

Auth, permissions, cancel and undo: n/a — a read-only static page with no account and no stored changes.

## States matrix

| Screen / component | Default | Hover | Focus | Disabled | Loading | Empty | Error | Success | Long content | Offline | Permission denied |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Search box | Visible label "Search roles" above or beside the box; placeholder stays as a hint | Border darkens | 2 px outline in the accent colour, 2 px offset | n/a — never disabled | n/a — the page has no loading step | Empty box shows the placeholder | n/a — any text is valid | Rows filter as the user types | Long text scrolls inside the box | Works offline; the page is self-contained | n/a — no accounts |
| "New only" and "Remote only" checkboxes | Native checkbox with its text label | Pointer cursor on box and label | Same outline as the search box | n/a | n/a | n/a | n/a | Rows filter at once | Labels do not wrap on one line at 320 px; they may wrap to a second row | Works offline | n/a |
| Result count | Text "Showing N of M roles" under the controls | n/a — not interactive | n/a — not focusable | n/a | n/a | "Showing 0 of M roles" | n/a | Updates after every filter change and is announced politely to screen readers | n/a | Works offline | n/a |
| Column header (Score, Role, Company, Location, Salary, Stack match, Posted) | A real button inside each header cell, showing the column name; the sorted column also shows ▲ or ▼ | Underline | Outline as above; not covered by anything | n/a | n/a | n/a | n/a | Pressing sorts ascending; pressing again sorts descending; the header cell reports "ascending" or "descending" | Name wraps inside the cell | Works offline | n/a |
| First column header (the NEW badge column) | Header text "New", visible | n/a — not sortable, plain text | n/a — not focusable | n/a | n/a | n/a | n/a | n/a | n/a | Works offline | n/a |
| Table | All matching roles; new roles first with the NEW badge and tinted row | Row hover: none (no row action) | When wider than the screen, the scroll area is focusable and has the name "Roles table" | n/a | n/a | One full-width row: "No roles match. Clear the search or untick the filters." | n/a | n/a | Long titles and locations wrap inside their cells | Works offline | n/a |
| Role link | Role title as the link text | Underline | Outline as above | n/a | n/a | n/a | A role without a web link shows the title as plain text (built in M1-5; not this item) | Opens the job advert in a new tab; the link's name ends with "(opens in a new tab)" for screen readers | Wraps | The link needs the internet; the page itself does not | n/a |
| NEW badge | Text "NEW" on the accent colour | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | Works offline | n/a |

## Breakpoints
- 320 px (reflow): the heading, summary line, search box, checkboxes and count stack in one column and never scroll sideways. The table sits in its own scroll area, which may scroll sideways; a data table is exempt from reflow. The "Stack match" and "Posted" columns stay hidden below 700 px, as today.
- 700 px and wider: all eight columns show; the controls sit on one row.
- 200% zoom at 1280 px: same layout as the 640 px view; nothing is cut off.

## Accessibility notes
- Headings and landmarks: one `h1`; the controls sit in a region with a name ("Filters"); the table has a caption or name ("Roles"); the page keeps `lang="en"` and its title.
- Focus order and keyboard paths: search box → "New only" → "Remote only" → the table scroll area → column header buttons left to right → role links row by row. (Corrected on 2026-12-07 after QA: the scroll area contains the headers, so it comes first in the natural order.) Enter and Space press a header button. Focus stays on the header button after sorting. Nothing covers the focused element.
- Accessible names: the search box is named by its visible label; each header button by its column name; the sorted header cell carries `aria-sort` ("ascending" or "descending") and the others carry none; the count is a polite live region; the ▲ ▼ marks are hidden from screen readers.
- Form labels and errors: the search box has a real `<label>`; there are no errors to associate.
- Contrast: the search box border and the checkbox edges reach at least 3:1 against the page in light and dark. All text keeps at least 4.5:1. The focus outline reaches at least 3:1.
- Targets: header buttons, checkboxes with their labels, and the search box are at least 24×24 CSS px.
- Motion: none on the page.
- Colour is never the only signal: new rows have the NEW text badge as well as the tint; the sorted column has the arrow as well as `aria-sort`.

## Copy
- Search label: "Search roles". Placeholder: "Keyword, company or location".
- Checkboxes: "New only", "Remote only".
- Count: "Showing N of M roles".
- Empty table: "No roles match. Clear the search or untick the filters."
- First header: "New". Other headers: unchanged.
- Link suffix for screen readers: "(opens in a new tab)".

## Tokens used
The page defines its colours as CSS variables with light and dark values. Reuse them; add one.

- Existing: `--bg`, `--fg`, `--mut`, `--line`, `--acc`, `--new`.
- New: `--ctl` for control borders. Light: the current `--mut` value (4.59:1 on the page, measured by QA). Dark: the current dark `--mut` value (6.93:1, measured by QA).
- Focus outline: `--acc`.
- No other hard-coded colours.

## Scope notes for the PM
- In scope: the items above. They close QA F1, F2, F3 and F4.
- Added because the sort code is rewritten anyway: the "Posted" column sorts by date (reviewer note C3). Say if you would rather keep it as a separate item.
- Not in scope: links limited to web links (M1-5); any change to what the report contains.

## Open questions for the PM
- None that block the work. The wording under "Copy" is a proposal; change any of it.
