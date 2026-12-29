# Unified English Web System: Replacing HTML, CSS, and JavaScript

> **Goal:** One strict, natural-English language for markup, styling, layout, and interaction. EnglishScript can build a zero-JavaScript static site, a standalone HTML/CSS/JS app, a prerendered hybrid site, or a single-HTML Pyodide app.

## 1. Design Principles

1. **One language, zero HTML/CSS/JS authored by hand.** Structure, typography, palettes, dark mode, layout, responsive breakpoints, motion, events, hash routing, storage, sandboxing, and compile-time proofs are all written in EnglishScript.
2. **Both declarative and imperative.**
   - Declaratively: `Inside Masthead:`, `A palette called Vellum has:`, `A font called Serif uses "EB Garamond", serif.`, `A look called Primary Button has:`, `Dress each button as Primary Button.`, `There is a button called Go whose label is "Go", dressed as Primary Button.`, `Keep Save disabled when Agree is not checked.`.
   - Imperatively: `Title the page ...`, `Describe the page as ...`, `Load fonts from "..."`, `Use dark mode.`, `Use light mode.`, `Use system mode.`, `Use the palette Vellum.`, `Dress Status as Alert.`, `Layer Highlight onto Card.`, `Strip Highlight from Card.`, `Style Card:`, `Arrange Grid as a grid of 3 columns with a gap of 16 pixels.`, `Go to "/settings".`, `Go back.`, `Open Modal.`, `Close Modal.`, `Focus Entry.`, `Scroll to Preview.`, `Scroll to the top.`, `Scroll to anchor "thesis".`, `Copy the draft to the clipboard.`, `Download the csv as "report.csv".`, `Mount the source into Stage.`, `Whenever ...:`.
3. **Zero new reserved words.** Every new form is either a `page` / `sandbox` library kind/adjective/verb or a contextual sentence form active when `Use the page library.` is declared.
4. **Compile-time safety and zero CSS/JS injection.**
   - Unknown palette colors, unknown fonts, unknown look names, duplicate style properties in one block, unsafe URLs, and invalid CSS values are refused at compile time.
   - `Dress` and `Clear the look of` respect `Keep` ownership.
   - CSS rules compile into deterministic `@layer es-base, es-kind, es-look, es-layer;` buckets independent of declaration order.
   - `prose` elements render safe formatted paragraphs, headings, tables, blockquotes, lists, links, bold, italic, and inline code purely through DOM text nodes, never `innerHTML`.
5. **Four browser build shapes.**
   - `python -m englishscript site.english --build-static dist/` compiles and proves the program and writes prerendered HTML files and `style.css` with no JavaScript (except a small inline theme toggle when a dark palette is declared).
   - `python -m englishscript app.english --build-web dist/ [--ai-proxy URL]` compiles and proves the program and writes standalone `index.html`, `style.css` and `app.js` without Pyodide.
   - `python -m englishscript site/main.english --build-hybrid dist/ [--interactive-routes PATHS] [--pyodide URL_OR_PATH]` writes prerendered HTML files and shared assets. Pyodide is loaded only on routes chosen for live interaction or when a reader starts a live example.
   - `python -m englishscript app.english --build-app app.html [--pyodide URL_OR_PATH]` compiles and proves the program, collects imported chapters, and writes one HTML file with the EnglishScript runtime and source payload embedded.
   - Generated HTML may contain source code or other text rendered into the page. None of the browser builds is a server-side secret boundary.

---

## 2. Markup: Semantic Kinds (Replaces HTML)

### Landmarks and Containers (subkinds of `panel`, all supporting `Inside <holder>:`)
| Kind | HTML element | Extra properties | Extra adjectives |
|---|---|---|---|
| `panel` | `<section>` | `title (text, if any)`, `look`, `anchor (text, if any)`, `pointer x (number)`, `pointer y (number)`, `panel` | `hidden`, `omitted`, `pressed` |
| `confidential panel` | `<section>` | inherits `panel` | inherits `panel` (build checks refuse confidential page text reaching client output) |
| `header` | `<header>` | inherits `panel` | inherits `panel` |
| `navigation` | `<nav>` | inherits `panel` | inherits `panel` |
| `sidebar` | `<aside>` | inherits `panel` | inherits `panel` |
| `article` | `<article>` | inherits `panel` | inherits `panel` |
| `footer` | `<footer>` | inherits `panel` | inherits `panel` |
| `dialog` | `<dialog>` | inherits `panel`, `opener (button, if any)` | `opened`, `dismissed` (momentary) |
| `expander` | `<details>` | `summary (text, starts "")` | `opened` |

