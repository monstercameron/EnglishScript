# Multilingual controlled grammars

EnglishScript supports deterministic controlled-grammar front ends for English (`en`) and Spanish (`es`) that parse into one shared typed syntax tree (`englishscript/_languages/ir.py`) and lower to canonical core English with an exact character-level source map back to the authored file.

No language model or heuristic translation is ever used. Any sentence outside the documented controlled grammar is refused at compile time with a message in that language pointing at the original line and column.

## Choosing a language in a file

Start a program with one natural header sentence on the first non-blank, non-comment line:

- **Spanish (`es`)**:
  ```text
  Este programa está escrito en español.
  ```
- **Controlled English (`en`)**:
  ```text
  This program is written in controlled English.
  ```

Files without a language header go straight to the standard EnglishScript compiler unchanged.

When a file begins with `Este programa está escrito en español.`, ordinary commands work directly without extra flags:

```bash
python -m englishscript examples/tienda_es.english
python -m englishscript examples/tienda_es.english --check
python -m englishscript examples/tienda_es.english --prove
python -m englishscript examples/tienda_es.english --test
python -m englishscript examples/tienda_es.english --lint
```

You can also translate between languages or print the canonical form:

```bash
python -m englishscript examples/tienda_es.english --translate-to en
python -m englishscript examples/tienda_es.english --translate-to es
python -m englishscript programa.english --language es --glossary terms.json --translate-to en
```

Every translation compiles the source and checks that re-parsing the output recovers the exact same syntax tree.

## Supported grammar (English and Spanish)

Both front ends share one typed tree, so any valid program in this subset translates back and forth without changing meaning.

### Types

| Meaning | English | Spanish |
|---|---|---|
| Exact number | `number` | `número` |
| Exact money | `money` | `dinero` |
| Text | `text` | `texto` |
| Calendar date | `date` | `fecha` |
| Boolean | `yes or no` (`yes`, `no`) | `sí o no` (`sí`, `no`) |
| List | `list of numbers`, `list of money`, `list of text`, `list of dates`, `list of <plural kind>` | `lista de números`, `lista de dinero`, `lista de texto`, `lista de fechas`, `lista de <plural del tipo>` |
| Declared kind or record | `<kind>`, `<record>` | `<tipo>`, `<registro>` |

### Kinds, records, things, and rules

- **Kind without properties**:
  - EN: `A value is a kind of thing.`
  - ES: `Un valor es un tipo de cosa.`
- **Kind with properties**:
  - EN: `A product has a price (money) and a stock (number).`
  - ES: `Un producto tiene un precio (dinero) y un inventario (número).`
- **Immutable record**:
  - EN: `A box is a record with a label (text) and a price (money).`
  - ES: `Una caja es un registro con una etiqueta (texto) y un precio (dinero).`
- **Named thing**:
  - EN: `There is a product called Alpha whose price is $6.00 and whose stock is 3.`
  - ES: `Hay un producto llamado Alpha cuyo precio es $6.00 y cuyo inventario es 3.`
- **Rules**:
  - EN: `A product's price is never less than $0.00.` / `A product's stock is always at least 0.`
  - ES: `El precio de un producto nunca es menor que $0.00.` / `El inventario de un producto siempre es al menos 0.`

Spanish enforces grammatical gender and number agreement (`un`/`una`/`unos`/`unas`, `el`/`la`/`los`/`las`, `cuyo`/`cuya`/`cuyos`/`cuyas`, `llamado`/`llamada`, singular/plural verbs and comparators) and requires the contractions `del` (`de el`) and `al` (`a el`).

### Variables, fields, and lists

- **Declare variable**: `Let total (money) be $5.00.` / `Sea total (dinero) igual a $5.00.`
- **Update variable**: `Set total to total plus $1.00.` / `Fije total a total más $1.00.`
- **Update field**: `Set Alpha's price to Alpha's price plus $1.00.` / `Fije el precio de Alpha al precio de Alpha más $1.00.`
- **List literal and empty list**:
  - EN: `a list of $2.00, $3.00 and $5.00`, `an empty list of numbers`
  - ES: `una lista de $2.00, $3.00 y $5.00`, `una lista vacía de números`
- **List queries**:
  - EN: `the number of items in L`, `the total of L`, `the first of L or else D`, `the last of L or else D`, `item N of L or else D`, `L joined with ", "`, `X is in L`, `X is not in L`
  - ES: `la cantidad de elementos en L`, `el total de L`, `el primero de L o si no D`, `el último de L o si no D`, `el elemento N de L o si no D`, `L unido con ", "`, `X está en L`, `X no está en L`
- **List updates**:
  - EN: `Add X to L.`, `Remove X from L.`, `Set item N of L to X.`
  - ES: `Agregue X a L.`, `Quite X de L.`, `Fije el elemento N de L a X.`

