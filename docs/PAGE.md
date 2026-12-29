# The page library

`Use the page library.` lets an EnglishScript program be a web page. It adds thirty-five kinds of thing (containers, landmarks, text elements, controls, tables, menus, canvases, code listings, a keyboard and a router), plus three choice sets (`format`, `shade` and `theme`). Each thing of one of those kinds **is** an element of the page. The program never touches the page. It makes things and changes them, and the page follows; a person presses and types, and the things change.

`examples/web_almanac.english` is a small one: a menu of years and a table of feasts, set out over three chapters that know nothing about pages. `examples/web_todo.english` is a to-do list written this way, and [the page called "A page"](todo.html) runs it. Its work is divided among four chapters of the book in `examples/tasks`: what is on the page, what a task is, which cards are in sight, and what is remembered.

```text
Use the page library.

There is a heading called Banner whose wording is "A counter".
There is a note called Tally whose wording is "0".
There is a button called Clicker whose label is "One more".

Let the count be 0.

Whenever Clicker becomes pressed:
  Add 1 to the count.
  Set Tally's wording to "{the count}".
```

## What is on a page

Every kind below also accepts the `omitted` adjective, which leaves the element out of the rendered page.

| Kind | What it is | Properties | Adjectives |
|---|---|---|---|
| `panel` | A box that holds other elements, side by side where they fit | `title (text, if any)`, `look (text, if any)`, `anchor (text, if any)`, `pointer x (number, starts 0)`, `pointer y (number, starts 0)`, `panel (panel, if any)` | `hidden`, `pressed` |
| `confidential panel` | A kind of `panel` whose page text is refused in static, hybrid and `--build-web` client builds | inherits `panel` | inherits `panel` |
| `header`, `navigation`, `sidebar`, `article`, `footer` | Landmark subkinds of `panel` (`<header>`, `<nav>`, `<aside>`, `<article>`, `<footer>`) | inherit `panel` | inherit `panel` |
| `dialog` | A modal dialog (subkind of `panel`) | inherits `panel`, `opener (button, if any)` | `opened`, `dismissed`, plus `panel` adjectives |
| `expander` | A collapsible `<details>` box (subkind of `panel`) | inherits `panel`, `summary (text, starts "")` | `opened`, plus `panel` adjectives |
| `heading` | A title (`<h1>`–`<h6>`) | `wording (text, starts as "")`, `level (number, 1 to 6, starts 1)`, `look (text, if any)`, `anchor (text, if any)`, `panel (panel, if any)` | `hidden` |
| `paragraph`, `quote`, `prose`, `badge` | A paragraph (`<p>`), block quote (`<blockquote>`), safe Markdown block (`<div>`), or inline badge (`<span>`) | `wording (text, starts as "")`, `look (text, if any)`, `panel (panel, if any)` | `hidden` |
| `divider` | A horizontal rule (`<hr>`) | `look (text, if any)`, `panel (panel, if any)` | `hidden` |
| `note` | A line of text, read aloud to a reader who cannot see it whenever it changes, unless it is quiet | `wording (text, starts as "")`, `look (text, if any)`, `panel (panel, if any)` | `hidden`, `quiet` |
| `field` | A box to type in | `wording (text, starts as "")`, `hint (text, if any)`, `label (text, if any)`, `format (format, starts plain)`, `look (text, if any)`, `panel (panel, if any)`; `value` is available when a type is expected | `changed`, `entered`, `disabled`, `invalid`, `valid` (worked out from the current wording), `hidden` |
| `editor` | A box for longer text | `wording (text, starts as "")`, `hint (text, if any)`, `label (text, if any)`, `line count (number, starts 4)`, `look (text, if any)`, `panel (panel, if any)`; `value` is available when a type is expected | `changed`, `disabled`, `invalid`, `valid` (worked out from the current wording), `hidden` |
| `button` | Something to press | `label (text)`, `look (text, if any)`, `panel (panel, if any)` | `pressed`, `chosen`, `disabled`, `hidden` |
| `toggle`, `checkbox` | A switch (`role="switch"`) or check box (`<input type="checkbox">`) | `label (text)`, `look (text, if any)`, `panel (panel, if any)` | `checked`, `disabled`, `changed`, `hidden` |
| `slider` | A range control (`<input type="range">`) | `label (text, if any)`, `level (number, starts 0)`, `minimum (number, starts 0)`, `maximum (number, starts 100)`, `step (number, starts 1)`, `look (text, if any)`, `panel (panel, if any)` | `disabled`, `changed`, `hidden` |
| `card` | A line with a tick box, words that can be edited where they stand, a tag, a star, and a cross to dismiss it | `wording (text)`, `tag (text, if any)`, `order (number, if any)`, `look (text, if any)`, `panel (panel, if any)` | `ticked`, `starred`, `reworded`, `dismissed`, `hidden` |
| `gauge` | A bar that shows how far along something is | `level (number, starts at 0)`, `limit (number, starts at 1)`, `look (text, if any)`, `panel (panel, if any)` | `hidden` |
| `canvas` | A four-shade pixel drawing | `width (number)`, `height (number)`, `caption (text, if any)`, `look (text, if any)`, `pointer x (number, starts 0)`, `pointer y (number, starts 0)`, `panel (panel, if any)` | `hidden`, `pressed` |
| `picture` | An image | `source (text)`, `caption (text, if any)`, `look (text, if any)`, `panel (panel, if any)` | `hidden`, `decorative` |
| `link` | Words that lead somewhere else | `wording (text)`, `target (text)`, `look (text, if any)`, `panel (panel, if any)` | `outbound`, `chosen`, `hidden` |
| `table` | Rows of cells | `title (text, if any)`, `look (text, if any)`, `panel (panel, if any)` | `hidden` |
| `row` | One row of a table | `table (table)`, `some words (list of text, empty at first)`, `look (text, if any)` | `leading`, `pressed`, `hidden` |
| `cell` | One cell of a row | `wording (text)`, `row (row)`, `look (text, if any)` | |
| `menu` | A list to choose one of | `hint (text, if any)`, `label (text, if any)`, `look (text, if any)`, `panel (panel, if any)` | `disabled`, `hidden` |
| `option` | One of a menu's choices | `wording (text)`, `menu (menu)`, `look (text, if any)` | `picked` |
| `code` | Lines of program text, numbered, with quoted texts, numbers and keywords picked out | `wording (text, starts as "")`, `keywords (list of text)`, `first line (number, if any)`, `caption (text, if any)`, `look (text, if any)`, `panel (panel, if any)` | `hidden` |
| `keyboard` | Keys and chords a program can hear | `some keys (list of text)`, `some typing keys (list of text)`, `key (text)`, `held (text)` | `pressed`, `released` (momentary) |
| `router` | The page's current hash route | `path (text, starts as "/")` | `changed` (momentary) |