### Prose and Visuals
| Kind | HTML element | Properties | Adjectives |
|---|---|---|---|
| `heading` | `<h1>`–`<h6>` | `wording`, `level` (1..6), `look`, `anchor`, `panel` | `hidden`, `omitted` |
| `paragraph` | `<p>` | `wording`, `look`, `panel` | `hidden`, `omitted` |
| `quote` | `<blockquote>` | `wording`, `look`, `panel` | `hidden`, `omitted` |
| `prose` | `<div>` | `wording` (safe formatted Markdown subset), `look`, `panel` | `hidden`, `omitted` |
| `badge` | `<span>` | `wording`, `look`, `panel` | `hidden`, `omitted` |
| `divider` | `<hr>` | `look`, `panel` | `hidden`, `omitted` |
| `note`, `card`, `gauge`, `picture`, `canvas`, `table`, `row`, `cell`, `code` | existing page elements | all extended with `look`; `canvas` also has `pointer x`, `pointer y` | existing + `omitted` on all, `decorative` on `picture`, `pressed` on `row` and `canvas` |

### Controls, Navigation, and Live Mounting
| Kind | HTML element | Key properties & adjectives |
|---|---|---|
| `button` | `<button>` | `label`, `pressed`, `chosen`, `disabled`, `hidden`, `omitted` |
| `link` | `<a>` | `wording`, `target`, `outbound` (`_blank`), `chosen` (auto `aria-current="page"` on matching `#/...` routes), `hidden`, `omitted` |
| `field` | `<input>` | `wording`, `hint`, `label`, `format` (`plain`, `password`, `email`, `search`, `numeric`, `date`, `url`), optional `expecting a <type>` (built-in `email` needs no declaration), typed read-only `value`, `valid` (worked out from the current wording), `entered`, `changed`, `disabled`, `hidden`, `omitted`; legacy `invalid` mark |
| `editor` | `<textarea>` | `wording`, `hint`, `label`, `line count`, optional `expecting a <type>`, typed read-only `value`, `valid` (worked out from the current wording), `changed`, `disabled`, `hidden`, `omitted`; legacy `invalid` mark |
| `toggle` | `<input role="switch">` | `label`, `checked`, `disabled`, `changed`, `hidden`, `omitted` |
| `checkbox` | `<input type="checkbox">` | `label`, `checked`, `disabled`, `changed`, `hidden`, `omitted` |
| `slider` | `<input type="range">` | `label`, `level`, `minimum`, `maximum`, `step`, `disabled`, `changed`, `hidden`, `omitted` |
| `menu` / `option` | `<select>` / `<option>` | `hint`, `label`, `disabled`, `hidden`, `omitted` / `wording`, `picked`, `omitted` |
| `router` | `window.location.hash` | `path` (starts `"/"`), `changed` (momentary), `omitted` |
| `keyboard` | window shortcuts | supports single keys and chords (`"Mod+k"`, `"Ctrl+s"`, `"Escape"`), `omitted` |

### Unnamed elements inside a holder

For one-off content, an `Inside` block lets you say what to make without giving every element a name and a separate holder property:

```text
There is a navigation called Top Nav.
Inside Top Nav:
  A level 2 heading saying "Menu".
  A link to "/" saying "Home".
  A divider.
```

