FizzBuzz counts from 1 to 100, saying “Fizz” for a multiple of three, “Buzz” for a multiple of five, “FizzBuzz” for both, and otherwise the number. It is small enough to show whole, and it needs a loop, a choice and a little arithmetic, which is where English-like languages differ most.

Each sample was written for this page from its language's own documentation, and is marked with how far it was checked: **run**, when it was run and printed FizzBuzz exactly (3 of them); **checked**, when every construct was checked against the documentation but nothing here could run it; **partly checked**; or **not a program**, for a specification, or for a request that hands the arithmetic to a model. Some of these languages cannot do it at all, and their cards say why. [The opposition](opposition.html) tells each one's story.

| Language | Year | Lines | Computes it itself | How far checked |
| --- | --- | --- | --- | --- |
| EnglishScript | 2026 | 12 | yes | Run, here, on every build |
| [FLOW-MATIC](#flow-matic-1955) | 1955 | 25 | no | Partly checked |
| [COBOL](#cobol-1960) | 1960 | 21 | yes | Checked |
| [SQL](#sql-1974) | 1974 | 13 | yes | Run |
| [Natural](#natural-1979) | 1979 | 21 | yes | Checked |
| [HyperTalk](#hypertalk-1987) | 1987 | 11 | yes | Checked |
| [Lingo](#lingo-1989) | 1989 | 9 | yes | Partly checked |
| [AppleScript](#applescript-1993) | 1993 | 13 | yes | Checked |
| [Inform 7](#inform-7-2006) | 2006 | 13 | yes | Checked |
| [Osmosian Plain English](#osmosian-plain-english-2006) | 2006 | 12 | yes | Partly checked |
| [Attempto Controlled English](#attempto-controlled-english-1996) | 1996 | 6 | no | Not a program |
| [PENG](#peng-2002) | 2002 | 1 | no | Partly checked |
| [SBVR Structured English](#sbvr-structured-english-2008) | 2008 | 5 | no | Not a program |
| [Gherkin](#gherkin-2008) | 2008 | 19 | no | Not a program |
| [Quorum](#quorum-2011) | 2011 | 13 | yes | Checked |
| [Hedy](#hedy-2020) | 2020 | 18 | yes | Run |
| [Jac](#jac-2024) | 2024 | 13 | yes | Run |
| [Jac with by llm](#jac-with-by-llm-2024) | 2024 | 10 | no | Not a program |
| [DSPy](#dspy-2023) | 2023 | 11 | no | Not a program |
| [BAML](#baml-2023) | 2023 | 16 | no | Not a program |
| [TypeChat](#typechat-2023) | 2023 | 21 | no | Not a program |
| [Marsha](#marsha-2023) | 2023 | 1 | no | Not a program |
| [SudoLang](#sudolang-2023) | 2023 | 6 | no | Not a program |
| [LMQL](#lmql-2022) | 2022 | 7 | no | Not a program |
| [Jev](#jev-2026) | 2026 | 19 | no | Not a program |
| [Instructor](#instructor-2023) | 2023 | 16 | no | Not a program |
| [Marvin](#marvin-2023) | 2023 | 8 | no | Not a program |
| [Outlines](#outlines-2023) | 2023 | 16 | no | Not a program |
| [Guidance](#guidance-2023) | 2023 | 12 | no | Not a program |
| [NaturalJava](#naturaljava-2000) | 2000 | 12 | no | Partly checked |
| [Metafor](#metafor-2005) | 2005 | 1 | no | Partly checked |
| [Pegasus](#pegasus-2006) | 2006 | 1 | no | Partly checked |

## EnglishScript

Kept beside the others as you scroll. The output under it is what the compiler said when this page was built, and “Run it” runs it again in your browser.

```englishscript-run
# FizzBuzz, from 1 to 100.

Let the count be 1.

Repeat 100 times:
  If the count is divisible by 15:
    Say "FizzBuzz"
  Otherwise if the count is divisible by 3:
    Say "Fizz"
  Otherwise if the count is divisible by 5:
    Say "Buzz"
  Otherwise:
    Say the count.
  Add 1 to the count.

For example, the count is 101.
```

```output
1
2
Fizz
4
Buzz
Fizz
7
8
Fizz
Buzz
11
Fizz
13
14
FizzBuzz
16
17
Fizz
19
Buzz
Fizz
22
23
Fizz
Buzz
26
Fizz
28
29
FizzBuzz
31
32
Fizz
34
Buzz
Fizz
37
38
Fizz
Buzz
41
Fizz
43
44
FizzBuzz
46
47
Fizz
49
Buzz
Fizz
52
53
Fizz
Buzz
56
Fizz
58
59
FizzBuzz
61
62
Fizz
64
Buzz
Fizz
67
68
Fizz
Buzz
71
Fizz
73
74
FizzBuzz
76
77
Fizz
79
Buzz
Fizz
82
83
Fizz
Buzz
86
Fizz
88
89
FizzBuzz
91
92
Fizz
94
Buzz
Fizz
97
98
Fizz
Buzz
```

## FLOW-MATIC `1955`

`English-like languages` `Partly checked` `25 lines`

```text
(0) INPUT WORDS FILE-A ; OUTPUT LISTING FILE-B ; HSP B .
(1) X-1 SET NUMBER (W) , COUNT-3 (W) AND COUNT-5 (W) TO ZERO .
(2) X-1 ADD ONE TO NUMBER (W) , COUNT-3 (W) AND COUNT-5 (W) .
(3) TEST COUNT-3 (W) AGAINST 3 ; IF EQUAL GO TO OPERATION 10 ;
    OTHERWISE GO TO OPERATION 4 .
(4) TEST COUNT-5 (W) AGAINST 5 ; IF EQUAL GO TO OPERATION 7 ;
    OTHERWISE GO TO OPERATION 5 .
(5) MOVE NUMBER (W) TO LINE (B) .
(6) JUMP TO OPERATION 16 .
(7) X-1 SET COUNT-5 (W) TO ZERO .
(8) MOVE BUZZ (A) TO LINE (B) .
(9) JUMP TO OPERATION 16 .
(10) X-1 SET COUNT-3 (W) TO ZERO .
(11) TEST COUNT-5 (W) AGAINST 5 ; IF EQUAL GO TO OPERATION 14 ;
    OTHERWISE GO TO OPERATION 12 .
(12) MOVE FIZZ (A) TO LINE (B) .
(13) JUMP TO OPERATION 16 .
(14) X-1 SET COUNT-5 (W) TO ZERO .
(15) MOVE FIZZBUZZ (A) TO LINE (B) .
(16) WRITE-ITEM B .
(17) TEST NUMBER (W) AGAINST 100 ; IF EQUAL GO TO OPERATION 18 ;
    OTHERWISE GO TO OPERATION 2 .
(18) READ-ITEM A ; IF END OF DATA GO TO OPERATION 19 .
(19) CLOSE-OUT FILES B .
(20) STOP . (END)
```

The 1958 manual lists no verb for arithmetic: adding or multiplying was done in X-1 sections of hand-written UNIVAC machine code, as the manual's own sample problem does, so the counting here is done that way and only the comparisons, moves and jumps are FLOW-MATIC. The words come from a one-item input file, and numbers would print with leading zeros.

Does not compute it by itself. Every FLOW-MATIC operation (INPUT, TEST, MOVE, JUMP, WRITE-ITEM, READ-ITEM, CLOSE-OUT, STOP, and the X-1 entry form) checked against the 1958 UNIVAC manual U1518. Not confirmed: the UNIVAC machine code inside the X-1 sections (not written), the data designs, and how a numeric test value is written for a short field. The flow of operations was traced in Python.

[bitsavers.org](http://www.bitsavers.org/pdf/univac/flow-matic/U1518_FLOW-MATIC_Programming_System_1958.pdf) [en.wikipedia.org](https://en.wikipedia.org/wiki/FLOW-MATIC)

## COBOL `1960`

`English-like languages` `Checked` `21 lines`

```text
       IDENTIFICATION DIVISION.
       PROGRAM-ID. FIZZBUZZ.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  N        PIC 999.
       01  N-SHOWN  PIC ZZ9.
       PROCEDURE DIVISION.
           PERFORM VARYING N FROM 1 BY 1 UNTIL N > 100
               EVALUATE TRUE
                   WHEN FUNCTION MOD(N, 15) = 0
                       DISPLAY "FizzBuzz"
                   WHEN FUNCTION MOD(N, 3) = 0
                       DISPLAY "Fizz"
                   WHEN FUNCTION MOD(N, 5) = 0
                       DISPLAY "Buzz"
                   WHEN OTHER
                       MOVE N TO N-SHOWN
                       DISPLAY FUNCTION TRIM(N-SHOWN)
               END-EVALUATE
           END-PERFORM
           STOP RUN.
```

The number is moved into an edited picture, ZZ9, which blanks leading zeros, and TRIM removes the blanks before it is shown. Code starts in column 8, as fixed format requires.

Computes it by itself. Fixed format, GnuCOBOL-compatible. PERFORM VARYING, EVALUATE TRUE, FUNCTION MOD, FUNCTION TRIM, DISPLAY and the PIC ZZ9 edited item checked against the GnuCOBOL Programmer's Guide. No COBOL compiler was available to run it.

[gnucobol.sourceforge.io](https://gnucobol.sourceforge.io/HTML/gnucobpg.html)

## SQL `1974`

`English-like languages` `Run` `13 lines`

```text
WITH RECURSIVE numbers(n) AS (
    SELECT 1
    UNION ALL
    SELECT n + 1 FROM numbers WHERE n < 100
)
SELECT CASE
           WHEN n % 15 = 0 THEN 'FizzBuzz'
           WHEN n % 3 = 0 THEN 'Fizz'
           WHEN n % 5 = 0 THEN 'Buzz'
           ELSE CAST(n AS TEXT)
       END AS result
FROM numbers
ORDER BY n;
```

Written in SQLite's dialect: a recursive common table expression makes the numbers 1 to 100, and CASE picks the word. The % operator works in SQLite, PostgreSQL and MySQL; standard SQL spells it MOD(n, 15).

Computes it by itself. Run with sqlite3 3.49.1 (Python's sqlite3); output matched FizzBuzz exactly.

```text
1
2
Fizz
4
Buzz
…
98
Fizz
Buzz
```

[sqlite.org](https://www.sqlite.org/lang_with.html) [sqlite.org](https://www.sqlite.org/lang_expr.html)

## Natural `1979`

`English-like languages` `Checked` `21 lines`

```text
DEFINE DATA LOCAL
1 #N  (I2)
1 #Q  (I2)
1 #R3 (I2)
1 #R5 (I2)
END-DEFINE
*
FOR #N 1 TO 100
  DIVIDE 3 INTO #N GIVING #Q REMAINDER #R3
  DIVIDE 5 INTO #N GIVING #Q REMAINDER #R5
  DECIDE FOR FIRST CONDITION
    WHEN #R3 = 0 AND #R5 = 0
      WRITE NOTITLE 'FizzBuzz'
    WHEN #R3 = 0
      WRITE 'Fizz'
    WHEN #R5 = 0
      WRITE 'Buzz'
    WHEN NONE
      WRITE #N
  END-DECIDE
END-FOR
*
END
```

Natural has a DIVIDE statement that gives a remainder, so each number is divided twice before a DECIDE chooses the word. NOTITLE, written once, stops Natural adding its usual page title to the whole report, and numbers are written right-aligned in their field, as in any Natural report.

Computes it by itself. Structured mode. DEFINE DATA, FOR, DIVIDE ... GIVING ... REMAINDER, DECIDE FOR FIRST CONDITION and WRITE NOTITLE checked against the Natural 8.2.7 statements reference (read from the Internet Archive's copies; the live pages now return 404). The WRITE page says that if NOTITLE is used it applies to all DISPLAY, PRINT and WRITE statements within the same object that write to the same report, and its FOR and DIVIDE examples put NOTITLE on one WRITE only. Not run.

[documentation.softwareag.com](https://documentation.softwareag.com/natural/nat827mf/sm/divide.htm) [documentation.softwareag.com](https://documentation.softwareag.com/natural/nat827mf/sm/decidefo.htm) [documentation.softwareag.com](https://documentation.softwareag.com/natural/nat827mf/sm/for.htm) [documentation.softwareag.com](https://documentation.softwareag.com/natural/nat827mf/sm/write.htm)

## HyperTalk `1987`

`English-like languages` `Checked` `11 lines`

```text
on mouseUp
  put empty into fizzBuzz
  repeat with n = 1 to 100
    put empty into thisLine
    if n mod 3 is 0 then put "Fizz" after thisLine
    if n mod 5 is 0 then put "Buzz" after thisLine
    if thisLine is empty then put n into thisLine
    put thisLine & return after fizzBuzz
  end repeat
  put fizzBuzz into card field "Output"
end mouseUp
```

HyperTalk has no console, so the script runs when a button is clicked and puts the lines into a field on the card. Each line is built by putting words after it, which reads close to English.

Computes it by itself. on mouseUp, repeat with, mod, one-line if ... then, put ... into/after, empty, & return and card field checked against Goodman's HyperTalk Bible (1989) and Apple's HyperTalk Beginner's Guide (1989). No HyperCard to run it.

[vintageapple.org](https://www.vintageapple.org/macprogramming/pdf/HyperTalk_Bible_1989.pdf) [vintageapple.org](https://www.vintageapple.org/macbooks/pdf/HyperTalk_Beginners_Guide_An_Introduction_to_Scripting_1989.pdf)

## Lingo `1989`

`English-like languages` `Partly checked` `9 lines`

```text
on fizzBuzz
  repeat with n = 1 to 100
    set theLine to EMPTY
    if n mod 3 = 0 then put "Fizz" after theLine
    if n mod 5 = 0 then put "Buzz" after theLine
    if theLine = EMPTY then put n into theLine
    put theLine
  end repeat
end
```

This is the older verbose syntax, inherited from HyperTalk, that later Director versions kept beside dot syntax. A bare put writes to Director's Message window, since Lingo has no other console.

Computes it by itself. Handler form, repeat with, mod, set ... to, EMPTY and put to the Message window confirmed from secondary references. Not confirmed from a primary Director manual: put ... after on a variable (found only in errata notes to the Director 6 Lingo Dictionary) and the exact form the Message window shows. Not run.

[www3.cs.stonybrook.edu](https://www3.cs.stonybrook.edu/~lori/classes/MM/lingo.html) [c3.hu](https://www.c3.hu/docs/lingo/Ldoc_Errors_601.html) [en.wikipedia.org](https://en.wikipedia.org/wiki/Lingo_(programming_language))

## AppleScript `1993`

`English-like languages` `Checked` `13 lines`

```text
set theLines to ""
repeat with n from 1 to 100
    if n mod 15 is 0 then
        set theLines to theLines & "FizzBuzz" & linefeed
    else if n mod 3 is 0 then
        set theLines to theLines & "Fizz" & linefeed
    else if n mod 5 is 0 then
        set theLines to theLines & "Buzz" & linefeed
    else
        set theLines to theLines & n & linefeed
    end if
end repeat
theLines
```

Joining a number onto text turns the number into text, because the text is on the left. The script's last line is its result, which Script Editor and osascript display.

Computes it by itself. repeat with ... from ... to, compound if with else if, mod, is, & with text on the left, and the linefeed constant (AppleScript 2.0 and later) checked against the AppleScript Language Guide. No Mac to run it.

[developer.apple.com](https://developer.apple.com/library/archive/documentation/AppleScript/Conceptual/AppleScriptLangGuide/reference/ASLR_control_statements.html) [developer.apple.com](https://developer.apple.com/library/archive/documentation/AppleScript/Conceptual/AppleScriptLangGuide/reference/ASLR_operators.html) [developer.apple.com](https://developer.apple.com/library/archive/documentation/AppleScript/Conceptual/AppleScriptLangGuide/reference/ASLR_classes.html)

## Inform 7 `2006`

`English-like languages` `Checked` `13 lines`

```text
The Lab is a room.

To play FizzBuzz:
	repeat with N running from 1 to 100:
		if the remainder after dividing N by 15 is 0:
			say "FizzBuzz[line break]";
		otherwise if the remainder after dividing N by 3 is 0:
			say "Fizz[line break]";
		otherwise if the remainder after dividing N by 5 is 0:
			say "Buzz[line break]";
		otherwise:
			say "[N][line break]".

When play begins:
	play FizzBuzz.
```

Inform needs a room before it will compile, so the story has one, and the lines are printed when play begins, before the game's banner. Blocks are indented with tabs, which Inform reads as its indentation.

Computes it by itself. repeat with ... running from ... to, remainder after dividing ... by, if / otherwise if / otherwise, say with [N] and [line break], To phrases and When play begins checked against Writing with Inform and the Basic Inform phrase definitions. Not compiled.

[ganelson.github.io](https://ganelson.github.io/inform/basic_inform/phdf.html) [ganelson.github.io](https://ganelson.github.io/inform-website/book/WI_11_7.html) [ganelson.github.io](https://ganelson.github.io/inform-website/book/WI_11_8.html) [ganelson.github.io](https://ganelson.github.io/inform-website/book/WI_11_11.html)

## Osmosian Plain English `2006`

`English-like languages` `Partly checked` `12 lines`

```text
To run:
  Start up.
  Loop.
  If a counter is past 100, break.
  If the counter is evenly divisible by 15, write "FizzBuzz"; repeat.
  If the counter is evenly divisible by 3, write "Fizz"; repeat.
  If the counter is evenly divisible by 5, write "Buzz"; repeat.
  Convert the counter to a string.
  Write the string.
  Repeat.
  Wait for the escape key.
  Shut down.
```

"If a counter is past 100" both adds one to a new local counter and tests it, so the loop needs no separate counting step. Every conditional fits on one line, as the language requires.

Computes it by itself. To run:, Start up., Loop. / Repeat. / break, If a counter is past ..., is evenly divisible by, one-line conditionals with semicolons, Convert ... to a string and Write checked against the Osmosian instructions. Not in the instructions: Wait for the escape key, which is taken from the language's published Hello World. Not run (the compiler is Windows-only and was not installed).

[osmosian.com](http://www.osmosian.com/instructions.pdf) [rosettacode.org](https://rosettacode.org/wiki/Category:Plain_English)

## Attempto Controlled English `1996`

`Controlled English` `Not a program` `6 lines`

```text
If there is a number N and there is a number K and there is an integer M and N = K * M then N is a multiple of K.
If a number N is a multiple of 3 and N is a multiple of 5 then the output of N is "FizzBuzz".
If a number N is a multiple of 3 and N is not a multiple of 5 then the output of N is "Fizz".
If a number N is a multiple of 5 and N is not a multiple of 3 then the output of N is "Buzz".
If a number N is not a multiple of 3 and N is not a multiple of 5 then the output of N is N.
If there is an integer N and N >= 1 and N =< 100 then a program prints the output of N.
```

ACE has + - * / but no remainder, so "multiple" is defined with a multiplication. These sentences state the rules as logic; they do not run, and they say nothing about the order in which the lines appear.

Does not compute it by itself. Variables in apposition, if ... then, is not, of-phrases, strings, integers, arithmetic with * and boolean formulas such as N =< 100 checked against the ACE construction rules. Not parsed with APE, which was not available locally; the content words (multiple, output, program, prints) rely on APE's lexicon.

[web.archive.org](https://web.archive.org/web/2024/http://attempto.ifi.uzh.ch/site/docs/ace_constructionrules.html) [en.wikipedia.org](https://en.wikipedia.org/wiki/Attempto_Controlled_English)

## PENG `2002`

`Controlled English` `Partly checked` `1 lines`

```text
No sample is given. PENG's published papers show conditionals, universal quantifiers, negation and comparatives over user-defined words, but no arithmetic, no remainder and no output, so a FizzBuzz written in PENG would be invented rather than checked.
```

There is too little published about PENG's grammar to write FizzBuzz in it faithfully. Its editor offers only the words that may come next, so the sentences a writer can type depend on a lexicon that is not published.

Does not compute it by itself. Schwitter's PENG papers (2002, 2003, 2006) and the PENG Light paper (2009) were read. None shows numbers used as values, arithmetic, a remainder or any output.

[aclanthology.org](https://aclanthology.org/2003.eamt-1.17.pdf) [aclanthology.org](https://aclanthology.org/www.mt-archive.info/CLAW-2006-Schwitter.pdf) [aclanthology.org](https://aclanthology.org/U09-1011.pdf)

## SBVR Structured English `2008`

`Controlled English` `Not a program` `5 lines`

```text
It is obligatory that each integer that is greater than 0 and that is less than 101 is printed.
It is obligatory that each integer that is a multiple of 3 and that is a multiple of 5 is printed as 'FizzBuzz'.
It is obligatory that each integer that is a multiple of 3 and that is not a multiple of 5 is printed as 'Fizz'.
It is obligatory that each integer that is a multiple of 5 and that is not a multiple of 3 is printed as 'Buzz'.
It is obligatory that each integer that is not a multiple of 3 and that is not a multiple of 5 is printed as the numeral of the integer.
```

These are business rules: each says what must be true, not how to make it so, and nothing here runs. In the specification, terms, verbs, names and keywords are told apart by font and colour, which plain text loses, and rules cannot say what order the lines come in.

Does not compute it by itself. The rule form (It is obligatory that each ... that ...), the keywords each, that, and, not, and the quoted names checked against the OMG SBVR 1.5 specification. The verbs (is greater than, is a multiple of, is printed as) would have to be defined in the business vocabulary.

[omg.org](https://www.omg.org/spec/SBVR/1.5/PDF)

## Gherkin `2008`

`Controlled English` `Not a program` `19 lines`

```text
Feature: FizzBuzz
  Each number from 1 to 100 is said as itself,
  except that multiples of 3 are said as "Fizz",
  multiples of 5 as "Buzz", and multiples of both as "FizzBuzz".

  Scenario Outline: Saying a number
    When I say the number <number>
    Then I hear "<words>"

    Examples:
      | number | words    |
      | 1      | 1        |
      | 2      | 2        |
      | 3      | Fizz     |
      | 5      | Buzz     |
      | 6      | Fizz     |
      | 10     | Buzz     |
      | 15     | FizzBuzz |
      | 98     | 98       |
      | 99     | Fizz     |
      | 100    | Buzz     |
```

The feature file states examples of the behaviour; to run it, a programmer must write a step definition for each of the two step patterns, in a language such as Java, JavaScript or Ruby, plus the FizzBuzz code they call. It checks the ten numbers in the table, not all hundred.

Does not compute it by itself. Parsed and compiled into 10 test cases with the official parser, gherkin-official 43.0.0. Not executed: there are no step definitions.

[cucumber.io](https://cucumber.io/docs/gherkin/reference/) [github.com](https://github.com/cucumber/gherkin)

## Quorum `2011`

`For teaching` `Checked` `13 lines`

```text
integer n = 1
repeat while n <= 100
    if n mod 15 = 0
        output "FizzBuzz"
    elseif n mod 3 = 0
        output "Fizz"
    elseif n mod 5 = 0
        output "Buzz"
    else
        output n
    end
    n = n + 1
end
```

Quorum's keywords were chosen by testing them on novices, which is why it says "repeat", "output" and "elseif", and uses one equals sign for comparison.

Computes it by itself. integer declaration, repeat while ... end, if / elseif / else / end, mod, = as comparison and output checked against the Quorum language tutorials. Not run.

[quorumlanguage.com](https://quorumlanguage.com/tutorials/language/repeat.html) [quorumlanguage.com](https://quorumlanguage.com/tutorials/language/if.html) [quorumlanguage.com](https://quorumlanguage.com/tutorials/language/operators.html)

## Hedy `2020`

`For teaching` `Run` `18 lines`

```text
three = 0
five = 0
for i in range(1, 100):
    three = three + 1
    five = five + 1
    if three == 3 and five == 5:
        print('FizzBuzz')
        three = 0
        five = 0
    elif three == 3:
        print('Fizz')
        three = 0
    else:
        if five == 5:
            print('Buzz')
            five = 0
        else:
            print(i)
```

Hedy's level 14 grammar has no remainder operator, and its documentation shows none at any level, so the program keeps two counters and resets them. At level 14 an if may have only one elif, so the Buzz case is a nested if.

Computes it by itself. Level 14. Transpiled with Hedy's own transpiler, hedylang 0.0.11 (the version pinned in Hedy's requirements-prod.txt), and run with Hedy's runtime prefix; output matched FizzBuzz exactly. Hedy pauses 0.1 s per loop pass, which was switched off for the run. The level 14 transpiler turns range(1, 100) into Python's range(1, 100 + step, step), so 100 is included.

```text
1
2
Fizz
4
Buzz
…
98
Fizz
Buzz
```

[github.com](https://github.com/hedyorg/hedylang) [pypi.org](https://pypi.org/project/hedylang/) [github.com](https://github.com/hedyorg/hedy/blob/main/grammars-Total/level14.en-Total.lark) [github.com](https://github.com/hedyorg/hedy/blob/main/content/cheatsheets/en.yaml) [github.com](https://github.com/hedyorg/hedy/blob/main/content/adventures/en.yaml) [hedy.org](https://www.hedy.org/for-teachers/manual)

## Jac `2024`

`Languages that ask a model` `Run` `13 lines`

```text
with entry {
    for n in range(1, 101) {
        if n % 15 == 0 {
            print("FizzBuzz");
        } elif n % 3 == 0 {
            print("Fizz");
        } elif n % 5 == 0 {
            print("Buzz");
        } else {
            print(n);
        }
    }
}
```

This sample asks no model: it is plain Jac, a Python superset with braces and semicolons. range(1, 101) stops before 101, as in Python.

Computes it by itself. Run with jaclang 0.16.7; output matched FizzBuzz exactly.

```text
1
2
Fizz
4
Buzz
…
98
Fizz
Buzz
```

[docs.jaseci.org](https://docs.jaseci.org/) [pypi.org](https://pypi.org/project/jaclang/)

## Jac with by llm `2024`

`Languages that ask a model` `Not a program` `10 lines`

```text
import from byllm.lib { Model }

glob llm: Model = Model(model_name="gpt-4o");

def fizzbuzz(number: int) -> str by llm();
sem fizzbuzz = "Say what FizzBuzz says for the number: Fizz for a multiple of 3, Buzz for a multiple of 5, FizzBuzz for a multiple of both, and otherwise the number itself.";
sem fizzbuzz.number = "A whole number from 1 to 100.";

with entry {
    for n in range(1, 101) {
        print(fizzbuzz(n));
    }
}
```

The function has no body: a model is asked, a hundred times, to do arithmetic it may get wrong, and the str return type means a wrong word is accepted without complaint. Jac's stand-in model can make the program testable, but only with answers written down in advance.

Does not compute it by itself. Passes jac check with jaclang 0.16.7 (warnings only, because the byllm plugin could not be installed here). Syntax checked against the by llm reference and jaclang's bundled jac-by-llm guide, which says to describe the function with sem, not a docstring. No model was called.

[docs.jaseci.org](https://docs.jaseci.org/reference/plugins/byllm/) [arxiv.org](https://arxiv.org/abs/2405.08965)

## DSPy `2023`

`Languages that ask a model` `Not a program` `11 lines`

```text
import dspy

dspy.configure(lm=dspy.LM("openai/gpt-4o-mini"))


class FizzBuzz(dspy.Signature):
    """Say what FizzBuzz says for a number: Fizz for a multiple of 3,
    Buzz for a multiple of 5, FizzBuzz for a multiple of both,
    and otherwise the number itself."""

    number: int = dspy.InputField()
    says: str = dspy.OutputField()


fizzbuzz = dspy.Predict(FizzBuzz)

for n in range(1, 101):
    print(fizzbuzz(number=n).says)
```

The signature's docstring and field names become the prompt, and a model fills in says for each number. DSPy could tune the prompt against a metric, but each answer is still the model's guess.

Does not compute it by itself. Signature, InputField, OutputField, Predict and dspy.LM checked against the DSPy signatures guide, and the program run end to end with dspy 3.5.0 and its DummyLM, which returns canned answers, to confirm the API. No real model was called.

[dspy.ai](https://dspy.ai/learn/programming/signatures/) [github.com](https://github.com/stanfordnlp/dspy/blob/main/docs/docs/learn/programming/signatures.md)

## BAML `2023`

`Languages that ask a model` `Not a program` `16 lines`

```text
function FizzBuzz(number: int) -> string {
  client "openai/gpt-4o-mini"
  prompt #"
    In FizzBuzz, a multiple of 3 is said as "Fizz", a multiple of 5 as "Buzz",
    a multiple of both as "FizzBuzz", and any other number as itself.

    What is said for {{ number }}?

    {{ ctx.output_format }}
  "#
}

test FifteenIsFizzBuzz {
  functions [FizzBuzz]
  args {
    number 15
  }
  @@assert({{ this == "FizzBuzz" }})
}
```

The function is a typed prompt; the host program would call it once per number. The test can assert that 15 gives FizzBuzz, but only by asking the model, so it can pass one day and fail the next.

Does not compute it by itself. Passes baml-cli check (baml-cli 0.226.3, the BAML v0 language); a misspelt function name in the test was reported, so the check is real. Test syntax checked against the BAML testing guide. The test was not run, since it calls a live model.

[docs.boundaryml.com](https://docs.boundaryml.com/guide/baml-basics/testing-functions) [docs.boundaryml.com](https://docs.boundaryml.com/guide/introduction/why-baml.md)

## TypeChat `2023`

`Languages that ask a model` `Not a program` `21 lines`

```text
// fizzBuzzSchema.ts
// What FizzBuzz says for each number from 1 to 100, in order.
export interface FizzBuzzResponse {
    lines: (number | "Fizz" | "Buzz" | "FizzBuzz")[];
}

// main.ts
import fs from "fs";
import path from "path";
import { createJsonTranslator, createLanguageModel } from "typechat";
import { createTypeScriptJsonValidator } from "typechat/ts";
import { FizzBuzzResponse } from "./fizzBuzzSchema";

const model = createLanguageModel(process.env);
const schema = fs.readFileSync(path.join(__dirname, "fizzBuzzSchema.ts"), "utf8");
const validator = createTypeScriptJsonValidator<FizzBuzzResponse>(schema, "FizzBuzzResponse");
const translator = createJsonTranslator(model, validator);

async function main() {
    const response = await translator.translate("Play FizzBuzz for the numbers 1 to 100.");
    if (!response.success) {
        console.log(response.message);
        return;
    }
    console.log(response.data.lines.join("\n"));
}

main();
```

The TypeScript compiler checks that each entry is a number or one of the three words, and sends its errors back to the model to repair. It cannot check that the words are in the right places, or that there are a hundred of them.

Does not compute it by itself. createLanguageModel, createJsonTranslator, createTypeScriptJsonValidator from typechat/ts, translate and response.success / data / message checked against TypeChat's README and its sentiment example. Not type-checked or run.

[github.com](https://github.com/microsoft/TypeChat/blob/main/typescript/README.md) [github.com](https://github.com/microsoft/TypeChat/blob/main/typescript/examples/sentiment/src/main.ts)

## Marsha `2023`

`Languages that ask a model` `Not a program` `1 lines`

```text
# func fizzbuzz(integer): string

This function takes a whole number and returns what is said for it in FizzBuzz: 'Fizz' if the number is a multiple of 3, 'Buzz' if it is a multiple of 5, 'FizzBuzz' if it is a multiple of both, and otherwise the number written in digits.

* fizzbuzz(1) = '1'
* fizzbuzz(3) = 'Fizz'
* fizzbuzz(5) = 'Buzz'
* fizzbuzz(15) = 'FizzBuzz'
* fizzbuzz(98) = '98'
* fizzbuzz(0) throws an error
```

Marsha asks a model to write Python from the description and turns the examples into tests that the Python must pass. The answer is then computed by that generated Python, which is only as right as the five examples make it.

Does not compute it by itself. The # func header, integer and string types, the description and the * example lines checked against Marsha's README and its fibonacci and roman_numerals examples. Not compiled, since compiling calls a model.

[github.com](https://github.com/alantech/marsha) [github.com](https://github.com/alantech/marsha/blob/main/examples/general-purpose/fibonacci.mrsh)

## SudoLang `2023`

`Languages that ask a model` `Not a program` `6 lines`

```text
# FizzBuzz

for each n in 1..100 {
  if (n % 15 == 0) log("FizzBuzz")
  else if (n % 3 == 0) log("Fizz")
  else if (n % 5 == 0) log("Buzz")
  else log(n)
}
```

SudoLang looks like code, but its only interpreter is the model reading it, which must keep count and do the arithmetic in its reply. Nothing checks that it printed a hundred lines or got them right.

Does not compute it by itself. for each, the 1..100 range, if / else, % and log() checked against the SudoLang specification. There is nothing to run it with but a model.

[github.com](https://github.com/paralleldrive/sudolang-llm-support/blob/main/sudolang.sudo.md)

## LMQL `2022`

`Languages that ask a model` `Not a program` `7 lines`

```text
argmax
    "In FizzBuzz, multiples of 3 are Fizz, multiples of 5 are Buzz, "
    "multiples of both are FizzBuzz, and other numbers are said as they are.\n"
    for n in range(1, 101):
        "{n}: [WORD]\n" where WORD in set(["Fizz", "Buzz", "FizzBuzz", str(n)])
from
    "openai/gpt-3.5-turbo-instruct"
```

The constraint lets the model write only Fizz, Buzz, FizzBuzz or the number itself on each line, so the shape is guaranteed. Which of the four it picks is still the model's guess.

Does not compute it by itself. argmax, the from clause, a Python for loop in the prompt and inline where ... in set(...) constraints checked against the LMQL constraints documentation. Not confirmed: a constraint set that uses the loop variable, and the model name, which is not from the LMQL docs. Not run.

[lmql.ai](https://lmql.ai/docs/language/constraints.html)

## Jev `2026`

`Languages that ask a model` `Not a program` `19 lines`

```text
from typesafe_sdk import Choice, TypeSafeClient

with TypeSafeClient(model="jev-latest") as client:  # reads TYPESAFE_API_KEY
    for n in range(1, 101):
        response = client.system_one(
            state=str(n),
            questions={
                "word": Choice(
                    instructions="Which word does this number get in FizzBuzz",
                    criteria={
                        "Fizz": "A multiple of 3 but not of 5",
                        "Buzz": "A multiple of 5 but not of 3",
                        "FizzBuzz": "A multiple of both 3 and 5",
                        "number": "A multiple of neither",
                    },
                ),
            },
        )
        word = response.choices["word"].choice
        print(n if word == "number" else word)
```

Jev writes no text and does no arithmetic: it gives a probability to each of four listed answers, so this sends a hundred requests to guess what one line of remainder arithmetic would compute exactly. It is the wrong tool for FizzBuzz, and its documentation says to keep questions simple and do the rest in code.

Does not compute it by itself. TypeSafeClient, system_one, Choice with instructions and criteria, and response.choices[...].choice checked against TypeSafe's quickstart and Choice pages. No request was sent.

[docs.typesafe.ai](https://docs.typesafe.ai/introduction/quickstart.md) [docs.typesafe.ai](https://docs.typesafe.ai/primitives/choice.md)

## Instructor `2023`

`Languages that ask a model` `Not a program` `16 lines`

```text
from typing import Literal

import instructor
from pydantic import BaseModel, Field


class Line(BaseModel):
    number: int
    says: Literal["Fizz", "Buzz", "FizzBuzz"] | int


class FizzBuzz(BaseModel):
    lines: list[Line] = Field(min_length=100, max_length=100)


client = instructor.from_provider("openai/gpt-4o-mini")

result = client.create(
    response_model=FizzBuzz,
    messages=[{"role": "user", "content": "Play FizzBuzz for the numbers 1 to 100."}],
    max_retries=3,
)

for line in result.lines:
    print(line.says)
```

Pydantic checks that there are exactly a hundred lines and that each is a number or one of the three words, and Instructor asks again when it fails. A reply with Fizz in the wrong place passes.

Does not compute it by itself. from_provider and create(response_model=..., messages=..., max_retries=...) checked against the Instructor docs and the signatures in instructor 1.17.0. The Pydantic response model was tested locally: it accepts a correct answer, rejects 99 lines, and accepts a wrong answer. No model was called.

[python.useinstructor.com](https://python.useinstructor.com/) [python.useinstructor.com](https://python.useinstructor.com/concepts/retrying/)

## Marvin `2023`

`Languages that ask a model` `Not a program` `8 lines`

```text
import marvin

lines = marvin.run(
    "Play FizzBuzz for the numbers 1 to 100: Fizz for multiples of 3, "
    "Buzz for multiples of 5, FizzBuzz for multiples of both, "
    "and otherwise the number.",
    result_type=list[str],
)
print("\n".join(lines))
```

Marvin turns the request and the result type into an agent task, and the model writes the hundred lines. The type makes sure a list of strings comes back, not that the strings are right.

Does not compute it by itself. marvin.run with result_type checked against Marvin's README. Marvin could not be installed here (a dependency has no build for this machine), so it was not imported. No model was called.

[github.com](https://github.com/PrefectHQ/marvin) [askmarvin.ai](https://askmarvin.ai/)

## Outlines `2023`

`Languages that ask a model` `Not a program` `16 lines`

```text
from typing import Literal

import outlines
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL_NAME = "microsoft/Phi-4-mini-instruct"
model = outlines.from_transformers(
    AutoModelForCausalLM.from_pretrained(MODEL_NAME, device_map="auto"),
    AutoTokenizer.from_pretrained(MODEL_NAME),
)

for n in range(1, 101):
    answer = model(
        "In FizzBuzz, multiples of 3 are Fizz, multiples of 5 are Buzz, "
        "multiples of both are FizzBuzz, and other numbers are said as they are. "
        f"What is said for {n}?",
        Literal["Fizz", "Buzz", "FizzBuzz", str(n)],
    )
    print(answer)
```

Generation is constrained to the four allowed answers for each number, so the shape is guaranteed. The arithmetic is not: the model may still say Fizz for 5.

Does not compute it by itself. from_transformers and model(prompt, output_type) with a Literal type checked against the Outlines README (version 1 API). A Literal built from str(n) at run time is ordinary Python but is not shown in the docs. Not run.

[github.com](https://github.com/dottxt-ai/outlines)

## Guidance `2023`

`Languages that ask a model` `Not a program` `12 lines`

```text
from guidance import select
from guidance.models import Transformers

lm = Transformers("microsoft/Phi-4-mini-instruct")
lm += (
    "In FizzBuzz, multiples of 3 are Fizz, multiples of 5 are Buzz, "
    "multiples of both are FizzBuzz, and other numbers are said as they are.\n"
)
for n in range(1, 101):
    lm += f"{n}: "
    lm += select(["Fizz", "Buzz", "FizzBuzz", str(n)], name="says")
    lm += "\n"
    print(lm["says"])
```

select forces each line to be one of four strings, so the shape is guaranteed while the model writes. Which string it selects is the model's arithmetic, and is not guaranteed.

Does not compute it by itself. models.Transformers, lm += text, select([...], name=...) and lm[name] checked against the Guidance README. Guidance could not be installed here, so it was not imported. Not run.

[github.com](https://github.com/guidance-ai/guidance)

## NaturalJava `2000`

`English-like languages` `Partly checked` `12 lines`

```text
Create a for loop that iterates from 1 to 100.
Declare a String called word and initialize it to "".
Create an if statement controlled by i mod 3 equals 0.
Assign word plus "Fizz" to word.
Leave this if statement.
Create an if statement controlled by i mod 5 equals 0.
Assign word plus "Buzz" to word.
Leave this if statement.
Create an if statement controlled by word's isEmpty.
Assign word plus i to word.
Leave this if statement.
Call System.out's println and pass it word.
```

NaturalJava builds a Java program from one typed request at a time, each holding a single action, which is why FizzBuzz becomes a dozen commands. The loop variable is assumed to be i, since the paper does not show the Java a for loop becomes.

Does not compute it by itself. The paper shows the wording of the for-loop command, declarations, if statements, "Assign x plus y to z", method calls ("Call ... and pass it ...") and "Leave this loop". It shows no remainder, no printing, no else and no Java for a for loop, so those commands are extrapolated and the Java it would produce is not given.

[web.media.mit.edu](https://web.media.mit.edu/~lieber/IUI/Price/Price.pdf)

## Metafor `2005`

`English-like languages` `Partly checked` `1 lines`

```text
There is a game with a player who counts from 1 to 100. Each time the player reaches a number, the player says it. If the number can be divided by 3 and by 5, the player says "FizzBuzz" instead; otherwise, if it can be divided by 3, the player says "Fizz"; otherwise, if it can be divided by 5, the player says "Buzz".
```

Metafor reads a story and drafts code to be finished by a programmer; its authors say the output may not run. A player who "says" something would become a method call on the player, not a print statement.

Does not compute it by itself. Read the IUI 2005 and CHI 2005 papers. They show stories becoming Python-like scaffolding (classes, methods, if/else from "if ...; otherwise"), and say that people describe sets rather than loops. They show no counted loop, no arithmetic beyond a comparison and no printing, so what Metafor would produce from this story is not given.

[web.media.mit.edu](https://web.media.mit.edu/~lieber/Publications/Metafor-Visualizing-Stories.pdf) [web.media.mit.edu](https://web.media.mit.edu/~lieber/Publications/Programmatic-Semantics.pdf) [media.mit.edu](https://www.media.mit.edu/projects/metafor-programming-by-storytelling/overview/)

## Pegasus `2006`

`English-like languages` `Partly checked` `1 lines`

```text
The paper could not be read for this page, so no sample is given.
```

Pegasus aimed to read free English and generate Java; its site shows one worked example, a matrix printed and tested, but nothing close enough to FizzBuzz to write a faithful sample.

Does not compute it by itself. The Onward! 2006 paper could not be obtained (ACM returned 403; no open copy was found). The project's own site was read; it gives examples, including "which can be divided by 3", but describes most of them as what Pegasus will be able to do.

[dl.acm.org](https://dl.acm.org/doi/10.1145/1176617.1176628) [oopsla.org](https://oopsla.org/2006/submission/onward/pegasus:_first_steps_towards_a_naturalistic_programming_language.html) [pegasus-project.org](http://www.pegasus-project.org/en/Theory___Technique.html)