See [the web guide](WEB.md) for palettes, looks, themes, routes, dialogs and live mounting.

These are ordinary kinds. Everything the language does with a kind works on them: `For each ticked card:`, `the number of cards`, `A card is open when it is not ticked.`, `Remove the card.`

**Where an element goes.** Elements appear in the order their things were made. An element whose `panel` is given sits inside that panel, again in the order made. A panel lays its elements out in a row and wraps them; a card always takes a whole line.

**Things inside things.** A panel may be put inside a panel by giving it a `panel` of its own. A row sits in its `table`, a cell in its `row`, and an option in its `menu`, each in the order made. A row or a cell that belongs to nothing is not shown. Two panels put inside each other are both set on the page instead. `Inside <holder>:` puts every thing made in its block inside that holder, setting the matching property (`panel`, `table`, `row` or `menu`). Blocks can nest:

```text
There is a panel called Desk.
Inside Desk:
  There is a field called Entry.
  There is a button called Adder whose label is "Add".
```

This applies to things made directly in the block, including inside conditions and loops. A value or verb that makes things, or a reaction those things cause, is not part of the block. A thing cannot both be put inside this way and have its matching property given in a `whose` clause.

For a one-off link or piece of text, write it directly inside the block. It is made there, with no name to invent and no separate `panel` property to repeat:

```text
There is a navigation called Top Nav.
Inside Top Nav:
  A level 2 heading saying "Menu".
  A link to "/" saying "Home".
  A link to "/help" saying "Help".
  A divider.
```

