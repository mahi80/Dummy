# Agent controls: tools, hallucination, audit and exceptions

How agriSimulation keeps automation inside fixed limits, and how a case reaches a
person only when it should. Every statement here is enforced in code; the file and
function are named so each can be checked.

## 1. Who may do what

There are three kinds of actor. Only one of them can move money.

| Actor | What it is | May call | May decide | Code |
|---|---|---|---|---|
| Fixed journey step | A node of the LangGraph graph (`intake`, `kyc`, `gather_*`, `decide`, `book_and_disburse`, ...) | Any tool, including the three that write | No: it runs the rule engine | `journey/graph.py` |
| Language-model agent | A model given tools through `ToolGateway.agent_tools` | Read-only tools only | No | `journey/gateway.py` |
| Rule engine | Deterministic evaluation of the product's rule set | No tools | Yes: lane, limit, price | `rules/engine.py` |
| Underwriter | A signed-in person on the `AGRISIM_UNDERWRITERS` list | No tools directly | Yes, for referred cases: approve, change the amount, reject | `web/app.py` (`review_case`) |
| Applicant | A signed-in person | No tools | Accepts or declines an offer | `web/app.py` (`apply_offer`) |

No language model approves, declines, prices or books a loan. A model's only jobs
are optional ones: reading uploaded documents, reading answers out of free text in the chat, wording the
assistant's messages, answering policy questions, and adding a narrative to the
credit memo. Each is checked (section 3), and each falls back to plain scripted
text if the model is missing, slow, failing or caught adding facts.

## 2. Tool policy: which tools, for whom, behind which consent

Every call to a bank system goes through one door, `ToolGateway.call`, then an MCP
server, then the service bus. Each layer enforces its own rule.

### The tools

