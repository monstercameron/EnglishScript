# Unified English Web System: Replacing HTML, CSS, and JavaScript

> **Goal:** One strict, natural-English language for markup, styling, layout, and scripting — both declaratively and imperatively — packaged as a **single HTML file** paired with a **Pyodide WebAssembly binary**.

## 1. Design Principles

1. **One language, zero HTML/CSS/JS authored by hand.** Structure, typography, palettes, dark mode, layout, responsive breakpoints, motion, events, hash routing, storage, sandboxing, and compile-time proofs are all written in EnglishScript.
2. **Both declarative and imperative.**
   - Declaratively: `Inside Header:`, `A palette called Vellum has:`, `A font called Serif uses "EB Garamond", serif.`, `A look called Primary Button has:`, `Dress each button as Primary Button.`, `There is a button called Go whose label is "Go", dressed as Primary Button.`, `Keep Save disabled when Agree is not checked.`.
   - Imperatively: `Title the page ...`, `Describe the page as ...`, `Load fonts from "..."`, `Use dark mode.`, `Use light mode.`, `Use system mode.`, `Use the palette Vellum.`, `Dress Status as Alert.`, `Layer Highlight onto Card.`, `Strip Highlight from Card.`, `Style Card:`, `Arrange Grid as a grid of the columns with a gap of 16 pixels.`, `Go to "/settings".`, `Go back.`, `Open Modal.`, `Close Modal.`, `Focus Entry.`, `Scroll to Preview.`, `Scroll to the top.`, `Scroll to anchor "thesis".`, `Copy the text to the clipboard.`, `Download the csv as "report.csv".`, `Mount the source into Stage.`, `Whenever ...:`.
3. **Zero new reserved words.** Every new form is either a `page` / `sandbox` library kind/adjective/verb or a contextual sentence form active when `Use the page library.` is declared.
4. **Compile-time safety and zero CSS/JS injection.**
   - Unknown palette colors, unknown fonts, unknown look names, duplicate style properties in one block, unsafe URLs, and invalid CSS values are refused at compile time.
   - `Dress` and `Clear the look of` respect `Keep` ownership.
   - CSS rules compile into deterministic `@layer es-base, es-kind, es-look, es-layer;` buckets independent of declaration order.
   - `prose` elements render safe formatted paragraphs, headings, tables, blockquotes, lists, links, bold, italic, and inline code purely through DOM text nodes — never `innerHTML`.
5. **Single HTML file + Pyodide WASM bin.**
   - `python -m englishscript app.english --build-app app.html [--pyodide URL_OR_PATH]` compiles and proves the program, collects all imported chapters, extracts zero-FOUC `<style id="es-app-style">`, `<title>`, `<meta description>`, and Google Fonts `<link>` tags, embeds the deterministic runtime zip and base64 payload, and writes one self-contained `.html` file.
   - This entire EnglishScript website (`site/main.english` → `docs/index.html`) and flagship `examples/web_studio.english` (`docs/studio.html`) are built this way.

---

## 2. Markup: Semantic Kinds (Replaces HTML)

### Landmarks and Containers (subkinds of `panel`, all supporting `Inside <holder>:`)
| Kind | HTML element | Extra properties | Extra adjectives |
|---|---|---|---|
| `panel` | `<section>` | `title (text, if any)`, `look`, `anchor (text, if any)`, `panel` | `hidden`, `pressed` |
| `header` | `<header>` | inherits `panel` | inherits `panel` |
| `navigation` | `<nav>` | inherits `panel` | inherits `panel` |
| `sidebar` | `<aside>` | inherits `panel` | inherits `panel` |
| `article` | `<article>` | inherits `panel` | inherits `panel` |
| `footer` | `<footer>` | inherits `panel` | inherits `panel` |
| `dialog` | `<dialog>` | inherits `panel` | `opened`, `dismissed` (momentary) |
| `expander` | `<details>` | `summary (text, starts "")` | `opened` |