This short form works inside `Inside <holder>:` for links, headings, paragraphs, notes, quotes, prose, badges, pictures and dividers. A picture must say `captioned "..."` or `decorative`. Add a name with the ordinary `There is ... called ...` form when later rules must refer to that particular element. These sentences compile to ordinary page things; they do not add runtime behavior.

For example, a picture that carries information needs a caption, while a purely decorative mark can be left out of assistive technology:

```text
There is a panel called Content.
Inside Content:
  A picture from "/cart.png" captioned "A shopping cart".
  There is a picture called Flourish whose source is "/flourish.svg".
Now Flourish is decorative.
```

`Remove <thing> and everything inside it.` removes its contents first, working from the innermost things out. It removes things whose holder property points to the thing, and recursively their contents; the whole removal is undone if any part is refused.

**Tables.** A table is built from things, like everything else:

```text
There is a table called Ledger whose title is "Accounts".
There is a row called Head whose table is Ledger.
Now Head is leading.
There is a new cell whose wording is "Name" and whose row is Head.
There is a new cell whose wording is "Balance" and whose row is Head.
```

A `leading` row is the table's heading. Changing a cell's wording changes that cell and nothing else.

A row may instead have `some words`, a list of text, which the page shows as its cells. These cells are not things: they have no `cell` kind and cannot be counted or addressed individually as cells. A row may have words or cell things, but not both. Use words for a whole row that changes together, and cell things when a cell needs to be changed or named on its own.

**Menus.** The option a person chooses becomes `picked`, and the one that was picked before becomes not picked. Until something is picked, the menu shows its hint.

```text
There is a note called Verdict.
There is a menu called Season whose hint is "Which season?".
There is an option called Spring whose wording is "Spring" and whose menu is Season.
There is an option called Autumn whose wording is "Autumn" and whose menu is Season.

Whenever an option becomes picked:
  Set Verdict's wording to "{the option's wording} it is.".
```

**Canvases.** A canvas holds pixels in four shades: `white`, `light gray`, `dark gray`, and `black` (also numbered 0, 1, 2, and 3). Width and height must be whole numbers from 1 to 1024; a rule rejects an invalid size when the canvas is made or changed, and `Try` can catch the problem. Columns and rows start at 0, at the top left. A new canvas is white. Painting, filling, reading a pixel, or synchronizing the page observes its dimensions; if they differ from the dimensions last observed, the pixels are cleared to white. If a dimension changes and changes back before any of those operations, the pixels remain.

```text
There is a canvas called Screen whose width is 160 and whose height is 144.
Fill Screen from 10 by 12 with 5 over 4 as 2.
Paint Screen at 10 by 12 with 3.
Trace Screen from 10 by 12 to 14 at 15 with 1.
Let the corners be a list of 0, 0, 8, 0, 4 and 6.
Shade Screen at 10 by 12 with the corners as 3.
Move the pen to 10 by 12.
Paint Screen at 0 by 0 with black.
Draw the row "·###·" on Screen at 0 by 1.
Say the pixel of Screen at 10 by 12.
```

A fill specifies its left column, top row, width, height, and shade; the whole rectangle must fit inside the canvas. `Fill`, `Paint`, `Trace`, and `Shade` accept a shade by name (`white`, `light gray`, `dark gray`, or `black`) or its legacy number from 0 to 3. A trace draws a one-pixel-wide solid line between two inclusive endpoints using Bresenham's algorithm. Both endpoints must be whole-number coordinates inside the canvas. A shade fills a polygon in one shade, including its contour. Its list contains at least three pairs of whole-number coordinates, alternating columns and rows, relative to the given whole-number origin. Local coordinates may be negative, but every translated vertex must fit inside the canvas. The interior uses the even-odd rule. `Move the pen to <x> by <y>.` sets a drawing origin, initially `0 by 0`, which is added to coordinates in `Fill`, `Paint`, `Trace`, `Shade`, and `Draw the row`. The pixel read by `the pixel of` is always at absolute canvas coordinates. `Draw the row <text> on <canvas> at <x> by <y>.` draws one horizontal row of pixels. Spaces, `.` and `·` leave pixels unchanged; `0` and `w` mean white, `1`, `:`, and `l` mean light gray, `2`, `+`, and `d` mean dark gray, and `3`, `#`, and `b` mean black. The letter forms are case-insensitive, and pixels outside the canvas are clipped. The pixel value can be read before the page is shown. Painting, filling, tracing, and shading are external effects, like remembering, and are not reversed if a later sentence fails. In a browser the canvas is drawn when the page is brought up to date; outside a browser the stand-in retains its pixels. A host running in a worker may call `page.use_remote_canvas(world, callback)` in the `on_world` hook of `run_async`, before the page is first used. The selection belongs to that world. The callback receives the canvas serial, name, width, height, and a row-major `bytes` frame of shade indices whenever a changed canvas is synchronized. This backend supports canvases only; [a whole page in a worker](#in-a-worker) is the other way. A palette can give the shades its own colors, with the names `Lightest shade`, `Light shade`, `Dark shade` and `Darkest shade` for `white`, `light gray`, `dark gray` and `black`. Give them again under `In dark mode:` and the drawing follows the theme. A canvas is an image to a reader who cannot see it, and its `caption` is read out as its name.

