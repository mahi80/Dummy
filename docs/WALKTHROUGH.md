# The walkthrough

The narration of [walkthrough.mp4](walkthrough.mp4?raw=true), about three minutes, scene by scene. The stills are taken from the running app; the voice is Kokoro (af_heart).

| # | Scene | Narration |
|---|---|---|
| 1 | The sign-in page | agriSimulation is a working model of an Indian bank's lending desk, for farmers and small businesses. Applicants apply by chat, underwriters decide on a desk, and every customer and every loan here is synthetic. |
| 2 | How it is put together | The app is built in Next.js. Behind it, the journey is a LangGraph graph of fixed steps, reaching the bank only through MCP servers and a service bus. Every message first passes NVIDIA NeMo Guardrails, and personal data is masked before any language model sees it. |
| 3 | The demo kit | The demo kit lists sample applicants, with every answer the chat will ask for, and their documents to download. Each document also comes with one detail changed, so a failed check can be shown on purpose. |
| 4 | Saathi starts an application in Hindi | Here, an applicant tells Saathi, the Hindi voice assistant, that she needs three lakh rupees to stock her kiraana shop. Saathi starts the application, and the line of work and the amount appear in the form at once. |
| 5 | Personal details first, then a loan suggestion | Before suggesting a loan, the assistant asks who she is: name, date of birth, gender, mobile and email. With those, a lead is recorded. Only then does it suggest the loan that fits, and say why. |
| 6 | The guardrails | The guardrails refuse anything that is not about the loan. A request for a joke is turned away, and so is an attempt at SQL injection. Each refusal is written to the case. |
| 7 | A document that does not match | Every document is read as it is uploaded. This PAN card does not match the PAN she typed, so the chat says so, and her answers offer to use the document's value, or she can upload the right one. |
| 8 | The offer | With the right documents and her consent, the journey checks her KYC, credit report and account. A clean file gets an offer in seconds, and nothing is booked until she accepts. |
| 9 | The underwriter's desk | On the underwriter's desk, nine scripted applicants are sent at once. Some are paid straight away, some wait for a person, and some are declined by the rules. |
| 10 | Saathi reads out the next case | The underwriter can ask Saathi for the next case. It opens the oldest one waiting, and reads out why it was not decided automatically. Any approval or rejection needs a spoken yes first. |
| 11 | Why the case needs a person | The case page puts the reasons first, each with its rule and policy clause, next to the score, the limit, and the decision panel. |
| 12 | What keeps it safe | Five controls keep it safe: guardrails on every input, masking before any model call, checked model output, read-only tools with consent, and a hash-chained audit. |
| 13 | The audit trail | The audit trail holds every step, every chat line, every refusal and every decision, each record chained to the one before it. |
| 14 | Run it | To run it, clone the repository, use docker compose up, open localhost, port three thousand, and pick a person from the demo kit. There is also a live demo on Render. |