### Prose and Visuals
| Kind | HTML element | Properties | Adjectives |
|---|---|---|---|
| `heading` | `<h1>`–`<h6>` | `wording`, `level` (1..6), `look`, `anchor`, `panel` | `hidden` |
| `paragraph` | `<p>` | `wording`, `look`, `panel` | `hidden` |
| `quote` | `<blockquote>` | `wording`, `look`, `panel` | `hidden` |
| `prose` | `<div>` | `wording` (safe formatted Markdown subset), `look`, `panel` | `hidden` |
| `badge` | `<span>` | `wording`, `look`, `panel` | `hidden` |
| `divider` | `<hr>` | `look`, `panel` | `hidden` |
| `note`, `card`, `gauge`, `picture`, `canvas`, `table`, `row`, `cell`, `code` | existing page elements | all extended with `look` | existing + `row` can be `pressed` |

### Controls, Navigation, and Live Mounting
| Kind | HTML element | Key properties & adjectives |
|---|---|---|
| `button` | `<button>` | `label`, `pressed`, `chosen`, `disabled`, `hidden` |
| `link` | `<a>` | `wording`, `target`, `outbound` (`_blank`), `chosen` (auto `aria-current="page"` on matching `#/...` routes) |
| `field` | `<input>` | `wording`, `hint`, `format` (`plain`, `password`, `email`, `search`, `numeric`, `date`, `url`), `entered`, `changed`, `disabled`, `invalid` |
| `editor` | `<textarea>` | `wording`, `hint`, `line count`, `changed`, `disabled`, `invalid` |
| `toggle` | `<input role="switch">` | `label`, `checked`, `disabled`, `changed` |
| `checkbox` | `<input type="checkbox">` | `label`, `checked`, `disabled`, `changed` |
| `slider` | `<input type="range">` | `label`, `level`, `minimum`, `maximum`, `step`, `disabled`, `changed` |
| `menu` / `option` | `<select>` / `<option>` | `hint`, `disabled` / `wording`, `picked` |
| `router` | `window.location.hash` | `path` (starts `"/"`), `changed` (momentary) |
| `keyboard` | window shortcuts | supports single keys and chords (`"Mod+k"`, `"Ctrl+s"`, `"Escape"`) |

---

## 3. Styling and Layout (Replaces CSS)

### Palettes and Fonts
```text
Load fonts from "https://fonts.googleapis.com/css2?family=EB+Garamond:ital,wght@0,400;0,500&display=swap".

A palette called Vellum has:
  Surface is "#f5eedc".
  Ink is "#2a2118".
  Accent is "#8f1d14".
  In dark mode:
    Surface is "#1b1611".
    Ink is "#ecdfc4".
    Accent is "#df7d68".

A font called Serif uses "EB Garamond", "Georgia", serif.
Use the palette Vellum.
Use the font Serif.
```

### Looks, States, Dark Mode, and Responsive Rules
```text
A look called Primary Button has:
  Background is accent.
  Text color is white.
  Padding is 10 pixels vertically and 18 pixels horizontally.
  Rounded corners are 4 pixels.
  Border is double in ink.
  Shadow is crisp of 4 pixels in rule.
  Smooth transition over 0.16 seconds.
  When hovered:
    Background is accent darkened by 10%.
    Lifted by 1 pixel.
  When chosen:
    Background is ink.
  In dark mode:
    Shadow is none.
  On a narrow screen:
    Full width.
```