**Pictures and links.** A picture's `caption` is read out to a reader who cannot see it, so it should say what the picture shows. An address may lead to the web (`https://...`), to the post (`mailto:...`, for a link), or to somewhere on the same site. Any other kind of address is not used: the picture is left empty, and the link is struck through and leads nowhere. A program cannot make a page run a script by putting one in a text.

**Code.** A code shows its wording as it is, one numbered line per line, starting at its `first line` (1 if it has none). Quoted texts, numbers, and the words and phrases in its `keywords` are each shown in their own style. A keyword is matched whole, in any case, and a phrase of several words matches with any spaces between them. The program chooses the words; the page does the picking out, because a program would take too long to do it for thousands of lines.

**Keyboard.** A `keyboard` hears the browser key names and modifier chords listed in `some keys` (for example `"Escape"`, `"Mod+k"`, `"Ctrl+s"`, `"Alt+1"` or `"Mod+Shift+k"`). It momentarily becomes `pressed` when a matching key goes down and `released` when it comes up. `key` is the most recent matched key or chord, and `held` is the latest key still down, or `""` when none is held. `some typing keys` lists unmodified keys also heard while someone types in a field; listed modifier chords fire even while typing in a field. Other keys and the browser's automatic repeats are ignored. When the browser window loses focus or the page becomes hidden, `held` is cleared. A program can make its own repeats with waits while `held` remains the key it wants.

```text
There is a code called Listing whose wording is "Say ""hello"" 3 times.".
Set Listing's keywords to a list of "say" and "times".
Set Listing's caption to "A greeting".
```

The caption is read out as the code's name. A code can be scrolled and reached with Tab, but not changed by a person.

**The order of cards.** A card may be given an `order`, which is a number. Cards with a lower order come first. Cards with the same order, or with none (which counts as 0), stay in the order they were made. A program says which order each card belongs to, and the page keeps them in place without rebuilding them. (For other repeated widgets, `Keep a <widget> for each ... in [reverse] order of <prop>:` orders them in place.)

```text
For each card:
  If the card is ticked:
    Set the card's order to 2.
  Otherwise if the card is starred:
    Set the card's order to 0.
  Otherwise:
    Set the card's order to 1.
```

Only a card that is out of place is moved. The others are left exactly as they are.

## The binding

The program to the page:

| The program says | The page shows |
|---|---|
| `There is a new card whose wording is "Buy milk".` | A new line |
| `Set Tally's wording to "2 left".` | The note's words change |
| `Now Tally is quiet.` | The note still shows its words, but a screen reader no longer announces each change. Use it for labels that change often, such as a place name beside a game. |
| `Set Entry's wording to "".` | The box is emptied |
| `Now the card is ticked.` | Its box is ticked |
| `Now the card is starred.` | Its star is filled in |
| `Set the card's tag to "home".` | A small label, `#home`, beside its words |
| `Set the card's order to 0.` | It moves to stand before cards of a higher order |
| `Now the card is hidden.` / `Now the card is not hidden.` | It leaves the page, or returns |
| `Now Everything is chosen.` | The button is shown as the one in force |
| `Set Progress's level to 3.` | The bar grows |
| `Remove the card.` | The line is gone |

The page to the program:

