# Architecture

agriSimulation is a simulated agri and SME lending platform for an Indian bank. This
page describes how it is put together and why. For how to run it, see
[RUNNING.md](RUNNING.md); for why each tool was chosen, [WHY.md](WHY.md).

## The idea in one paragraph

A loan application travels a **fixed journey**. The journey is a LangGraph graph
whose steps are ordinary code: no language model decides anything. The journey can
touch the bank only through a **tool gateway**, which talks to **MCP servers**,
which talk to an **enterprise service bus**, which fronts the bank's **systems of
truth**. Each layer adds one kind of control and nothing else. People take part in
three places: the applicant sends documents, the underwriter approves or rejects,
and the applicant accepts the offer. Everything that happens is written to an
append-only, hash-chained audit log.


## The Next.js app

People use a Next.js app (`web-next/`: App Router, TypeScript, Tailwind CSS and
shadcn/ui components). It keeps no data and makes no decision. Each page is a
client component that reads the console's JSON API with SWR and polls while a case
is moving; each action is a POST with the session's CSRF token. The console serves
every page and action twice: as HTML for the classic console, and under `/api` as the
same context in JSON, so the two front ends cannot drift apart. Next.js passes
`/api`, `/auth` and `/documents` through to the console, so the session cookie,
Google sign-in and document downloads all stay on one origin.

## Components

```mermaid
flowchart TB
    applicant(["Applicant"])
    underwriter(["Underwriter"])

    subgraph console["Console and API: FastAPI"]
        chat["Applicant chat"]
        desk["Desk, queue, case page"]
        signin["Sign-in: Google or demo"]
    end

    subgraph journey["Journey: LangGraph"]
        graphsteps["Graph: fixed steps and three pauses"]
        rules["Rule engine"]
        gateway["Tool gateway"]
    end

    subgraph mcp["MCP servers: FastMCP over streamable HTTP"]
        kyc["customer-kyc"]
        cbs["core-banking"]
        los["loan-system"]
        credit["credit-data"]
        agri["agri-data"]
        biz["business-data"]
    end

    bus["Enterprise service bus: catalogue, access list, consent, faults"]

    subgraph sot["Simulated systems of truth"]
        s1["Core banking"]
        s2["Loan system"]
        s3["KYC registry and watchlists"]
        s4["Credit bureau"]
        s5["Land and crop records"]
        s6["GST network and Udyam registry"]
    end

    postgres[("PostgreSQL with pgvector")]
    mongo[("MongoDB")]
    files[("Flat files: PDFs")]

    applicant --> chat
    underwriter --> desk
    chat --> graphsteps
    desk --> graphsteps
    graphsteps --> rules
    graphsteps --> gateway
    gateway --> kyc & cbs & los & credit & agri & biz
    kyc & cbs & los & credit & agri & biz --> bus
    bus --> s1 & s2 & s3 & s4 & s5 & s6
    rules -. "active rule set" .-> mongo
    graphsteps -. "cases, audit log, checkpoints, policy index" .-> postgres
    graphsteps -. "memo, Key Fact Statement, sanction letter, uploads" .-> files
```

| Component | Where | What it is responsible for |
|---|---|---|
| Console | `src/agrisim/web` | Pages, sign-in, CSRF, starting cases, taking the people's answers. Holds no business rules. |
| Journey graph | `src/agrisim/journey/graph.py` | The order of steps, the three pauses, retries of steps, what each step writes to the audit log. |
| Case runner | `src/agrisim/journey/runner.py` | Opening a case, running it to its next rest, claiming a paused case for one answer, resuming, retrying. |
| Tool gateway | `src/agrisim/journey/gateway.py` | The only caller of MCP tools. Consent checks, read-only tools for agents, time-outs, retries, masking, audit. |
| Rule engine | `src/agrisim/rules` | Features from facts, scorecard, hard stops, referrals, limit, offer. Pure functions over a rule set. |
| Paperwork | `src/agrisim/journey/paperwork.py` | Building, storing and recreating PDFs. Which document answers which missing record. |
| MCP servers | `src/agrisim/mcp_servers` | Typed tools over one family of bus services each. Stateless adapters. |
| Service bus | `src/agrisim/esb` | Service catalogue, who may call what, consent headers, the bus's own log, fault injection. |
| Systems of truth | `src/agrisim/sot`, `src/agrisim/world` | A seeded synthetic bank: customers, accounts, loans, KYC, bureau files, land and crops. |
| Stores | `src/agrisim/stores` | PostgreSQL, MongoDB and file stores, each with an in-memory stand-in for tests. |
| Documents | `src/agrisim/documents` | PDF layout, policy texts, clause-aware chunking, embeddings, policy search. |