Supported rule categories include:
- **Layout:** `Row`, `Stack`, `Grid of <n> columns`, `Grid of <n> pixels and the rest`, `Columns of ...`, `Auto grid of at least <n> pixels`, `Gap is <n> pixels`, `Spanning <n> columns`, `Spanning all columns`, `Items aligned to the center|start|end|stretched`, `Items spaced apart|centered|at the start|at the end`, `Align self to the ...`, `Wrapped`, `Growing`, `Fixed size`, `Pushed to the left|right`, `Centered block`.
- **Positioning & Sizing:** `Full width`, `Full height`, `Full screen height`, `Width is <n> pixels | <p>% | at most <n> pixels [, centered] | at least <n> pixels`, `Height is ...`, `Sticky at the top|bottom`, `Sticky <n> pixels from the top`, `Fixed at the top right`, `Layer is <n>`, `Scrollable [up to <n> pixels]`, `Scroll horizontally`, `Clipped`.
- **Surface & Borders:** `Background is <color>`, `Vellum grain`, `Border is none | double in <color> | dotted in <color> | <n> pixels [solid|double|dotted|dashed] in <color>`, `Top/Bottom/Left/Right border is ...`, `Outline is <n> pixels in <color> [, offset by <n> pixels]`, `Rounded corners are <n> pixels`, `Pill shaped`, `Shadow is none|soft|raised|deep|crisp [of <n> pixels] in <color>`, `Opacity is <p>%`.
- **Typography:** `Font is <Name>`, `Text color is <color>`, `Text size is <n> pixels`, `Fluid text size from <lo> to <hi> pixels`, `Line height is <n>`, `Letter spacing is <n> pixels`, `Text aligned to the left|center|right`, `Bold text`, `Medium text`, `Normal text`, `Italic text`, `Small caps`, `Uppercase text`, `Lowercase text`, `Underlined text`, `No underline`, `Struck through`, `Oldstyle numbers`, `Tabular numbers`, `Drop cap in <color>`, `Balanced text`, `Preformatted`, `Single line`, `Not selectable`.
- **Motion & Interaction:** `Pointer cursor`, `Default cursor`, `Lifted by <n> pixels`, `Scaled to <p>%`, `Smooth transition over <s> seconds`, `Fade in over <s> seconds`, `Slide up over <s> seconds`.

### Imperative Styling & Sandbox Execution
- `Dress <thing> as <Look>.`, `Layer <Look> onto <thing>.`, `Strip <Look> from <thing>.`, `Clear the look of <thing>.`
- `Style <thing>:` block with live expressions (`Background is the swatch.`, `Opacity is the strength.`, `Width is the share.`, `Gap is the spacing pixels.`).
- `Arrange <panel> as a grid of the columns with a gap of 12 pixels.`
- `Use the sandbox library.` provides `the run output of`, `the run status of`, `the lint report of`, `the proof report of`, and `the bundled wording of`, while `Mount <source> into <panel>.` runs live scoped nested EnglishScript apps without affecting host styles or routes.

---

## 4. Packaging a Single-HTML WebAssembly App

```bash
python -m englishscript examples/web_studio.english --build-app docs/studio.html
python -m englishscript site/main.english --build-app docs/index.html
```

To pair with a local Pyodide WASM folder instead of CDN:

```bash
python -m englishscript examples/web_studio.english --build-app dist/app.html --pyodide ./pyodide/
python -m http.server -d dist 8000
```

---

## 5. Components, Keyed Lists, and Live Pyodide Async

- **Encapsulated Components (`Inside each <kind>:`):** Define reusable UI components as subkinds of `panel` with private named child controls, local `Keep` bindings, and local `Whenever` handlers. Removing a component automatically cascade-removes its internal parts, keepers, reactions, and in-flight async strands.
- **Declarative Keyed Lists (`Keep a <widget> for each ... [in [reverse] order of <prop>]:`):** Render live collections, lists, or sets inside any `Inside <holder>:` container. Widgets are keyed by item identity, updated in place to preserve component state, sorted in DOM order, and cleaned up on removal.
- **Non-blocking Pyodide Async & Browser `fetch()`:** Single-HTML apps boot via `Program.run_async(...)` wired to `pyodide.http.pyfetch`, enabling live `Meanwhile:` / `Every` timers, `Wait` with `millisecond`/`milliseconds`, debounced & cancellable reactions (`Whenever Query is changed, after 250 milliseconds of stillness, stopping any earlier run:`), pointer coordinates (`pointer x`, `pointer y`) on `panel` and `canvas`, and live `Ask the web` HTTP requests without blocking the UI thread. See `examples/web_async_demo.english`.