| A person | In the program |
|---|---|
| types in a field | the field's `wording` is what they have typed, and the field becomes `changed` |
| presses Enter in a field | the field becomes `entered` |
| presses a button, panel, canvas or table row | it becomes `pressed` (for a panel or canvas, its `pointer x` and `pointer y` are updated to the click position first) |
| flips a toggle, checks a checkbox or moves a slider | `checked` or `level` is updated, and it becomes `changed` |
| ticks or unticks a card's box | the card becomes `ticked`, or becomes not `ticked` |
| presses a card's star | the card becomes `starred`, or becomes not `starred` |
| edits a card's words where they stand, and leaves them | the card's `wording` is the new words, and the card becomes `reworded` |
| presses a card's cross | the card becomes `dismissed` |
| opens or dismisses a dialog | `opened` changes, and dismissing sets `dismissed` |
| chooses an option of a menu | that option becomes `picked`, and the others of its menu become not `picked` |
| changes the browser hash route | the router's `path` updates and it becomes `changed` |
| presses or releases a key or chord the keyboard takes | the keyboard momentarily becomes `pressed` or `released`, with its `key` and `held` updated |

The program answers with `Whenever` (see [the reference](SYNTAX.md)):

```text
Whenever a card becomes dismissed:
  Remove the card.
```

Six of these adjectives are **momentary**: `pressed`, `changed`, `entered`, `reworded`, `dismissed` and `released` last only while the program's answer is being carried out. They do not "become not" afterwards, so a `Whenever ... becomes not pressed:` is never set off by them. If a program says `Now Adder is pressed.` itself, the reaction is set off as if a person had pressed it, and the button stays `pressed` until the next time the page is brought up to date, which is when the program's own sentences end or the next thing a person does has been answered. In an `Example` (section 7.4 of [the reference](SYNTAX.md)) each such sentence is a press of its own, answered before the next sentence, so two `Now Adder is pressed.` are two presses.

For a library adjective that lasts only a moment, a reaction may say `is` instead of `becomes`: `Whenever Keys is pressed:`. The two read the same. You can also answer more than one trigger in one reaction: `Whenever Adder is pressed or Entry is entered:`. A trigger shared by all its alternatives supplies the thing in the reaction, as `Whenever a filter is pressed:` does for every filter.

Your kinds can be kinds of page kinds. `A filter is a kind of button.` makes filters that are buttons on the page and also have their own properties. `A counter is a kind of panel.` makes counters that hold page elements and carry program data of their own.

One `Use` sentence can name libraries and chapters together, with libraries first: `Use the page library and the layout, cards and keeping chapters of the tasks book.` The page library is loaded before those chapters.

A card's words are edited by clicking on them. Enter or leaving the words finishes the edit, and Escape gives it up. The words are kept as one line: spaces at the ends are dropped and runs of spaces become one. Leaving the words as they were is not a rewording.

If an answer runs into a problem, such as a rule that would be broken or a `Fail because`, everything it changed is put back, as after a failed `Try`, and the problem is said. That includes what the person did: a box that was ticked is unticked again, and a letter that was typed is taken back out of its box. The page never shows something the program refused.

After every answer, the library compares the things with the elements and writes only what differs. An element stays the same element for as long as its thing exists, so a box that is being typed in is never rebuilt.

## Accessibility checks

Give a control a `label` for its accessible name. A `hint` is additional guidance and does not replace that name. Fields, editors and menus use their label as an accessible name. A picture's `caption` supplies its alternative text. A decorative picture has no alternative text and is hidden from assistive technology.

These declarations ask the compiler to check the page's creations and looks:

```text
Use the page library.

A palette called Paper has:
  Surface is "#FFFFFF".
Use the palette Paper.

A look called Action Button has:
  Background is "#292D28".
  Text color is "#FFFFFF".

Every look meets WCAG AA contrast.
Every field has a label.
Every picture is captioned or decorative.

There is a field called Book Finder whose label is "Search titles" and whose hint is "Enter part of a title".
There is a picture called Seal whose source is "https://example.com/seal.png" and whose caption is "The library seal".
```

The label requirement covers fields, editors and menus. The picture requirement accepts a caption or the `decorative` mark. Both check that the information is present. They cannot tell whether a label or caption is useful to a person.