## The journey

```mermaid
stateDiagram-v2
    [*] --> intake
    intake --> kyc: consent given
    intake --> close: consent missing
    kyc --> gather: customer found
    kyc --> close: unknown customer
    state gather {
        direction LR
        bank
        bureau
        land_and_crop
    }
    gather --> decide
    decide --> offer: green
    decide --> request_documents: amber
    decide --> decline: a rule stops the loan
    request_documents --> await_documents: something to ask for
    request_documents --> draft_memo: nothing to ask for
    await_documents --> kyc: read my records again
    await_documents --> draft_memo: documents sent or declined
    draft_memo --> human_review
    human_review --> offer: approved
    human_review --> decline: rejected
    offer --> acceptance
    acceptance --> book_and_disburse: accepted
    acceptance --> close: not accepted
    book_and_disburse --> close
    decline --> close
    close --> [*]

    note right of await_documents: pause, the applicant
    note right of human_review: pause, the underwriter
    note right of acceptance: pause, the applicant
```

- **Fixed steps do the deciding and the money-moving.** `decide` runs the rule
  engine. Only `book_and_disburse` calls the two tools that write.
- **Pauses are LangGraph interrupts.** The graph state is checkpointed in
  PostgreSQL, so a paused case survives a restart and can be resumed by a different
  process. The step before each pause does the side effects (write the audit record,
  store the memo or the offer); the pausing step itself only waits, because LangGraph
  runs a step again from its top when it resumes. The case record takes its waiting
  status last, once the pause is saved, so a page never shows "waiting for you"
  before there is something to answer.
- **Scripted cases skip the applicant's pauses.** A case started from the desk has
  no live applicant, so it goes from `decide` straight to the memo and treats the
  offer as accepted or refused according to the application. A case started from the
  chat is marked `interactive` and pauses for the applicant.
- **One answer wins.** A paused case is claimed with an atomic status change
  (`UPDATE ... WHERE status = 'needs_review'`). A second underwriter, or a second
  click, is told the case has already been decided.

### Lanes

| Lane | Condition | Outcome |
|---|---|---|
| Green | No hard stop and no referral | Offer, acceptance, booking, payout, with no person at the bank |
| Amber | Any referral rule, a score of 40 to 64, or a data gap | Documents may be asked for, then an underwriter decides |
| Decline | Any hard stop, or a score below 40 on a complete file | Reasons recorded, the applicant told, no money moves |

## One tool call

```mermaid
sequenceDiagram
    participant J as Journey step
    participant G as Tool gateway
    participant M as MCP server
    participant B as Service bus
    participant S as System of truth
    participant A as Audit log

    J->>G: call agri-data.get_land_record
    G->>G: agent or fixed step? consent valid for this case?
    G->>M: tools/call, time limit 10 s
    M->>B: GET /agri/v1/land with caller, case and consent headers
    B->>B: caller allowed? consent header present? fault injected?
    B--xM: 503
    M--xG: tool error AGRI-503
    G->>A: attempt 1 of 3 failed, trying again
    Note over G: wait 0.3 s, then 0.6 s
    G->>M: tools/call
    M->>B: GET /agri/v1/land
    B->>S: read the land record
    S-->>B: record
    B-->>M: envelope with the record
    M-->>G: record
    G->>A: attempt 2 of 3 ok, identifiers masked
    G-->>J: record
```

What each layer adds:

| Layer | Adds | Deliberately does not |
|---|---|---|
| Tool gateway | Consent bound to the case and unexpired; agents limited to read-only tools; a time limit per attempt; retries with backoff for reads; one audit record per attempt | Re-send a write. Booking and payout are retried by the journey step, and the bank keys them by case and by loan. |
| MCP server | A typed tool with a schema and a description; a `read-only` or `writes` mark; the kind of consent it needs | Retry, cache or decide. It answers only to its own host name. |
| Service bus | A catalogue of 15 services; an access list so each MCP server reaches only its own family; a required consent header on consent-bound services; its own log of every call | Trust the caller's word about consent beyond the header: the gateway is where consent is checked against the store. |
| System of truth | The record | Know anything about the journey. |

## Data

```mermaid
erDiagram
    cases ||--o{ audit_log : "has"
    cases ||--o| consents : "has"
    cases ||--o{ documents : "has"
    documents ||--o{ doc_chunks : "policy documents only"
    cases ||--o{ checkpoints : "LangGraph state"

    cases {
        text case_id PK
        text status
        text lane
        text customer_id
        float requested_amount
        float amount
        jsonb application
    }
    consents {
        text consent_id PK
        text case_id
        jsonb data_types
        text expires_on
        bool revoked
    }
    audit_log {
        bigint id PK
        text case_id
        int seq
        text actor
        text kind
        text summary
        jsonb detail
        text prev_hash
        text hash
    }
    documents {
        text doc_id PK
        text case_id
        text kind
        text path
        text sha256
    }
    doc_chunks {
        bigint chunk_id PK
        text doc_id
        int page
        text heading
        text content
        vector embedding
    }
    checkpoints {
        text thread_id
        text checkpoint_id
        jsonb checkpoint
    }
```

| Store | Holds | Why this store |
|---|---|---|
| PostgreSQL | Cases, consents, the audit log, document records, LangGraph checkpoints | One transactional place for everything a case is. The audit table refuses `UPDATE`, `DELETE` and `TRUNCATE` by trigger. |
| pgvector, in the same database | Policy passages and their embeddings, with an HNSW cosine index | Policy search needs no second system, and a passage sits next to the document it came from. |
| MongoDB | Rule sets, one document per version | A rule set is a nested document that credit policy owns and versions. The engine reads the highest active version for every decision, so a rule change needs no deployment. |
| Flat files | PDFs: policies, credit memo, Key Fact Statement, sanction letter, applicant uploads | Documents are files. The database keeps the path and a SHA-256 checksum, so a changed or missing file is detectable. |

### The audit log

Each record carries `hash = SHA-256(prev_hash | case_id, seq, ts, actor, kind, summary, detail)`,
and the first record of a case points at a fixed all-zero hash. Writers for one case
are serialised with a PostgreSQL advisory lock, so concurrent steps still produce one
unbroken chain. Verification recomputes the chain and reports the first record where
it breaks. The case page shows the result on every view.

The applicant's chat keeps no state of its own. The conversation is rebuilt from the
audit trail, so what the applicant saw is what the record says happened.

## When things break

| Failure | Detected by | Response |
|---|---|---|
| A read hits an outage or a time-out | Tool gateway | Up to three attempts with doubling waits, each one in the audit trail |
| A read still fails | Journey step | The source becomes a named gap. A referral rule sends the case to a person. |
| A record does not exist | Bus answers 404 | Not retried. For a missing KYC record, a referral rule fires and the applicant is asked for the document. |
| Booking or payout fails | Journey step | The step runs again, up to three times. Idempotency keys stop a second booking or payment. |
| An MCP server or the bus restarts | Tool gateway | The connection is dropped and reopened on the next call |
| A step cannot finish | Case runner | The case is marked failed at its last checkpoint, with the error on record. Retry resumes from there. |
| The console dies mid-case | Start-up | Cases left running are marked for retry |
| A non-essential PDF cannot be written | Journey step | Recorded as failed; the case goes on; the file can be recreated from the case |
| The Key Fact Statement cannot be written | Journey step | The step fails. No offer is put without it. |
| A PDF is gone from disk | Console | Shown as missing. Recreate rebuilds it from the checkpointed state and records both checksums. |
| A store is still starting | Start-up | Waits up to a minute. A refused login fails at once with the reason. |

