# agriSimulation

A working simulation of an AI-led lending platform for an Indian bank, for farmers and
small businesses, with two sides in one app:

- **Applicants** apply by chat, typed or by voice in Hindi with **Saathi**. The assistant
  asks who they are first, then what they need, and only then suggests a loan. It reads
  each document as it arrives and says if it does not match what they typed.
- **Underwriters** work a desk. Clean files are paid with no person involved; the rest
  arrive with the reasons, the policy clause behind each, the evidence and the audit trail.

Every customer, loan, score and policy here is synthetic.

**Live demo:** <https://agrisim-6wwb.onrender.com> (sign in with any Google account; the
free plan sleeps when idle, so the first visit takes about a minute). The
[demo kit](https://agrisim-6wwb.onrender.com/demo) has sample applicants and their documents.

https://github.com/user-attachments/assets/96e71ec7-929e-42d2-a1a7-06ebdac27e70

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

## The brief, and what answers it

The brief: a bank wants new SME lending across sectors, with a strong focus on
agriculture. It wants AI to pre-approve loans, manage risk and create personalised
products for each sector, using internal and external data under proper controls,
with KYC and loan approval as close to straight through as possible, on a
greenfield platform that connects to the bank's systems and outside sources.

| The brief asks for | What this build does | Where |
|---|---|---|
| New SME lending across sectors | Six products for five sectors: crop farming, dairy and poultry, registered SMEs, micro businesses and shops. The chat asks who the applicant is, then the sector, the purpose and the amount, and only then recommends the product that fits and says why. | `rules/*.json` (`offering`), `intake/catalogue.py` |
| A focus on agriculture | Crop loan sized by scale of finance on acres verified in the land and crop records; tractor loan with instalments after harvest; dairy and poultry limits per animal, checked against the milk society passbook. | `rules/engine.py`, `sot/land_records.py`, `journey/tailor.py` |
| AI that pre-approves loans | A LangGraph journey gathers the data, checks the documents, tailors and decides. A clean file gets an offer and a Key Fact Statement within seconds, with no person. The decision itself is made by the rule engine; language models only talk to the applicant and draft the memo. | `journey/graph.py`, `rules/engine.py` |
| Managing risk | Scorecard, hard stops and referral rules per product; CIBIL-style bureau report with 24 months of payment history; conduct of existing loans; GST turnover checked against what was declared; document checks; a missing source becomes a named gap that sends the file to a person, never a guess. | `rules/*.json`, `rules/features.py`, `documents/kinds.py` |
| Personalised products for each sector | Each product has its own questions, documents, limit method and repayment options. Repayments are fitted to the borrower's cash flow: half-yearly after harvest, monthly for steady income, a cash credit limit for a shop with steady sales. Other products that fit are listed. | `journey/tailor.py`, `rules/engine.py` |
| Internal data sources | Core banking (accounts, monthly inflows, customer onboarding) and the loan system (existing loans, booking, payout). | `sot/core_banking.py`, `sot/loan_system.py` |
| External data sources | Central KYC and watchlists, credit bureau, land and crop records, scale of finance, GST network and Udyam registry. | `sot/` |
| Controls and regulation | Consent per purpose before any data is read; Key Fact Statement and cooling-off before booking; human review of every referral; agents are refused the tools that write; every step and tool call in a hash-chained audit log; each reason cites its policy clause. Shaped on Indian digital-lending practice, simplified. | `journey/gateway.py`, `stores/`, `documents/policy_texts.py` |
| Straight-through KYC | PAN onboarding, central KYC lookup, name match, watchlist screening and periodic-update checks run automatically; uploaded PAN and Aadhaar are read and matched. Only exceptions go to a person. | `journey/graph.py` (`onboard`, `kyc`), `documents/kinds.py` |
| Straight-through loan approval | Green lane: offer, acceptance, booking and payout with no person. Amber goes to the underwriter desk with the memo, the evidence and the reasons; decline gives reasons and offers a review. | `journey/graph.py`, `web/` |
| A greenfield platform | A stack of its own: a Next.js app, a FastAPI JSON API, LangGraph journey, PostgreSQL with pgvector, MongoDB for rules, files for PDFs, all in Docker Compose. | `docker-compose.yml` |
| Connecting to the bank and outside sources | The journey reaches every system through MCP servers, and they reach it only through an enterprise service bus with a catalogue, an access list per caller and consent headers. Replacing a simulated system with a real adapter behind the bus changes nothing above it. | `mcp_servers/`, `esb/app.py` |

Not covered yet: real bank and bureau integrations, a credit model trained on
data (the scorecard is a plain points table), account aggregator consent, and
loan monitoring after disbursal.

## Architecture

```mermaid
flowchart LR
    people(["Applicant and underwriter"])
    next["App: Next.js, Tailwind, shadcn/ui"]
    console["Console and JSON API: FastAPI"]
    journey["Journey: LangGraph graph, rule engine, tool gateway"]
    mcp["Six MCP servers"]
    bus["Enterprise service bus"]
    sot["Simulated systems of truth"]
    pg[("PostgreSQL with pgvector")]
    mongo[("MongoDB: rules")]
    files[("Files: PDFs")]
    guard["Guardrails: NeMo rails, PII masking"]
    llm(["Language model (optional)"])

    people --> next --> console --> journey --> mcp --> bus --> sot
    console --> guard
    journey -.-> pg
    journey -.-> mongo
    journey -.-> files
    guard -.-> llm
```

The journey never calls a bank system directly: a gateway checks consent, limits agents
to read-only tools, retries, and writes every attempt to the audit log.
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) has the full picture.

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