The contrast check evaluates declared text and background colors in the active palette, for light and dark modes and the declared base, hovered, focused and chosen states. It applies WCAG AA or AAA thresholds and skips colors it cannot resolve. It is a focused check of declared looks, not a complete accessibility audit.

A look that sets only a text color, or only a background, can be readable in one place and unreadable in another. `--lint` compares it with the page's own colors and gives a warning. When the page runs, each visible element is checked with the colors it inherits from its panels, and a failure is reported as an accessibility warning that names the element. Pictures behind text, filters and outside style sheets are not checked.

With `--strict-a11y`, an accessibility warning from the linter stops the command:

```bash
python -m englishscript app.english --strict-a11y
```

## Domain types in fields

Give a field or editor an existing value type or constrained value type with `expecting`. The same reader and refinement used elsewhere in EnglishScript decide whether its current wording has a value:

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

`Quantity is valid` is worked out from its latest wording. `Quantity's value` reads it again and returns a value of type `(quantity, if any)`. If the text cannot be read or fails the refinement, the result is `nothing`; a button handler must still handle that case, for example with `or else fail`. The property is read-only. Set `wording` to change what the person typed. A page built with `--build-web` refuses both; build with `--build-hybrid` or `--build-app`.

The typed accessor needs `expecting` on a statically named field or editor declaration. An anonymous field or one reached only through an alias does not give the compiler enough information to type `.value`; use `wording` there. A page subtype that already declares its own `value` property cannot also use `expecting`, because the two meanings would conflict. Only readable value types are accepted. Browser input types are hints, not validation: the EnglishScript runtime reparses the text and applies the refinement before a handler receives a value. This checkout has no remote form server. Recheck values at a server boundary before storing or using them there.

`expecting an email` needs no declaration. The page library provides the `email` type, sets the browser's email input and keypad, and accepts an address such as `ada@example.com`. The type can also be used elsewhere, for example `A person has a contact (email, if any).`, or narrowed with `A short email is an email whose length is at most 20.`

`Submit is provably disabled when Quantity's value is nothing.` asks the prover to show that the button cannot be pressed without a value. Inside the handler, `amount` is known to be from 1 to 99. When the program itself writes a field's `wording`, the prover reports "can't tell" for claims about its `value`.

The browser may present a numeric keypad or number input for a numeric type, but this declaration does not set HTML `min` or `max` bounds. Client-side browser checks can be bypassed; the runtime refinement is the value check in this program, and a remote service must repeat its own authoritative validation.

## Responsive looks

Viewport rules and container rules answer different questions. `On a narrow screen:` follows the browser window. A `When its box is under ... pixels:` rule follows the width of the element's containing panel, so a component can adapt when it is placed in a narrow column on a wide page. See the checked example and current limits in [responsive looks](WEB.md#container-queries-and-reduced-motion).

## Hidden and omitted content

`hidden` keeps an element in the page and marks it hidden. Its text remains in the generated HTML. `omitted` leaves the element out of the rendered page. A static build therefore contains neither the omitted element nor its text in the page HTML.

Neither mark protects information. A hidden value can be read from HTML. A browser app also receives its source and imported chapters so it can run them. Static and hybrid site builds refuse text under a `confidential panel` when that text would reach the page HTML. An interactive hybrid build also refuses page text under confidential or omitted elements when it packages the app source. `--build-web` checks confidential and omitted page text before creating its client app. `--build-app` embeds the complete source and does not apply these same refusals. Keep sensitive values on a server. These checks cover page text present at build time. They do not secure arbitrary program values, browser storage or network responses.

## Keeping the page true

A page usually shows things that follow from other things: a count, a label, which lines are in sight. Those need not be set by hand after every change. The language can keep them (section 9.5 of [the reference](SYNTAX.md)):

```text
Keep Tally's wording as "{the number of open cards} still to do".
Keep each card hidden when the showing is "open" and the card is ticked.
Keep each card's order as the standing of the card.
```

After every change, each kept value is worked out again and the page follows. What cannot be kept, because it is something to do and not something to be, goes in `Whenever everything has settled:`, which is carried out once however much changed. The to-do list saves itself there.

## Making several of something

For a repeated layout, define a kind of panel and name the places where each instance supplies its own content.