## Two ways to deploy the same code

```mermaid
flowchart LR
    subgraph splitout["Docker Compose: split out"]
        direction TB
        web1["web: console and journey"]
        m1["six MCP server containers"]
        e1["esb"]
        p1[("postgres with pgvector")]
        g1[("mongo")]
        web1 -->|"HTTP"| m1 -->|"HTTP"| e1
        web1 --> p1
        web1 --> g1
    end
    subgraph single["Render: one web service"]
        direction TB
        web2["web: console, journey, MCP servers and bus in one process"]
        p2[("managed PostgreSQL")]
        g2[("MongoDB Atlas")]
        web2 --> p2
        web2 --> g2
    end
```

`AGRISIM_MODE=http` wires the gateway to MCP servers by URL and the MCP servers to
the bus by URL. `AGRISIM_MODE=inprocess` wires the same objects together through
in-memory transports. Above the wiring (`src/agrisim/platform.py`) the code is the
same, which is why the tests can run the whole platform in one process and the
split-out topology as real processes, and get the same answers.

## Security and controls

| Control | Mechanism |
|---|---|
| No data pull without consent | The gateway checks a stored consent: right case, right kind of data, not expired, not revoked. The bus requires the consent header again. |
| Least privilege between layers | Bus access list per MCP server. Agents receive read-only tools; a write is refused and the refusal audited. |
| Explainable decisions | Every reason carries a rule ID and a policy clause. The clause text is retrieved from the policy library and shown. The full rule trace is kept. |
| No tipping off | A watchlist match is recorded for staff. The applicant is given neutral wording from the rule set. |
| Human oversight | Anything not clean pauses for an underwriter, whose identity and note are in the audit trail. |
| Borrower protection | Key Fact Statement before acceptance, explicit acceptance, a cooling-off period, reasons and a route to review on decline |
| Tamper evidence | Hash-chained, append-only audit log; file checksums |
| Console | Sign-in on every page, CSRF token on every change, strict content security policy, no inline script or style, uploads accepted by content not by name |
| MCP transport | Host and Origin validation, so a server answers only to its own name |

## Design decisions

| Decision | Reason | Cost |
|---|---|---|
| A graph of fixed steps, not an agent loop | A lending decision must be reproducible and explainable. The path is the control. | Less flexible: a new path is a code change. |
| Rules as data in MongoDB | Policy changes are frequent and owned by credit, not engineering. | The rule language is small. A rule it cannot express needs an engine change. |
| The gateway owns retries | One place sees the whole call, can count attempts and write them down. Nested retries multiply. | MCP servers stay dumb, so a direct caller gets no retries. |
| Interrupts for people | A pause is durable state, not a waiting thread. Cases can wait days. | Steps that pause must be free of side effects before the pause. |
| An uploaded document never changes the decision | An upload is unverified. Treating it as data would let a forged PDF move money. | The applicant waits for an underwriter even with a perfect document. |
| The simulated bank is in memory | The point is the platform, not the bank. A restart gives a clean, known world. | Loans booked before a restart are gone from the simulated bank. |
| A hashing embedder by default | Policy search works with no model, no key and no download. | Retrieval is lexical in effect. `AGRISIM_EMBEDDINGS` swaps in a real model. |
| No language model in the default path | The simulation must run anywhere and behave the same every time. | The memo is a fact sheet and the chat answers by quoting policy, unless `AGRISIM_LLM` is set. |

## Where a language model fits

With `AGRISIM_LLM` set, a model does two bounded jobs: it writes a short assessment
under the credit memo, and it words the chat's answers from retrieved policy clauses.
Both outputs are checked: if the text states a figure that is not in the facts or
clauses it was given, it is thrown away and the plain version is used. The gateway
can also hand a model read-only tools for one case (`ToolGateway.agent_tools`), each
call audited as the agent's. A model never decides, prices, books or pays.
