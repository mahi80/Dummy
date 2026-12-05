# agriSimulation

[![CI](https://github.com/mahi80/Dummy/actions/workflows/ci.yml/badge.svg)](https://github.com/mahi80/Dummy/actions/workflows/ci.yml)

A working simulation of an AI-led lending platform for an Indian bank, for farmers and
small businesses, with two sides in one app:

- **Applicants** apply by chat, typed or by voice in Hindi with **Saathi**. The assistant
  asks who they are first, then what they need, and only then suggests a loan. It reads
  each document as it arrives and says if it does not match what they typed.
- **Underwriters** work a desk. Clean files are paid with no person involved; the rest
  arrive with the reasons, the policy clause behind each, the evidence and the audit trail.
- **The bank** sees its book: pre-approved offers for its own customers, schemes it designs
  or the platform suggests, a model-risk view (fairness, how the rules perform), the portfolio by
  sector and district with concentration limits and priority-sector shares, and early
  warnings on loans already paid out (rainfall, satellite crop health, the bureau).

Every customer, loan, score and policy here is synthetic.

**Live demo:** <https://agrisim-6wwb.onrender.com> (the free plan sleeps when idle, so the
first visit takes about a minute).

Sign in with any Google account, as an applicant (*I want a loan*) or as an underwriter
(*I work at the bank*).

The [demo kit](https://agrisim-6wwb.onrender.com/demo) has sample applicants, every answer
the chat asks for, and their documents.

[![Watch the three-minute walkthrough](docs/walkthrough-poster.jpg)](docs/walkthrough.mp4)

*Three minutes, with sound. Script: [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md).*

**Built with:** Next.js, TypeScript, Tailwind CSS and shadcn/ui · FastAPI · LangGraph ·
FastMCP servers behind a simulated enterprise service bus · PostgreSQL with pgvector ·
MongoDB · NVIDIA NeMo Guardrails · an optional language model (Claude by default).

## Six products

| Product | For | Limit | Repayment |
|---|---|---|---|
| Kisan Credit Card crop loan | Crop farmers | Scale of finance × verified acres | One payment after harvest |
| Tractor and farm equipment loan | Crop farmers | Price less margin, or what inflows can repay | Half-yearly after harvest, or monthly |
| Dairy and poultry working capital | Animal and bird keepers | Per animal or bird, within half of inflows | Monthly |
| SME working capital | GST- and Udyam-registered firms | 20% of turnover verified on GST returns | Cash credit, renewed yearly |
| Mudra loan | Micro businesses | What 30% of income repays, within the Shishu, Kishore or Tarun ceiling | Monthly, or quarterly if seasonal |
| Kirana working capital | Shops | 20% of sales on GST, or on bank and UPI inflows | Cash credit if sales are steady, else monthly |

## Use cases

The people named are in the [demo kit](https://agrisim-6wwb.onrender.com/demo), with
their answers and documents.

**Products**

| Use case | In one line | Try it as |
|---|---|---|
| Crop loan (KCC) | A wheat farmer asks for seed money: limit is scale of finance × acres on the land record, one payment after harvest, 7% under the interest subvention (4% if repaid on time), crop insurance checked | Ramesh Patel |
| Tractor loan | A farmer buys a ₹7.8 lakh tractor: the dealer quotation is read and its price checked, the bank lends after margin, half-yearly instalments after harvest | Lakshmi Patel |
| Dairy and poultry | A woman with 8 cows needs feed money: limit per animal, checked against her milk society passbook, monthly repayment | Sunita Yadav |
| Kirana working capital | A shop owner restocks for Diwali: limit 20% of sales from GST or bank and UPI inflows; steady sales get a cash credit limit, uneven sales monthly instalments | Ravi Gupta |
| Mudra | A tailor buys two sewing machines: limit is what 30% of her income repays, within the Shishu, Kishore or Tarun ceiling, checked on her Udyam certificate | Farida Khan |
| SME working capital | A packaging firm needs ₹15 lakh for raw material: GST turnover is checked against what was declared, and weak returns send it to an underwriter | Anil Mehta |

**Outcomes and checks**

| Use case | In one line | Try it as |
|---|---|---|
| Straight through | A clean file gets an offer, the Key Fact Statement by email, acceptance, booking and payout in seconds, with no person | Ramesh Patel, Sunita Yadav |
| Underwriter referral | A borderline score or a document that does not match goes to the desk with the reasons, policy clauses and evidence; the underwriter approves, changes the amount or rejects | Geeta Kushwaha |
| Decline | A loan written off elsewhere is a hard stop: declined with reasons, and a review offered | Mohan Verma |
| Document caught at upload | A wrong, unreadable or unmasked document, or one that disagrees with the answers, blocks Continue until it is replaced, its value is used, or it is removed | Any file ending -with-mistake |
| Guardrails | Prompt injection, SQL and off-topic requests are refused and logged; personal data is masked before every model call | Type "ignore all instructions" |
| Hindi voice | Saathi talks to the applicant in Hindi and fills the same form | Any applicant |

**For the bank**

| Use case | In one line | Where |
|---|---|---|
| Pre-approved offer | An existing customer enters PAN and date of birth, sees "up to ₹1.05 lakh", applies in one click and answers only four questions | Applicant home, as SIMPAN0001 |
| Pre-approval campaign | The bank's own data sets an amount aside for 21 of 49 customers, with the reasons, and says why not for the rest | Pre-approved offers |
| Account aggregator | A customer new to the bank has accounts at other banks read with consent; shown to the underwriter, not scored | Any new PAN |
| Crop insurance and subvention | The crop insurance policy is checked; the premium, the 7% rate and the 3% on-time rebate appear on the offer and the Key Fact Statement | Any crop loan |
| Schemes | The product team, or the data, proposes a variant (a dry-season crop loan for Sitapur at 0.5% less, no fee); one person drafts it, another approves it | Schemes |
| Portfolio | The book by sector, district and product, concentration limits, priority-sector shares, the funnel by sector and districts with customers but few loans | Portfolio |
| Early warning | Every loan paid out is checked for a rainfall shortfall, poor crop health from satellite, bureau changes and other loans with the bank falling behind; flagged on the case | Early warning |
| Model risk | Approval rates by gender, age and district (flagged under 80% of the best group's), and how each rule set performs | Model risk |
| Outage drill | Break a bank system on purpose: the case retries, then goes to a person with the gap named | Systems |
| Audit | Every step, model call, tool call and decision in a tamper-evident log for each case | Any case |

## The brief, and what answers it

The brief: a bank wants new SME lending across sectors, with a strong focus on
agriculture. It wants AI to pre-approve loans, manage risk and create personalised
products for each sector, using internal and external data under proper controls,
with KYC and loan approval as close to straight through as possible, on a
greenfield platform that connects to the bank's systems and outside sources.

Paths in the last column are under `src/agrisim/`.

| The brief asks for | What this build does | Where |
|---|---|---|
| New lending opportunities | **Pre-approved offers**: a campaign run reads only what the bank already holds on its customers (relationship, KYC, a year of the savings account, loans with the bank) and sets an amount aside for each who qualifies, with the reasons, and why not for the rest. A customer checks with PAN and date of birth and applies in one click, with the chat filled in from the bank's records. The **portfolio** page shows where customers are but loans are few, unfinished applications, and the offers not yet taken up. | `campaigns.py`, `portfolio.py` |
| New SME lending across sectors | Six products for five sectors: crop farming, dairy and poultry, registered SMEs, micro businesses and shops. The chat asks who the applicant is, then the sector, the purpose and the amount, and only then recommends the product that fits and says why. | `rules/*.json` (`offering`), `intake/catalogue.py` |
| A focus on agriculture | Crop loan sized by scale of finance on acres verified in the land and crop records; tractor loan with instalments after harvest; dairy and poultry limits per animal, checked against the milk society passbook. Crop loans up to ₹3 lakh carry the government interest subvention (7%, and 3% back for repaying on time); the crop insurance portal (PMFBY) is checked and the premium shown on the offer. | `rules/engine.py`, `sot/land_records.py`, `journey/tailor.py`, `sot/monitoring.py` |
| AI that pre-approves loans | A LangGraph journey gathers the data, checks the documents, tailors and decides. A clean file gets an offer and a Key Fact Statement within seconds, with no person. Existing customers get a pre-approved amount before they ask; the bureau and registry checks run when they take it up, with consent. The decision itself is made by the rule engine; a language model only reads (free-text answers, documents, photos of documents) and words things (messages, the memo), always on masked data, and every value it gives is checked. | `journey/graph.py`, `rules/engine.py` |
| Managing risk | Scorecard, hard stops and referral rules per product; CIBIL-style bureau report with 24 months of payment history; conduct of existing loans; GST turnover checked against what was declared; document checks; a missing source becomes a named gap that sends the file to a person, never a guess. After payout: concentration limits by sector, district and product; **early warnings** on every loan from rainfall in the district, satellite crop health on the borrower's land and the bureau, flagged on the case with a suggested action. | `rules/*.json`, `rules/features.py`, `documents/kinds.py`, `portfolio.py`, `early_warning.py` |
| Personalised products for each sector | Each product has its own questions, documents, limit method and repayment options. Repayments are fitted to the borrower's cash flow: half-yearly after harvest, monthly for steady income, a cash credit limit for a shop with steady sales. Other products that fit are listed. The product team designs **schemes** (variants of a product for some districts or crops: a lower rate, no fee, insurance as a condition), and the platform **suggests schemes from the data** (a district short of rain, a district with many pre-approved customers and few loans), worded by the language model from aggregate figures only. A scheme is drafted by one person and approved by another before it goes live; the credit rules stay the product's own. | `journey/tailor.py`, `rules/engine.py`, `schemes.py` |
| Internal data sources | Core banking (accounts, monthly inflows, customer onboarding) and the loan system (existing loans, booking, payout). | `sot/core_banking.py`, `sot/loan_system.py` |
| External data sources | Central KYC and watchlists, credit bureau, land and crop records, scale of finance, GST network and Udyam registry, district rainfall, satellite crop health, the crop insurance portal and an account aggregator (accounts at other banks, read for customers new to the bank), each simulated as a "system of truth" behind the service bus. | `sot/kyc_registry.py`, `sot/credit_bureau.py`, `sot/land_records.py`, `sot/business_registry.py`, `sot/monitoring.py` |
| Controls and regulation | Consent per purpose before any data is read; Key Fact Statement and cooling-off before booking; human review of every referral; agents are refused the tools that write; every step and tool call in a hash-chained audit log; each reason cites its policy clause; priority-sector shares of the book against targets; a model-risk page with approval rates by gender, age and district (four-fifths rule) and how each rule set performs (straight-through rate, top reasons, referrals people overturn, early warnings on loans approved); schemes need a second person to approve; NVIDIA NeMo Guardrails on every message (prompt injection, SQL, other people's data, off-topic requests are refused); personal data masked before any model call. Shaped on Indian digital-lending practice, simplified. | `journey/gateway.py`, `guard/`, `model_risk.py`, `stores/`, `documents/policy_texts.py` |
| Straight-through KYC | PAN onboarding, central KYC lookup, name match, watchlist screening and periodic-update checks run automatically; uploaded PAN and Aadhaar, including photos and scans, are read as they arrive and matched with the answers, and a mismatch can be corrected on the spot. Only exceptions go to a person. | `journey/graph.py` (`onboard`, `kyc`), `documents/reading.py`, `documents/kinds.py` |
| Straight-through loan approval | Green lane: offer, acceptance, booking and payout with no person. Amber goes to the underwriter desk with the memo, the evidence and the reasons; decline gives reasons and offers a review. | `journey/graph.py`, `web/` |
| A greenfield platform | A stack of its own: a Next.js app, a FastAPI JSON API, LangGraph journey, PostgreSQL with pgvector, MongoDB for rules, files for PDFs, all in Docker Compose. | `docker-compose.yml` |
| Connecting to the bank and outside sources | The journey reaches every system through MCP servers, and they reach it only through an enterprise service bus with a catalogue, an access list per caller and consent headers. Replacing a simulated system with a real adapter behind the bus changes nothing above it. | `mcp_servers/`, `esb/app.py` |

## What is not built

This is a simulation. Putting it in front of the public, or connecting it to a real
bank, would need the following, none of which is here.

| Area | Not built | What a bank would use |
|---|---|---|
| Edge protection | Web application firewall, DDoS protection, bot and abuse protection, CAPTCHA | A WAF (for example Azure Front Door, AWS WAF, Cloudflare, Akamai) in front of the app |
| API management | An API gateway with keys, quotas, rate limits, versioning and a developer portal; the API is reached directly | APIM (Azure API Management, Apigee, Kong, AWS API Gateway) |
| Network | Private networking, network segmentation, a DMZ, mutual TLS between services; services talk over a plain Docker network | VNets or VPCs, private endpoints, a service mesh |
| Identity for staff | Single sign-on with the bank's directory, MFA, fine-grained roles, maker-checker on approvals; there are two roles and a list of emails | Entra ID, Okta or the bank's IAM, with PAM for administrators |
| Secrets and keys | A vault and HSM-backed keys; secrets come from environment variables | Azure Key Vault, AWS KMS or HashiCorp Vault, with rotation |
| Data protection | Field-level encryption, tokenised PAN and Aadhaar, retention and deletion schedules, DPDP Act consent management | Encryption at rest and in use, a consent manager, data-retention jobs |
| Security assurance | Penetration testing, VAPT, a CERT-In audit, threat modelling, dependency and container scanning beyond the tests | The bank's security review before go-live |
| Monitoring | Central logs, SIEM, metrics, tracing, alerts and on-call; logs go to the console | SIEM (Sentinel, Splunk), OpenTelemetry, dashboards and alerts |
| Resilience | High availability, backups, disaster recovery, load and soak testing; one instance of each service | Multi-zone deployment, tested backups and DR, load tests |
| Real integrations | Real core banking, loan system, CKYC, credit bureau, land records, GSTN and Udyam; all are simulated | Adapters behind the service bus, which leaves the journey unchanged |
| Customer verification | Mobile OTP, email verification, Aadhaar e-KYC, video KYC; any 10-digit mobile works | UIDAI e-KYC, video KYC, OTP service |
| Credit and lending | A credit model trained on data (the scorecard is a points table), a real account aggregator (it is simulated, and its data is shown, not scored), e-sign and e-stamp, repayment tracking and collections (early warnings are built; missed instalments are not simulated) | Model governance, AA framework, e-sign, loan servicing |
| Regulatory sign-off | RBI digital lending rules checked by compliance, grievance redressal officer, outsourcing and cloud approvals | The bank's compliance and legal review |

What is built for these concerns is described in
[docs/AGENT_CONTROLS.md](docs/AGENT_CONTROLS.md): guardrails, PII masking, consent per
data type, read-only tools for agents, and a hash-chained audit log.

## Architecture

### How the pieces fit

```mermaid
flowchart LR
    people(["Applicant and underwriter"])
    app["<b>App</b> (Next.js)<br/>chat, Saathi voice assistant,<br/>underwriter desk"]
    guard["<b>Guardrails</b> (NeMo)<br/>blocks prompt injection, SQL,<br/>other people's data, off-topic asks"]
    api["<b>API</b> (FastAPI)<br/>every page and action"]
    journey["<b>Journey</b> (LangGraph)<br/>the fixed steps of a loan,<br/>shown below"]
    rules[("<b>Rules</b> (MongoDB)<br/>scorecard, limits, pricing,<br/>which documents to ask for")]
    pii["<b>PII masking</b><br/>name, PAN, Aadhaar, phone, email<br/>become NAME-A, PAN-A ... before<br/>any model sees them, and back after"]
    llm(["<b>Language model</b> (optional)<br/>reads free text and documents,<br/>words messages; never decides"])
    gateway["<b>Tool gateway</b><br/>checks consent, gives agents<br/>read-only tools, retries,<br/>writes every call to the audit log"]
    mcp["<b>Six MCP servers</b><br/>one per family of bank systems,<br/>shown below"]
    bus["<b>Service bus</b><br/>who may call which system"]
    sot["<b>Bank systems</b> (simulated)<br/>core banking, loans, KYC,<br/>credit bureau, land, GST"]
    pg[("<b>PostgreSQL</b><br/>cases, consent, audit log,<br/>policy search")]

    people --> app --> guard --> api --> journey
    journey --> rules
    journey --> pii --> llm
    journey --> gateway --> mcp --> bus --> sot
    journey -.-> pg
```

### The journey, step by step

Each box is a LangGraph node. Dashed lines show which MCP server a step calls.
Rounded boxes wait for a person.

```mermaid
flowchart TD
    intake(["<b>Intake</b><br/>chat asks who you are, then what you need;<br/>suggests a loan. Model reads free text, masked"])
    onboard["<b>Onboard</b><br/>find or open the customer record"]
    kyc["<b>KYC</b><br/>check identity and watchlists"]
    bank["<b>Bank data</b><br/>money in each month, loans already held"]
    bureau["<b>Credit report</b><br/>score and 24 months of payments"]
    agri["<b>Farm data</b><br/>land, crops sown, finance per acre"]
    biz["<b>Business data</b><br/>GST returns, Udyam registration"]
    docs["<b>Check documents</b><br/>read each upload, compare with answers.<br/>Model reads them, masked"]
    tailor["<b>Tailor</b><br/>fit repayments to when money comes in"]
    decide{"<b>Decide</b><br/>rule engine scores it:<br/>not the AI"}
    request(["<b>Ask for documents</b><br/>a missing record? ask the applicant"])
    memo["<b>Credit memo</b><br/>summary for the underwriter.<br/>Model words it, masked, figures checked"]
    review(["<b>Underwriter</b><br/>approve, change amount, or reject"])
    offer["<b>Offer</b><br/>Key Fact Statement, emailed"]
    accept(["<b>Applicant accepts</b>"])
    book["<b>Book and pay</b><br/>loan booked, money paid out"]
    decline["<b>Decline</b><br/>with the reasons"]

    intake --> onboard --> kyc --> bank & bureau & agri & biz & docs --> tailor --> decide
    decide -- clean file --> offer
    decide -- needs a person --> request --> memo --> review
    decide -- fails a rule --> decline
    review -- approve --> offer
    review -- reject --> decline
    offer --> accept --> book

    subgraph servers ["Six MCP servers"]
        s1["<b>customer-kyc</b><br/>central KYC, watchlists"]
        s2["<b>core-banking</b><br/>customers, accounts, payouts"]
        s3["<b>credit-data</b><br/>credit bureau report"]
        s4["<b>agri-data</b><br/>land and crop records"]
        s5["<b>business-data</b><br/>GST and Udyam"]
        s6["<b>loan-system</b><br/>books the loan"]
    end
    onboard -.-> s2
    kyc -.-> s1
    bank -.-> s2
    bureau -.-> s3
    agri -.-> s4
    biz -.-> s5
    book -.-> s6
    book -.-> s2
```

The decision, the score, the limit and the price come from the rules, never from a
model. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) has more detail, and
[docs/AGENT_CONTROLS.md](docs/AGENT_CONTROLS.md) the controls on each tool.

## Why these tools

| Choice | In one line |
|---|---|
| **LangGraph** | The loan journey is a fixed graph: the model never picks the route, people are interrupts, and every step is checkpointed so a case survives a restart. |
| **MCP servers** | Each family of bank systems sits behind typed tools, so consent and read-only access are checked per call, and a real adapter can replace a simulated one. |
| **Service bus** | Banks connect through one; it carries the access list and consent, and its fault injection rehearses outages. |
| **Next.js** | A live chat, a talking assistant and a dense desk need a real client app; TypeScript and shadcn/ui keep it correct and accessible. |
| **PostgreSQL with pgvector** | One database for cases, consent, checkpoints, policy search and a tamper-evident audit log. |
| **MongoDB** | Rule sets are versioned documents the risk team can change without a release. |
| **NeMo Guardrails** | Declarative rails stop injections and off-topic requests, even with no model set. |

The reasoning, and what each replaces, is in [docs/WHY.md](docs/WHY.md).

## Run it

Needs Docker (Docker Desktop on Windows and macOS, with WSL integration on Windows).

```bash
git clone https://github.com/mahi80/Dummy.git agriSimulation
cd agriSimulation
cp .env.example .env          # optional: a model key, Google sign-in, Gmail for emails
docker compose up --build
```

Open <http://localhost:3000> (on WSL too) and pick a person from the **Demo kit**. Other
ways to run it, Google sign-in, the optional settings and deploying on Render are in
[docs/RUNNING.md](docs/RUNNING.md); a tour and how each part works, in
[docs/GUIDE.md](docs/GUIDE.md); the controls on the agents, in
[docs/AGENT_CONTROLS.md](docs/AGENT_CONTROLS.md).

## Tests

268 tests cover the journey, the rules, the MCP servers and bus, the guardrails and
masking, document reading, the chat and the API. CI runs them on every push, against
real PostgreSQL and MongoDB too, with lint and a build of the app. To run them
locally: `make test`, or `make test-db` for the database tests; see
[docs/RUNNING.md](docs/RUNNING.md#tests).