```text
Use the page library.
A notice is a kind of panel.
A notice has slots body and actions.
Inside each notice:
  Place body here.
  Place actions here.
There is a notice called Reminder.
Inside Reminder:
  Inside body:
    There is a paragraph called Message whose wording is "Your draft is ready.".
  Inside actions:
    There is a button called Review whose label is "Read the draft".
```

The panel declares and places each slot once. Each named instance fills every slot once. Placement and filling belong directly inside the corresponding blocks. A fill cannot wait for a reply. The example lays out a button. Handling a press requires a separate reaction.

When a verb builds the elements, a kind of your own can hold the elements that belong together. `examples/web_counters.english` makes three counters this way:

```text
A counter has a title (text), a count (number), a face (note), a raiser (button) and a lowerer (button).

To build a title (text):
  Let the frame be a new panel whose title is the title.
  Let the dial be a new note whose wording is "0" and whose panel is the frame.
  Let the upper be a new button whose label is "One more" and whose panel is the frame.
  Let the downer be a new button whose label is "One fewer" and whose panel is the frame.
  There is a new counter whose title is the title and whose count is 0 and whose face is the dial and whose raiser is the upper and whose lowerer is the downer.

Whenever a button becomes pressed:
  For each counter whose raiser is the button:
    Add 1 to the counter's count.
```

One answer serves every counter there is or will be, because it finds the counter that the pressed button belongs to. The same arrangement keeps what a program is about apart from how it is shown: the count belongs to the counter, and the note and buttons only show it. A second way of showing the same counters would be a second set of elements pointing at the same things.

## Remembering

```text
Remember <text> under <text>.
Forget <text>.
the memory of <text>
```

`Remember` keeps a text under a key, in the browser's own storage, so that it is there the next time the page is opened. `Forget` removes a stored key. `the memory of` a key is that text, or `nothing` if nothing has been kept under it.

```text
Let the last be the memory of "visits" or else "never".
Remember "once before" under "visits".
```

Nothing that is remembered leaves the browser.

`Remember` is like writing a file: it is not part of the world. If the answer it was said in fails, the world is put back and what was remembered stays remembered. Keep it as the last thing an answer does.

## Without a browser

Run from the command line, there is no page to show. The library keeps a stand-in for one in memory, and when the program ends it sketches the page in text:

```text
$ python -m englishscript examples/web_todo.english

The page, as it stands (there is no browser here to show it):
  # Things to do
  [_(What needs doing? Add a #tag if you like.)_]  [Add]
  <All (3)>  [Still to do (3)]  [Done (0)]  [_(Find)_]
  [ ] * Write a sentence the compiler refuses
  [ ] Read the treatise
  [ ] Tick this one off  #page
  3 of 3 still to do.  |..........|
  [Tick them all]
```

What is remembered there lasts only as long as Python runs. The tests use the stand-in to press, type and tick without a browser: see `tests/test_page.py`.

## Putting a program on a page of your own

The compiler is Python, and it runs in a browser as WebAssembly through Pyodide, as [the machinery](how.html) explains. A page needs three things:

1. An element for the library to build in: `<main id="englishscript-page"></main>`. Without one, the library adds its own at the end of the document.
2. The compiler, loaded into Pyodide. `docs/play/engine.js` does this for the pages of this site.
3. A few lines of Python to compile the program and run it. Once its sentences have been carried out, the page stays alive and answers what people do:

```python
from englishscript import compile_source

compile_source(source).run(out=show_a_line, ask=ask_a_question)
```

The library gives each element a class named after its kind (`es-heading`, `es-field`, `es-button`, `es-card`, `es-note`, `es-gauge`, `es-panel`) and the attributes `data-kind` and `data-name`. A `look` property adds a class made from `look-` and its value in lowercase, with runs of spaces changed to hyphens; `"Tool bar"` gives `look-tool-bar`. The parts of a card have classes of their own (`es-card-box`, `es-card-words`, `es-card-tag`, `es-card-star`, `es-card-cross`), and a card carries `data-ticked` and `data-starred`. It sets no styles of its own: how the page looks is the business of the page's style sheet. `docs/todo.html` is a complete example.

When a thing is removed, its element is given the attribute `data-leaving` and stays for a quarter of a second before it goes, so that a style sheet can show it leave. A reader who has asked for reduced motion gets no such pause.

