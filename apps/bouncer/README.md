# Personal Focus & Notification Bouncer

A local 4-system EnglishScript application that protects your focus time using:

- **System 0 (Exact Rules):** Immutable `message` & `brief` value records, `verdict` payload tagged unions, `desk` kinds with `starts with` / `also has` / `never` rules, typed `set`s & `map`s, calendar `date` math, qualified chapter aliasing (`Use the formatting chapter as Display.`), lexing & rational math (`letters ... to ... of`, `split by`, `trimmed`, `is a digit`, `is a capital letter`, `numerator`, `denominator`, `greatest common divisor`), catchless `Try:`/`Either way:` audit trails, and JSON serialization.
- **System 1 (TypeSafe Jev):** Batched `Judge` probabilities for urgency, spam/phishing risk, and channel classification (`emergency`, `personal`, `logistics`, `promo`, `spam`).
- **System 2 (OpenAI):** Typed JSON-schema `Ask the model` drafting a concise `brief` value record (`headline`, `response draft`, `suggested delay`) for held notifications.
- **System 3 (Formal Verification — `--prove`):** **25 compile-time proofs + 3 statically proved `never` rules** (`0 fails`, `0 unknown`) guaranteeing:
  - Spam hard stop (`junk risk >= 75%` and non-VIP never delivers)
  - Sleep & deep-work shields (`state != free`, non-VIP, `urgency < 85%` never delivers)
  - Gray-zone emergency safety (`urgency >= 30%` and `junk risk < 75%` never mutes)
  - Exact rational interruption-budget conservation (`interruptions used + 1 <= daily budget`, proving all 3 `never` rules)
  - System 1 bounds (`assess` always returns `urgency` and `junk risk` in `0%–100%`)
  - System 2 model output clamping (`safe delay` always between `5` and `180` minutes)
  - Immutable record redaction integrity (`vip sender` and `minute mark` preserved)
  - Batch conservation loop invariants (`Each time round`, zero dropped notifications)

See **[WRITEUP.md](WRITEUP.md)** for the full architecture write-up, proof breakdown, and deterministic + live TypeSafe Jev / OpenAI edge-case report.

## Quick Start

```powershell
# 1. Verify all 25 System 3 proofs + 3 world rules
.\apps\bouncer\Run.ps1 -Mode Prove

# 2. See System 3 catch a broken weighted-score policy with exact counterexamples
.\apps\bouncer\Run.ps1 -Mode BrokenProof

# 3. Run the 5-message CLI demo live with TypeSafe Jev + OpenAI
.\apps\bouncer\Run.ps1 -Mode Live

# 4. Launch the interactive local web UI at http://127.0.0.1:8771
.\apps\bouncer\Run.ps1 -Mode Serve
```

API keys come from `TYPESAFE_API_KEY` and `OPENAI_API_KEY`, or from a keys file that you name with `-CredentialsFile PATH`. They are kept in the server's memory and are never printed, committed or sent to the browser.

On other systems, check the proofs with `python -m englishscript apps/bouncer/bouncer.english --prove`, and see the refused policy with `python -m englishscript apps/bouncer/broken_policy.english --prove`.
