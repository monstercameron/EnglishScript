# Multilingual controlled grammars

EnglishScript supports deterministic controlled-grammar front ends for English (`en`) and Spanish (`es`) that parse into one shared typed syntax tree (`englishscript/_languages/ir.py`) and lower to canonical core English with an exact character-level source map back to the authored file.

No language model or heuristic translation is ever used. Any sentence outside the documented controlled grammar is refused at compile time with a message, heading, and rule explanation in that language pointing at the original line and column.

## Choosing a language in a file

Start a program or chapter with one natural header sentence on the first non-blank, non-comment line:

- **Spanish (`es`)**:
  ```text
  Este programa está escrito en español.
  ```
  (or `Este capítulo está escrito en español.` for a chapter file)
- **Controlled English (`en`)**:
  ```text
  This program is written in controlled English.
  ```
  (or `This chapter is written in controlled English.` for a chapter file)

Files without a language header go straight to the standard EnglishScript compiler unchanged.

When a file begins with the Spanish header, ordinary commands work directly without extra flags:

```bash
python -m englishscript examples/tienda_es.english
python -m englishscript examples/tienda_es.english --check
python -m englishscript examples/tienda_es.english --prove
python -m englishscript examples/tienda_es.english --test
python -m englishscript examples/tienda_es.english --lint
python -m englishscript examples/gremio_es.english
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
| Set | `set of numbers`, `set of money`, `set of text`, `set of dates`, `set of <plural kind>` | `conjunto de números`, `conjunto de dinero`, `conjunto de texto`, `conjunto de fechas`, `conjunto de <plural del tipo>` |
| Map | `map from <K> to <V>` | `mapa de <K> a <V>` |
| Declared kind or record | `<kind>`, `<record>` | `<tipo>`, `<registro>` |

### Kinds, records, adjectives, things, and rules

- **Kind without properties**: `A value is a kind of thing.` / `Un valor es un tipo de cosa.`
- **Kind with properties**: `A knight has a courage (number) and a purse (money).` / `Un caballero tiene un valor (número) y un bolso (dinero).`
- **Immutable record**: `A box is a record with a label (text) and a price (money).` / `Una caja es un registro con una etiqueta (texto) y un precio (dinero).`
- **Stored adjective**: `A knight can be brave.` / `Un caballero puede ser valiente.`
- **Worked-out adjective**: `A knight is seasoned when its courage is greater than 5.` / `Un caballero es veterano cuando su valor es mayor que 5.`
- **Changing a stored adjective**: `Now Ana is brave.` / `Ahora Ana es valiente.`, `Now Ana is not brave.` / `Ahora Ana no es valiente.`
- **Testing an adjective**: `Ana is brave`, `Ana is not brave` / `Ana es valiente`, `Ana no es valiente`
- **Counting and looping with adjectives**:
  - EN: `the number of brave knights`, `For each brave knight:`
  - ES: `la cantidad de caballeros valientes`, `Para cada caballero valiente:`
- **Named thing**: `There is a knight called Ana whose courage is 8 and whose purse is $20.00.` / `Hay un caballero llamado Ana cuyo valor es 8 y cuyo bolso es $20.00.`
- **Rules**:
  - EN: `A product's price is never less than $0.00.` / `A product's stock is never less than 0.`
  - ES: `El precio de un producto nunca es menor que $0.00.` / `El inventario de un producto siempre es al menos 0.`

Spanish enforces grammatical gender and number agreement (`un`/`una`/`unos`/`unas`, `el`/`la`/`los`/`las`, `cuyo`/`cuya`/`cuyos`/`cuyas`, `llamado`/`llamada`, singular/plural verbs and comparators) and requires the contractions `del` (`de el`) and `al` (`a el`). Division accepts both `entre` and `dividido por` in Spanish (`divided by` in English).

### Variables, lists, sets, and maps

- **Variables and fields**:
  - `Let total (money) be $5.00.` / `Sea total (dinero) igual a $5.00.`
  - `Set total to total plus $1.00.` / `Fije total a total más $1.00.`
  - `Set Alpha's price to Alpha's price plus $1.00.` / `Fije el precio de Alpha al precio de Alpha más $1.00.`
- **Lists**:
  - Literals: `a list of $2.00, $3.00 and $5.00` / `una lista de $2.00, $3.00 y $5.00`; `an empty list of numbers` / `una lista vacía de números`
  - Queries: `the number of items in L` / `la cantidad de elementos en L`, `the total of L` / `el total de L`, `the first of L or else D` / `el primero de L o si no D`, `the last of L or else D` / `el último de L o si no D`, `item N of L or else D` / `el elemento N de L o si no D`, `L joined with ", "` / `L unido con ", "`, `X is [not] in L` / `X [no] está en L`
  - Updates: `Add X to L.` / `Agregue X a L.`, `Remove X from L.` / `Quite X de L.`, `Set item N of L to X.` / `Fije el elemento N de L a X.`
- **Sets**:
  - Literals: `a set of "go", "js" and "go"` / `un conjunto de "go", "js" y "go"`; `an empty set of numbers` / `un conjunto vacío de números`
  - Operations: `Add X to S.` / `Agregue X a S.`, `Remove X from S.` / `Quite X de S.`, `the number of items in S` / `la cantidad de elementos en S`, `X is [not] in S` / `X [no] está en S`, `For each x in S:` / `Para cada x en S:`
- **Maps**:
  - Empty map: `an empty map from text to number` / `un mapa vacío de texto a número`
  - Operations:
    - EN: `Set the entry for K in M to V.`, `Remove the entry for K from M.`, `the entry for K in M or else D`, `the number of entries in M`, `K is [not] in M`, `the keys of M`, `the values of M`
    - ES: `Fije la entrada para K en M a V.`, `Quite la entrada para K de M.`, `la entrada para K en M o si no D`, `la cantidad de entradas en M`, `K [no] está en M`, `las claves de M`, `los valores de M`

### Control flow, loops, reactions, and `Try`

- **Conditionals**: `If <cond>:` / `Otherwise:` — `Si <cond>:` / `Si no:`
- **Loops** (with optional `Each time round, <cond>.` / `En cada ronda, <cond>.`):
  - `Repeat <n> times:` / `Repita <n> veces:` (`Repeat 1 time:` / `Repita 1 vez:`)
  - `While <cond>:` / `Mientras <cond>:`
  - `For each [<adj>] <kind>:` / `Para cada <tipo> [<adj>]:`
  - `For each <item> in <collection>:` / `Para cada <elemento> en <colección>:`
- **Early exit**: `Stop.` / `Deténgase.`, `Stop repeating.` / `Deje de repetir.`, `Skip this round.` / `Salte esta ronda.`
- **Reactions (`Whenever` / `Cuando`)**:
  - EN: `Whenever a <kind> becomes [not] <adj>:`, `Whenever <Name> becomes [not] <adj>:`, `Whenever a <kind>'s <prop> changes:`, `Whenever <Name>'s <prop> changes:`
  - ES: `Cuando un <tipo> se vuelve <adj>:`, `Cuando un <tipo> deja de ser <adj>:`, `Cuando <Nombre> se vuelve <adj>:`, `Cuando <Nombre> deja de ser <adj>:`, `Cuando el <prop> de un <tipo> cambia:`, `Cuando el <prop> de <Nombre> cambia:`
- **Recovery and failure**:
  - EN: `Try:` / `If that fails:` / optional `Either way:`, `the problem`, `Fail because <text>.`
  - ES: `Intente:` / `Si eso falla:` / optional `De cualquier manera:`, `el problema`, `Falle porque <texto>.`

### Verbs, worked-out values, and chapters

- **Verbs**: `To raise an item (product) with an adjustment (money):` / `Para subir un articulo (producto) con un ajuste (dinero):`
  - Promises: `This verb never fails.` / `Este verbo nunca falla.`, `This verb produces no external effects.` / `Este verbo no produce efectos externos.`, `This verb changes nothing.` / `Este verbo no cambia nada.`, `This verb works only when <cond>.` / `Este verbo solo funciona cuando <cond>.`, `On success, <cond>.` / `Al tener éxito, <cond>.`, `By the end, <cond>.` / `Al final, <cond>.` (supports `<target> as it was` / `<target> como era antes`).
- **Worked-out values**: `To work out the net (money) of a price (money) with a discount (money):` / `Para calcular el neto (dinero) de un precio (dinero) con una rebaja (dinero):`
  - Promises: `This value works only when <cond>.` / `Este valor solo funciona cuando <cond>.`, `By the end, <cond>.` / `Al final, <cond>.` (supports `the answer` / `la respuesta`).
  - Return: `The answer is <expr>.` / `La respuesta es <expr>.`
- **Chapters**:
  - EN: `This chapter shares only knight, brave and reward.`, `This chapter shares nothing.`, `Use the knights chapter.`, `Use the knights chapter of the guild book.`
  - ES: `Este capítulo comparte solo caballero, valiente y premiar.`, `Este capítulo no comparte nada.`, `Use el capítulo caballeros.`, `Use el capítulo caballeros del libro gremio.`

### Output with fill-ins, proofs, and examples

- **Output**: `Say <expression>.` / `Diga <expresión>.` (a closing quote may end the sentence on its own line; fill-ins use `{...}` and literal braces use `{{` / `}}`).
- **Compile-time proof**: `In every case, <cond>.` / `En todos los casos, <cond>.`
- **Runnable example**: `For example, <cond>.` / `Por ejemplo, <cond>.`
- **Named example**, which runs only with `--test`: `Example "<name>":` / `Ejemplo "<nombre>":`
  - A value: `Expect X [not] to be Y.` / `Espere que X [no] sea Y.` (`sean` after a plural)
  - What was said: `Expect what is said [not] to be <text>.`, `Expect what is said [not] to contain <text>.` / `Espere que lo dicho [no] sea <texto>.`, `Espere que lo dicho [no] contenga <texto>.`
  - A failure of the sentence above it: `Expect that to fail [because <text>].` / `Espere que eso falle [porque <texto>].`

## Spanish diagnostics and source mapping

When a Spanish program fails parsing, compilation, linting, proving, or execution:

1. The character-level source map points at the exact original Spanish line, column, and width.
2. Problem headings (`Gramática`, `Vocabulario`, `Puntuación`, `Diseño`, `Tipos de valor`, `Promesas`, `En ejecución`, etc.), fixed phrases (`línea`, `La regla: ... (Ver sección ...)`, `Por ejemplo:`, `¿Quiso decir`, `En realidad,`, `Escriba:`, linter tallies), and every reachable rule text from `englishscript.lexer.RULES` are rendered in plain Spanish.
3. Unlisted core compiler messages remain honestly in English rather than being guessed or machine-translated, still pointing at the original Spanish line and column.

## Glossaries

When translating between English and Spanish with different identifier names (for example `knight` <-> `caballero`), supply a JSON glossary mapping canonical names to per-language spellings and Spanish grammatical gender (`"m"` or `"f"`) and optional `"number"` (`"s"` or `"p"`) or `"plural"`.

## Scope and boundaries (issue #95)

What is implemented today:

- Modular language front ends in `englishscript/_languages/` (`en`, `es`) parsing strictly into one shared typed syntax tree.
- Exact source-mapped lowering into canonical core English so Spanish programs compile, prove, lint, test, format, and run through the one existing core compiler, prover, and runtime. The native build doesn't take Spanish programs yet, because the program it builds can't write its messages in Spanish. It says so and stops.
- Full Spanish error rendering (headings, fixed words, rule texts, and common diagnostics) with exact Spanish line and column pointers.
- Support for kinds, records, adjectives (stored and worked out), `Whenever`/`Cuando` reactions, things, variables, booleans, lists, sets, maps, `If`/`Otherwise`, `Repeat`, `While`, `For each`, verbs and worked-out values with promises, rules, `Try`/`Fail`, `Say` with fill-ins, examples, and chapters.

What remains open from issue #95:

- Splitting `englishscript/compiler.py` itself into a decoupled `frontend/en/` and language-agnostic `core/`.
- Coverage of remaining specialized EnglishScript features (libraries, web pages/CSS, `Ask`/`Judge`, continuous dynamics, concurrency/strands, tensors, tagged unions, fact tables, chapter aliases).
- Additional human languages beyond English and Spanish.