## Screenshots

| Applicant | Underwriter |
|---|---|
| ![Saathi starts an application in Hindi](docs/saathi.jpg) | ![The desk](docs/next-desk.jpg) |
| ![A document that does not match what was typed](docs/mismatch.jpg) | ![A case, with why it needs a person](docs/next-case.jpg) |
| ![The guardrails refusing injections](docs/guardrails.jpg) | ![The offer, fitted to the cash flow](docs/next-offer.jpg) |

## Run it

```bash
git clone https://github.com/mahi80/agriSimulation.git
cd agriSimulation
cp .env.example .env          # optional: a model key, Google sign-in, Gmail for emails
docker compose up --build
```

Open <http://localhost:3000> (on WSL too) and pick a person from the **Demo kit**. Other
ways to run it, Google sign-in, the optional settings and deploying on Render are in
[docs/RUNNING.md](docs/RUNNING.md).

## More

| Guide | What is in it |
|---|---|
| [docs/GUIDE.md](docs/GUIDE.md) | A five-minute tour; what is in the box; how a case travels; the chat, Saathi, guardrails and masking, editing answers, document and photo reading, the demo kit, email; failures; controls; rules |
| [docs/RUNNING.md](docs/RUNNING.md) | Docker, WSL, without Docker, the Next.js app; Google sign-in; optional models; Render; project layout; tests |
| [docs/AGENT_CONTROLS.md](docs/AGENT_CONTROLS.md) | Which tools agents may use, hallucination checks, audit and traceability, how exceptions reach a person |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, journey states, a tool call step by step, the data model |
| [docs/WHY.md](docs/WHY.md) | Why each tool was chosen |
| [docs/demo-documents](docs/demo-documents) | Ready-made dummy PDFs for every product |

## What this is not

- Not a real bank integration. The bus, the systems behind it, the customers and the policy documents are made up for the simulation.
- Not a credit model. The scorecard is a plain points table chosen to make the lanes easy to see.
- Not legal or regulatory advice. The controls follow the shape of Indian digital-lending practice (consent, Key Fact Statement, cooling-off, human review), simplified.
- The default embedder is a hashing embedder, so policy search needs no model and no key. `AGRISIM_EMBEDDINGS` swaps in a real one.

## Credits

The app uses [Next.js](https://nextjs.org), [Tailwind CSS](https://tailwindcss.com),
[shadcn/ui](https://ui.shadcn.com) patterns on [Radix UI](https://www.radix-ui.com),
[Lucide](https://lucide.dev) icons, and the Bricolage Grotesque and Figtree typefaces
(SIL Open Font License) through Fontsource. The classic console vendors
[htmx](https://htmx.org) (0BSD) and the [Anek Latin](https://github.com/EkType/Anek)
typeface by Ek Type (SIL Open Font License) under `src/agrisim/web/static`, with
their licences beside them.