### Control flow, loops, and `Try`

- **Conditionals**:
  - EN: `If <cond>:` / `Otherwise:`
  - ES: `Si <cond>:` / `Si no:`
- **Loops** (each accepts optional `Each time round, <cond>.` / `En cada ronda, <cond>.`):
  - EN: `Repeat <n> times:`, `While <cond>:`, `For each <kind>:`, `For each <item> in <list>:`
  - ES: `Repita <n> veces:`, `Mientras <cond>:`, `Para cada <tipo>:`, `Para cada <elemento> en <lista>:`
- **Early exit**:
  - EN: `Stop.`, `Stop repeating.`, `Skip this round.`
  - ES: `Deténgase.`, `Deje de repetir.`, `Salte esta ronda.`
- **Recovery and failure**:
  - EN: `Try:` / `If that fails:` / optional `Either way:`, `the problem`, `Fail because <text>.`
  - ES: `Intente:` / `Si eso falla:` / optional `De cualquier manera:`, `el problema`, `Falle porque <texto>.`

### Verbs and worked-out values with promises

- **Verbs**:
  - EN: `To raise an item (product) with an adjustment (money):`
  - ES: `Para subir un articulo (producto) con un ajuste (dinero):`
  - Supported verb promises:
    - `This verb never fails.` / `Este verbo nunca falla.`
    - `This verb produces no external effects.` / `Este verbo no produce efectos externos.`
    - `This verb changes nothing.` / `Este verbo no cambia nada.`
    - `This verb works only when <cond>.` / `Este verbo solo funciona cuando <cond>.`
    - `On success, <cond>.` / `Al tener éxito, <cond>.`
    - `By the end, <cond>.` / `Al final, <cond>.` (supports `<target> as it was` / `<target> como era antes`)
- **Worked-out values**:
  - EN: `To work out the net (money) of a price (money) with a discount (money):`
  - ES: `Para calcular el neto (dinero) de un precio (dinero) con una rebaja (dinero):`
  - Supported value promises:
    - `This value works only when <cond>.` / `Este valor solo funciona cuando <cond>.`
    - `By the end, <cond>.` / `Al final, <cond>.` (supports `the answer` / `la respuesta`)
  - Return statement: `The answer is <expr>.` / `La respuesta es <expr>.`

### Output with fill-ins, proofs, and examples

- **Output**: `Say "Neto: {savings}".` / `Diga "Neto: {ahorro}".`
  Literal braces in quoted text are written `{{` and `}}`.
- **Compile-time proof**: `In every case, <cond>.` / `En todos los casos, <cond>.`
- **Runnable example**: `For example, <cond>.` / `Por ejemplo, <cond>.`

## Diagnostics and source mapping

When the core compiler, linter, prover, or runtime reports a problem on a Spanish program:

1. The character-level source map translates the line, column, and width back to the original Spanish source line.
2. Common error keys and messages are rendered in plain Spanish from the diagnostic table in `englishscript/_languages/diagnostics.py`.
3. Less common messages that are not in the Spanish table remain honestly in English rather than being guessed or machine-translated, still pointing at the original Spanish line and column.

## Glossaries

When translating between English and Spanish with different identifier names (for example `product` <-> `producto`), supply a JSON glossary mapping canonical names to per-language spellings and Spanish grammatical gender (`"m"` or `"f"`) and optional number (`"s"` or `"p"`) or `"plural"`:

```json
{
  "product": {"en": "product", "es": "producto", "gender": "m"},
  "price": {"en": "price", "es": "precio", "gender": "m"},
  "label": {"en": "label", "es": "etiqueta", "gender": "f"}
}
```

A glossary renames concepts only; it never alters grammar or semantics.

## Scope and boundaries (issue #95)

What is implemented today:

- Modular language front ends in `englishscript/_languages/` (`en`, `es`) parsing strictly into one shared typed syntax tree.
- Exact source-mapped lowering into canonical core English so Spanish programs compile, prove, lint, test, and run through the one existing core compiler, prover, and runtime.
- Bidirectional pretty-printing and formatting (`render`, `translate_source`, `format_source`, LSP formatting).
- Localized Spanish parser errors and Spanish diagnostic table for common core errors, with exact Spanish line and column pointers.

What remains open from issue #95:

- Splitting the 29,000-line `englishscript/compiler.py` itself into a decoupled `frontend/en/` + language-agnostic `core/` (the current architecture hooks into `compiler.prepare_source` via source-mapped canonical English lowering instead of rewriting `compiler.py`).
- Full coverage of every advanced EnglishScript feature (adjectives, reactions/`Whenever`, chapters/libraries, pages/CSS, AI `Ask`/`Judge`, continuous dynamics, concurrency/strands, tensors). Sentences outside the controlled subset are refused cleanly without guessing.
- Additional human languages beyond English and Spanish.