## In a worker

A game runs its program in a Web Worker, so that drawing and thinking never hold up the page. A worker has no document. The library still builds the whole page there, on its stand-in, and sends what changes to a small host on the page's own thread, which does the same to real elements. Every kind of thing works, and so do `Remember` and `the memory of`.

The worker chooses this in the `on_world` hook of `run_async`, before the page is first used:

```python
page.use_remote_page(world, send, memory)
```

- `send(text)` is given one JSON text each time the page is brought up to date, and only when something differs. It holds a list of patches, each a list that starts with what to do: `["make", id, tag]`, `["set", id, member, value]` (`textContent`, `value`, `checked`, `selected`, `hidden` or `className`), `["attr", id, name, value]`, `["unattr", id, name]`, `["put", parent, id, before]` (`before` is `null` for the end), `["remove", id]`, `["leave", id]` for a thing that was removed, `["frame", id, width, height, pixels]`, `["code", id, first, lines]` and `["keep", key, line]`. Elements are numbered from 1; 0 is the host's own container. A frame's pixels are the same row-major shade bytes `use_remote_canvas` gives, in base64. A code's lines are lists of runs, each `[style, text]`, where the style is `text`, `string`, `number` or `keyword`; the host draws them into the code's body, numbering the lines from `first`.
- `memory` is a dict of what was remembered before, which the host reads from local storage and passes in at the start, so `the memory of` needs no waiting. `Remember` changes the dict and sends a `keep` patch, and the host writes it to local storage.

What a person does comes back as one JSON event, which the worker hands to `page.remote_event(world, text)`: `{"event": "pressed", "id": 7}`, with a `value` for `typed` and `entered` (the words in the field), `ticked` (true or false), `reworded` (the card's words) and `picked` (the option's `value`), and none for `starred` and `dismissed`. It is carried out exactly as a click in a browser is: one event is one sentence, its reactions run, a failure is undone and the page put back, and the momentary adjectives last only while the answer is carried out. The changes are then sent. An event for an element that is no longer on the page is ignored.

The host is `docs/play/page-host.js`, plain JavaScript with no build step:

```js
const host = pageHost.connect(container, worker, { palette, onError });
worker.postMessage({ type: 'start', memory: host.memory() });
```

It listens for `{type: "page", patches}` messages from the worker and posts `{type: "page", event}` back. It gives elements the same classes and `data-kind` and `data-name` as in a browser, marks a leaving element with `data-leaving` for a quarter of a second, and draws a canvas in four shades, white to black unless `palette` gives four `[red, green, blue]` colours of its own. It makes only the tags the library makes, never sets `innerHTML`, and checks every address against the rules for pictures and links again. It draws a code's runs as text in spans of four fixed classes and refuses any other style. `host.stop()` disables its controls and stops listening.

One worker may run more than one page. Each host is then given a `channel`, `pageHost.connect(container, worker, { channel: 'reader' })`; it hears only `{type: "page", channel, patches}` messages with that channel, and adds the channel to the events it posts. A host with no channel hears only messages that have none. The Pokémon page reads its own chapters this way, from `docs/red/reader.english`, beside the game.

An element on the page itself goes at the end of the container, unless the container holds an element whose `data-slot` is the thing's name. Then the element takes the slot's place, and whatever was in the slot until then is a placeholder. The Boulder Badge field lab (`docs/boulder`) is built this way: its screen, the four buttons of its pad and its three lines of status are things in its chapters, and the page around them is plain HTML with slots.

## What it does not do

- There are no audio or video elements.
- A picture cannot be pressed, and a link cannot be answered with `Whenever`: it only leads away (or switches hash routes for `#/...` links).
- Using the library takes thirty-five kind names (`panel`, `row`, `cell`, `table`, `menu`, `link`, `keyboard`, `router` and the rest) and three choice sets (`format`, `shade`, `theme`). A program that uses it cannot give those words another meaning.
- Pointer coordinates (`pointer x`, `pointer y`) on `panel` and `canvas` are recorded on click, not on continuous pointer movement. A keyboard hears only the keys and chords listed for it, subject to the rules above.
- The program's own sentences are carried out before the page is first shown, so a long calculation at the top delays it.