The short declarations compile to ordinary page things and use the surrounding holder. Use `There is ... called ...` when a later rule needs to refer to one element. The supported short forms and picture caption/decorative requirement are listed in [the page library](PAGE.md#what-is-on-a-page).

### Typed fields

Give a named field or editor a domain type with `expecting` to get a typed, read-only `value` and a `valid` check derived from the current text:

```text
Use the page library.
A quantity is a whole number between 1 and 99.
There is a field called Quantity whose label is "Quantity", expecting a quantity.
There is a button called Submit whose label is "Order".
Keep Submit disabled when Quantity is not valid.

Whenever Submit becomes pressed:
  Let amount be Quantity's value or else fail because "Enter a quantity from 1 to 99.".
  Say "Ordered {amount}."
```

The same reader and refinement used by the program check the current text. An invalid value is `nothing`, so the handler must handle that case. `expecting` needs a statically named field or editor; it cannot type an anonymous or alias-only `.value` access. `--build-web` refuses `value` and `valid`; the hybrid and app builds have them. Browser input type is a convenience hint, not a boundary check, and this project has no remote form server. Validate again on any server that receives the value. See [domain types in fields](PAGE.md#domain-types-in-fields) for the limits.

---

## 3. Styling and Layout (Replaces CSS)

### Palettes and Fonts
```text
Load fonts from "https://fonts.googleapis.com/css2?family=EB+Garamond:ital,wght@0,400;0,500&display=swap".

A palette called Vellum has:
  Surface is "#f5eedc".
  Ink is "#2a2118".
  Accent is "#8f1d14".
  Rule is "#b9a98a".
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

### Container queries and reduced motion

`When its box is under N pixels:` makes a look follow the width of its nearest eligible container. The page library marks panels and selected structural containers as inline-size containers. This differs from `On a narrow screen:`, which follows the viewport. A reduced-motion rule lets a look adapt to the reader's system preference:

```text
Use the page library.
A look called Adaptive has:
  Fade in over 1 second.
  When its box is under 400 pixels:
    Padding is 8 pixels.
  When reduced motion is preferred:
    Scaled to 100%.
There is a panel called Shell.
Inside Shell:
  There is a paragraph called Message whose wording is "Ready", dressed as Adaptive.
```

This checked example emits `@container es-self-box (max-width: 400px)` and `@media (prefers-reduced-motion: reduce)` in both static CSS and live page CSS. The current container condition supports only `under N pixels`; it does not offer a general range or height query. Duplicate declarations in one condition and negative widths are rejected. Container styling activates only for the page library's eligible container kinds. `On a narrow screen:` remains a viewport rule (currently 760 pixels).

### Accessibility checks

The page library keeps accessible names separate from hints. Fields, editors and menus can have a `label`. Pictures use a `caption` as alternative text, or can be marked `decorative`.

These declarations check the required properties when the program is compiled:

```text
Use the page library.
A palette called Paper has:
  Surface is "#FFFFFF".
Use the palette Paper.
Every look meets WCAG AA contrast.
Every field has a label.
Every picture is captioned or decorative.
```

The label check covers fields, editors and menus. The picture check verifies that a caption or decorative mark is present. The contrast check evaluates resolvable text and background colors for base, hovered, focused and chosen looks in light and dark modes, using WCAG AA or AAA thresholds. In `--lint`, a look that sets only a text color or only a background is compared with the page's colors. On a running page, each visible element is checked with the colors it inherits from its panels. Unresolvable dynamic colors, pictures behind text, filters and outside style sheets are not checked. These are focused checks of declared looks and accessible text, not a complete accessibility audit. See [the page library](PAGE.md#accessibility-checks) for `--strict-a11y` and its limits.

Supported rule categories include:
- **Layout:** `Row`, `Stack` (which never wraps into columns unless the look also says `Wrapped`), `Grid of <n> columns`, `Grid of <n> pixels and the rest`, `Columns of ...`, `Auto grid of at least <n> pixels`, `Gap is <n> pixels`, `Spanning <n> columns`, `Spanning all columns`, `Items aligned to the center|start|end|stretched`, `Items spaced apart|centered|at the start|at the end`, `Align self to the ...`, `Wrapped`, `Growing`, `Fixed size`, `Pushed to the left|right`, `Centered block`.
- **Positioning & Sizing:** `Full width`, `Full height`, `Full screen height`, `Width is <n> pixels | <p>% | at most <n> pixels [, centered] | at least <n> pixels`, `Height is ...`, `Sticky at the top|bottom`, `Sticky <n> pixels from the top`, `Fixed at the top right`, `Layer is <n>`, `Scrollable [up to <n> pixels]`, `Scroll horizontally`, `Clipped`.
- **Surface & Borders:** `Background is <color>`, `Vellum grain`, `Border is none | double in <color> | dotted in <color> | <n> pixels [solid|double|dotted|dashed] in <color>`, `Top/Bottom/Left/Right border is ...`, `Outline is <n> pixels in <color> [, offset by <n> pixels]`, `Rounded corners are <n> pixels`, `Pill shaped`, `Shadow is none|soft|raised|deep | crisp [of <n> pixels] in <color>`, `Opacity is <p>%`.
- **Typography:** `Font is <Name>`, `Text color is <color>`, `Text size is <n> pixels`, `Fluid text size from <lo> to <hi> pixels`, `Line height is <n>`, `Letter spacing is <n> pixels`, `Text aligned to the left|center|right`, `Bold text`, `Medium text`, `Normal text`, `Italic text`, `Small caps`, `Uppercase text`, `Lowercase text`, `Underlined text`, `No underline`, `Struck through`, `Oldstyle numbers`, `Tabular numbers`, `Drop cap in <color>`, `Balanced text`, `Preformatted`, `Single line`, `Not selectable`.
- **Motion & Interaction:** `Pointer cursor`, `Default cursor`, `Lifted by <n> pixels`, `Scaled to <p>%`, `Smooth transition over <s> seconds`, `Fade in over <s> seconds`, `Slide up over <s> seconds`.

### Imperative Styling, Routes, and Sandbox Execution
- `Dress <thing> as <Look>.`, `Layer <Look> onto <thing>.`, `Strip <Look> from <thing>.`, `Clear the look of <thing>.`
- `Style <thing>:` block with live expressions (`Background is the swatch.`, `Opacity is the strength.`, `Width is the share.`, `Gap is the spacing pixels.`).
- `Arrange <panel> as a grid of <number> columns with a gap of 12 pixels.`
- `the current route` and `the current theme`, plus guarded routes (`At "/admin", when <condition>:`) whose views stay omitted unless a guard holds, and page proofs (`Checkout is provably disabled when ...`, `mounted only when ...`).
- `Use the sandbox library.` provides `the run output of`, `the unproved output of` (faster: it runs without proving first), `the run status of`, `the lint report of`, `the proof report of`, `the explanation of`, `the section outline of`, and `the bundled wording of`. For trying one verb without running its program, it also provides `the triable verbs of`, `the trial inputs of`, `the trial terms of`, `the trial result of` (JSON), `the drafted change of` and `the lengthened program of`; `site/playground.english` uses them for its "Try one verb" panel. `Mount <source> into <panel>.` and `Clear the mount on <panel>.` run and clear live nested EnglishScript apps. A mounted app runs under the sandbox library's refusals and limits and stays inside its panel: see "What the sandbox library isolates" in [SYNTAX.md](SYNTAX.md).

---

## 4. Packaging a Browser Build

**Static site (zero JavaScript, except a small theme toggle if dark mode is declared):**

```bash
python -m englishscript site.english --build-static dist/
```

**Standalone HTML/CSS/JS web app (no Pyodide):**

```bash
python -m englishscript app.english --build-web dist/
python -m englishscript app.english --build-web dist/ --ai-proxy https://api.example/ai
```

Such a page keeps the program's rules as a run does. When a press breaks one, everything that press changed is put back, the page shows the rule's message, and the next press works as usual. The page can't check a rule about the past (`may never increase`, `Once ...`), `No two ... may have the same ...` or a list of distinct items. If a press could break such a rule, the build is refused and names it. `--build-hybrid` and `--build-app` check every rule.

`--build-web` also refuses, by name, what such a page would not carry out: a `Whenever` that something other than a person sets off, `Whenever everything has settled:`, a `Whenever` or `Keep` about the parts in `Inside each ...:`, a forgettable property, and what is worked out: an adjective told by a `when`, a worked-out property, a thing's name, and a field's `value` and `valid`. Use `--build-hybrid` or `--build-app` for those. A press or typed change that fails shows the problem on the page, on every kind of page.

**Single-HTML WebAssembly app (Pyodide):**

```bash
python -m englishscript examples/web_studio.english --build-app docs/studio.html
python -m englishscript site/main.english --build-app docs/index.html
```

A page that uses `Judge` or `Ask the model` needs somebody to answer. There are three ways:

| Command | Who answers |
|---|---|
| `--build-app page.html --model replay:answers.jsonl` | Answers that were recorded earlier. They are packed into the page, so the page asks nobody. A question that was not recorded is a problem that `Try` can catch. |
| `--build-app page.html --ai-proxy https://api.example/ai` | A server of your own. The page sends it each question. |
| `--serve 8000 --model <listener>` | This computer. The page is shown at `http://127.0.0.1:8000`, and the listener named after `--model` answers. Its key stays in the program that serves the page. |

A page never holds a key, so `--build-app` refuses any `--model` other than `replay:`. `--serve` answers only this computer. [The support desk](https://github.com/monstercameron/EnglishScript/tree/main/apps/support) is a page with recorded answers.

To pair with a local Pyodide WASM folder instead of CDN:

```bash
python -m englishscript examples/web_studio.english --build-app dist/app.html --pyodide ./pyodide/
python -m http.server -d dist 8000
```

## 5. Building a prerendered hybrid site

`--build-hybrid` writes one HTML file per route and a shared `style.css`. When a route needs live interaction, the build also includes a shared `es-runtime.zip`, `es-app.json` and `es-hydrate.js`. The initial page is HTML and appears before Pyodide starts. Static routes do not fetch the runtime or source payload. A live example on a static route loads them when its run button is clicked.

Save this small program as `app.english`:

```text
Use the page library.
There is a heading called Title whose wording is "Ready".
There is a button called Run whose label is "Finish".

Whenever Run becomes pressed:
  Set Title's wording to "Finished".
```

Build and serve it:

```bash
python -m englishscript app.english --build-hybrid dist/ --interactive-routes /
python -m http.server -d dist 8000
```

The root route is written to `dist/index.html`. A route such as `/research` is written to `dist/research/index.html`, with its links and stylesheet path adjusted for that folder. `--interactive-routes` takes comma-separated route paths. When supplied, those routes start the live program on arrival. Other routes stay prerendered unless they contain a live example. Without the option, the builder uses visible controls and program features to choose which routes are interactive.

`--pyodide URL_OR_PATH` selects the runtime base used during hydration. A local runtime folder can be selected with `--pyodide ./pyodide/`; serve the output over HTTP so the browser can fetch it.

Use an HTTP server to try the generated site. The runtime and source files are fetched by the browser when hydration begins. An interactive build sends the main source and imported chapter text to the browser. Selecting only some routes does not limit which source files are sent.

`hidden` content remains in prerendered HTML. `omitted` content is left out of that HTML, but an interactive hybrid build also sends the source that created the page. Hybrid builds refuse confidential page text that would reach the client and omitted page text when they package the source. `--build-web` checks confidential and omitted page text before creating its client app. `--build-app` embeds the full source and does not apply the same refusal. The build checks cover page text present at build time. They do not protect arbitrary program values, browser storage or network responses. Keep sensitive information on a server. See [hidden and omitted content](PAGE.md#hidden-and-omitted-content).

---

## 6. Components, Keyed Lists, and Live Pyodide Async

- **Encapsulated Components (`Inside each <kind>:`):** Define reusable UI components as subkinds of `panel` with private named child controls, local `Keep` bindings, and local `Whenever` handlers. Removing a component automatically cascade-removes its internal parts, keepers, reactions, and in-flight async strands.
- **Declarative Keyed Lists (`Keep a <widget> for each ... [in [reverse] order of <prop>]:`):** Render live collections, lists, or sets inside any `Inside <holder>:` container. Widgets are keyed by item identity, updated in place to preserve component state, sorted in DOM order, and cleaned up on removal.
- **Non-blocking Pyodide Async & Browser `fetch()`:** Single-HTML apps boot via `Program.run_async(...)` wired to `pyodide.http.pyfetch`, enabling live `Meanwhile:` / `Every` timers, `Wait` with `millisecond`/`milliseconds`, debounced & cancellable reactions (`Whenever Query is changed, after 250 milliseconds of stillness, stopping any earlier run:`), pointer coordinates (`pointer x`, `pointer y`) on `panel` and `canvas`, and live `Ask the web` HTTP requests without blocking the UI thread. See `examples/web_async_demo.english`.

