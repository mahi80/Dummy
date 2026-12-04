# Why these tools

Back to the [README](../README.md).


Each choice answers something a bank asks of a lending platform: that every case can
be traced, that the AI cannot take decisions it should not, and that the pieces can
be swapped for the bank's own.

| Choice | Why it fits | What it replaces, and why not that |
|---|---|---|
| **LangGraph** for the journey | A loan is a fixed sequence of steps with pauses for people (consent, documents, the underwriter). LangGraph runs it as a graph whose edges are code, so the model never chooses the route. A step that waits for a person is an interrupt, and every step is checkpointed in PostgreSQL, so a case survives a crash or a restart and resumes where it stopped. | A free-running agent loop (the model picks the next tool) is hard to audit and can skip a check. Plain code with a job queue would mean rebuilding checkpoints, interrupts and resume by hand. |
| **MCP servers** (FastMCP) for the bank's systems | Each family of systems (KYC, core banking, loan system, credit bureau, agri data, business data) sits behind its own server with a typed list of tools. The gateway can allow read-only tools per caller and check consent per call. MCP is the protocol any agent framework or model client speaks, and a server can be replaced by the bank's real adapter without touching the journey. | Calling each system's REST API from the journey ties the journey to every system and spreads the controls across many places. |
| **A simulated enterprise service bus** | Banks connect systems through an ESB, with an access list per caller and consent passed along. Simulating it shows where the platform plugs in, and its fault injection rehearses outages and slow systems. | Talking straight to the systems would hide the integration work a real bank would face. |
| **Next.js** (App Router, TypeScript), **Tailwind CSS**, **shadcn/ui** | The applicant side is a live chat with uploads, a talking avatar that listens and speaks, and status that updates on its own; the underwriter side is a dense desk. That needs a real client-side app. TypeScript catches mistakes in how pages use the API; shadcn/ui gives accessible components whose code lives in the repo; Tailwind keeps the look consistent. `output: standalone` gives a small Docker image, and Next passes `/api` and `/auth` to FastAPI so the sign-in cookie stays on one origin. | The first version used server-rendered pages. They suit forms, but not voice, an animated assistant, live updates or a phone-grade experience. |
| **FastAPI** | Async Python, next to LangGraph and the MCP client in one process; Pydantic validation; one app serves every page and action as JSON for the app. | A separate Node backend would split the journey from its API. |
| **PostgreSQL with pgvector** | One database for cases, consents, LangGraph checkpoints, the policy library's vectors and the audit log, whose triggers refuse updates and deletes. Banks already run PostgreSQL. | A separate vector database adds a system to secure and back up for a few thousand passages. |
| **MongoDB** for rules | Rule sets (scorecards, hard stops, referrals, pricing, document requests) are nested, versioned documents. The risk team can change one without a code release, and the decision names the version it used. | Rules in code need a release for every change and are hard for risk teams to review. |
| **NVIDIA NeMo Guardrails** | Declarative input and output rails from an open framework used in enterprises. The regex rail runs without a model, so attacks are stopped even with no model set; with a model, self-check rails keep the chat on lending. | Hand-written filters alone are harder to review and extend. |
| **A language model, optional** (Claude by default, through LangChain) | It only reads and words: free-text answers, documents and photos, policy answers, the memo narrative. Every value it gives is checked, and personal data is masked before text is sent. The provider is a setting. | Letting a model decide, score or price would make the decision unexplainable. |
| **Browser speech** for Saathi | Hindi speech to text and text to speech in the browser: no audio leaves the device and nothing to pay for. | A cloud speech service would send voices off the device. |
| **Docker Compose** and **Render** | The same images run on a laptop (including WSL) and on the free hosted demo. | |