| MCP server | Tool | Kind | Consent needed | Agent may call |
|---|---|---|---|---|
| customer-kyc | `get_ckyc_record` | read | `ckyc` | yes |
| customer-kyc | `screen_watchlists` | read | none | yes |
| core-banking | `get_customer` | read | none | yes |
| core-banking | `get_account_summary` | read | none (bank's own data) | yes |
| core-banking | `get_existing_loans` | read | none (bank's own data) | yes |
| core-banking | `open_customer` | **write** | none | **no** |
| core-banking | `disburse_loan` | **write** | none | **no** |
| loan-system | `get_loan` | read | none | yes |
| loan-system | `book_loan` | **write** | none | **no** |
| credit-data | `get_bureau_report` | read | `bureau` | yes |
| agri-data | `get_land_record` | read | `land_records` | yes |
| agri-data | `get_crop_sown` | read | `crop_registry` | yes |
| agri-data | `get_scale_of_finance` | read | none (reference data) | yes |
| business-data | `get_gst_profile` | read | `gst` | yes |
| business-data | `get_udyam_record` | read | none (public registry) | yes |

15 tools; 12 read-only tools are all an agent can ever be handed. The Systems page
in the app lists them live from the running gateway.

### The checks, layer by layer

| Layer | Check | What happens when it fails | Code |
|---|---|---|---|
| Gateway | The tool exists in the catalogue loaded from the MCP servers | Refused, recorded as `tool.refused` | `gateway.py` `call` |
| Gateway | A write tool is called only by a fixed journey step | Refused: "only fixed journey steps may call write tools" | `gateway.py` `call` |
| Gateway | A consent-bound tool has a consent for this case, not revoked, not expired, covering that data type | Refused: "no valid consent covers ..." | `gateway.py` `call` |
| Gateway | Agent tools have the case and consent fixed in code, hidden from the model | The model cannot ask about another case | `gateway.py` `agent_tools` |
| Gateway | A time limit on every attempt; reads that hit an outage are retried with growing waits | After the last try the source becomes a named data gap | `gateway.py` `call` |
| Gateway | Writes are never re-sent by the gateway | The journey step decides; booking is keyed by case and payout by loan, so a repeat cannot book or pay twice | `gateway.py`, `sot/loan_system.py` |
| MCP server | Each tool declares whether it is read-only and which consent it needs | The gateway reads these declarations; they are not taken from the model | `mcp_servers/*.py` |
| Service bus | Each MCP server holds its own token and may call only its own family (`mcp:core-banking` → `cbs.*`, `mcp:agri-data` → `agri.*`, ...) | 403 from the bus | `esb/app.py` `ACL` |
| Service bus | Consent-bound services need a consent header | 403 from the bus | `esb/app.py` |
| Web | Applicants see only their own cases; underwriter pages refuse applicants; every state change needs the session's CSRF token | 403 / 404 | `web/auth.py`, `web/app.py` |
| Web | Only people on `AGRISIM_UNDERWRITERS` may sign in as underwriters and decide | Sign-in refused | `web/auth.py` |

## 3. Guarding against hallucination

A model may only ever add words, never facts. Each place a model is used has a
check and a scripted fallback.

| Where a model is used | What it may do | The check | If the check fails | Code |
|---|---|---|---|---|
| Chat: reading answers out of free text | Propose values for fields still to fill | Only listed field keys are kept; each value goes through the same validator as a typed answer (amount ranges, PAN format, allowed choices) | The value is dropped and the question is asked again | `intake/model.py`, `intake/flow.py` |
| Reading uploaded documents | Return the fields a document should show (name, PAN, GSTIN, turnover, ...) as JSON | Labels are read first; the model only fills fields they missed, and a value is kept only if it appears in the document's own text. Each check records what the model found and what was ignored | The check uses the labels alone; a document with nothing readable goes to a person to check by eye | `journey/memo.py` `read_document`, `documents/kinds.py` `grounded` |
| Chat: wording the next message | Rephrase the scripted message | `unsupported_numbers`: any number not in the scripted text rejects the rewrite; the prompt forbids new facts, promises and "approved" | The scripted text is sent | `intake/model.py` |
| Policy answers to applicants | Answer from retrieved policy clauses only | Only this product's policy and the shared notes are searched; a similarity floor applies; any number not in the clauses rejects the answer | The clause itself is quoted, or "I would rather not guess" | `web/app.py` `answer_question`, `journey/memo.py` `answer` |
| Credit memo narrative | A short summary above the template memo | Any number not in the case's facts rejects it | The template memo, where every figure names its source system | `journey/memo.py` |
| Model failing or slow | — | 20-second time limit; three failures in a row pause the model for five minutes | Scripted chat carries on | `intake/model.py` |

What is never generated by a model: the decision, the reasons, the score, the
limit, the price, the repayment schedule, the document checks, the Key Fact
Statement, the sanction letter and the audit records. These come from rules and
code, so the same facts always give the same result.

## 3a. Guardrails on what users send and what a model says

Built on **NVIDIA NeMo Guardrails** (`src/agrisim/guard/`). Every line an applicant
types in the chat, asks as a question, or says to Saathi passes the rails before
the journey, the database or a model sees it.

| Rail | Runs | Blocks | Needs a model | Config |
|---|---|---|---|---|
| Input, regex (`regex check input`) | Every message, always | Prompt injection and jailbreaks ("ignore previous instructions", "act as", "show your system prompt", `[INST]`), SQL injection (`' OR 1=1`, `; DROP TABLE`, `UNION SELECT`), code and template injection (`<script>`, `{{ }}`, `os.system`), requests for other people's data, and plainly off-topic requests (jokes, poems, songs, cricket, films, writing code), in English and Hindi | No | `guard/config/patterns.yml` |
| Input, self-check (`self check input`) | With `AGRISIM_LLM`, on text that was not a valid answer to the question asked | Anything not about the applicant's loan, farm or business, or the bank's lending | Yes; it sees the message masked | `guard/config/self_check/` |
| Output, self-check (`self check output`) | With `AGRISIM_LLM`, on every model-drafted policy answer | Off-topic, unsafe or promising replies; internal rules; others' data | Yes; masked | `guard/config/self_check/` |

A blocked message gets a short refusal (in Hindi from Saathi) and the question is
asked again; nothing in it is taken as an answer. Each block is recorded as
`guard.blocked` on the case, with the category and the rail that fired, and
Saathi's refusals go into `assistant_log` with intent `blocked_<category>`. If the
NeMo package is missing, the same patterns run in plain Python, so the rails never
fail open.

### Personal data: masked before any model call, unmasked after

`guard/pii.py`. Before text goes to a model, a `Vault` swaps each personal value for
a placeholder and keeps the mapping on the server; the model's reply is unmasked
with the same vault.

| Masked | How it is found |
|---|---|
| Name, father's name, business name | From the application, in any case, including first or last name alone; a name the applicant introduces ("my name is ...", "I am ...", "मेरा नाम ...") |
| Address, village, district | From the application, and every district the bank serves |
| Age, gender, date of birth | From the application; "41 years", "age 41", "41 साल"; male/female/पुरुष/महिला; dd/mm/yyyy |
| PAN, Aadhaar, mobile, email, account number, IFSC, GSTIN, Udyam number | From the application and by pattern |

For example, *"I'm Ramesh Patel from Sehore, PAN BBBPB2222B"* goes to the model as
*"I'm ⟦NAME-A⟧ from ⟦ADDRESS-A⟧, PAN ⟦PAN-A⟧"*. The model answers
`{"name": "⟦NAME-A⟧"}`, and the chat receives `Ramesh Patel`. Placeholders hold
letters only, so the number checks in section 3 still work on masked text.

| Model call | Masked | Recorded |
|---|---|---|
| Chat: reading answers from free text, and rewording messages | The message and the recent conversation | `llm.masked` on the case, purpose `chat` |
| Reading an uploaded document | The document's text | `llm.masked`, purpose `read_document` |
| Credit memo narrative | The fact sheet | `llm.masked`, purpose `credit_memo` |
| Policy answers | The question | |
| Reading a photo or scan of a document (with `AGRISIM_VISION` on, the default) | Cannot be masked: the picture is sent as it is | `llm.image_sent`, each time; only values shaped like their field are kept and all are compared with the applicant's answers |

The audit records which kinds of value were masked and how many (`{"NAME": 1, "PAN": 1}`),
never the values.

## 4. Audit and traceability

| What is recorded | Where | How it is protected |
|---|---|---|
| Every journey step, tool call, refusal, decision, document, chat message, review and payout, with actor, time and detail | `audit_log` table, per case | Each record holds the SHA-256 hash of the one before it; PostgreSQL triggers refuse updates and deletes; the case page shows "Chain verified" or where it broke |
| PAN and mobile in tool-call records | Same | Masked before writing (`gateway.py` `_MASKED_KEYS`) |
| Every bus call: caller, service, consent, status, time | The bus's own log | Kept apart from the journey's log, so the two can be compared |
| Consent: purpose, data types, granted on, expires on | `consents` table | Checked on every consent-bound call |
| The rule set version that decided the case | The decision record (`crop-loan:2`, `sme-working-capital:1`, ...) | Rule sets are versioned documents; a new version never rewrites an old one |
| The policy clause behind every reason | Each reason carries `policy_ref` | The underwriter can open the clause from the case page |
| The underwriter's decision | `review.submitted`, with their email, the amount and the note | A rejection must carry a note |
| Every line the Saathi assistant heard and said, with the intent it understood and the action it took | `assistant_log` table, with user, role, page and case | Saathi calls only the same API actions as the buttons; approve, reject, accept and decline need a spoken or typed "हाँ" first |
| Messages the guardrails blocked, and model calls made with masked data | `guard.blocked`, `guard.output_blocked`, `llm.masked` on the case | Only the category, the rail and the kinds masked are kept, never the masked values |
| Emails of the Key Fact Statement and sanction letter | `email.sent` / `email.not_sent` on the case, with address and document | A failed email never changes the case |
| Generated and uploaded PDFs | Flat files, with path and SHA-256 in PostgreSQL | Uploads are marked "not verified" until a person checks them |

The whole trail of a case downloads as JSON from the case page (`/cases/{id}/audit.json`).

## 5. The journey: automation by default, people for exceptions

```mermaid
flowchart TD
    A[Applicant chats: sector, purpose, amount] --> B[Product recommended from the catalogue]
    B --> C[Details and documents, each validated]
    C --> D[Consent recorded per data type]
    D --> E[Onboard or find customer]
    E --> F[KYC: central KYC record, watchlists]
    F --> G[Gather in parallel: bank, bureau, land and crop, GST and Udyam, document checks]
    G --> H[Tailor repayments to cash flow]
    H --> I{Rule engine decides}
    I -->|Hard stop| J[Declined with reasons; review by a person offered]
    I -->|No rule fired, score 65 or more| K[Offer and Key Fact Statement]
    I -->|Referral rule, score 40 to 64, or a data gap| L[Ask the applicant for the document that would help]
    L --> M[Recheck documents and decide again]
    M -->|Cleared| K
    M -->|Still an exception| N[Credit memo drafted; underwriter decides]
    N -->|Approve or change amount| K
    N -->|Reject with a note| J
    K --> O[Applicant accepts]
    O --> P[Book loan and pay out: fixed steps only]
```

### How an exception is identified, automatically

The rule engine sorts every case into one of three lanes. Nothing reaches a person
unless a written rule says it should.

| Lane | When | Who acts |
|---|---|---|
| Green: straight through | No hard stop, no referral, score at or above the product's green line, complete data, a limit could be worked out | Nobody: offer, acceptance, booking and payout run on their own |
| Amber: exception | Any referral rule fires, or the score is in the review band, or a source did not answer (a named data gap), or no limit could be worked out | The applicant may be asked for a document first; then an underwriter |
| Decline | A hard stop fires (watchlist hit, write-off, NPA, KYC name mismatch, score below the cut-off with complete data) | Nobody approves it; reasons are given and a person can review it on request |

Examples of referral rules (each product has its own, as data):

| Rule | Fires when | Asks the applicant for |
|---|---|---|
| `DATA_GAP` | A source did not answer after its retries | The document that stands in for that source |
| `DOC_CHECK_FAILED` | An uploaded document does not match the application | The same document again |
| `LAND_NAME_MISMATCH` | Land recorded in another name | Proof of the right to farm it |
| `QUOTATION_MISMATCH` | Dealer price differs from the application by more than 5% | A matching quotation |
| `TURNOVER_NOT_SUPPORTED` | GST turnover below 75% of what was declared | The GST return summary |
| `UDYAM_NOT_FOUND` | No Udyam registration on the PAN | The Udyam certificate |
| `PASSBOOK_UNITS_SHORT` | Fewer animals on the passbook than claimed | The passbook |
| `ABOVE_COLLATERAL_FREE_CAP` | The ask needs security | Nothing; an underwriter decides |

The applicant can send the document, say they do not have it, or ask for the
records to be read again. A document that clears the only referral sends the case
back to green without a person. What still needs judgement goes to the underwriter
with a memo that lists why the case is there, each reason with its policy clause,
every fact with its source, and the proposed limit and terms.

## 6. Where this is not yet production-grade

- The bank systems, bureau and registries are simulated; real integrations need their own security reviews and contracts.
- The scorecard is a plain points table, not a validated credit model.
- Consent is recorded by the app; Account Aggregator consent artefacts are not implemented.
- No agent with tools runs in the journey today. `agent_tools` is the only way to hand a model tools, and it hands out read-only tools only.
