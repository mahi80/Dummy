# Walkthrough video

A three-minute narrated tour of the Next.js app. It plays at the top of the
[README](../README.md). The file is [`walkthrough.mp4`](walkthrough.mp4?raw=true):
1280 x 720, H.264 with AAC sound, 2 min 58 s, about 6 MB.

The pictures are screenshots of the running console. The voice is synthetic: the
script below read by [Kokoro](https://github.com/thewh1teagle/kokoro-onnx), an open
speech model (Apache 2.0), with its `af_heart` voice, a little slower than its normal
pace. A few words are respelled for the voice only (G S T, Oodyum, kiraana). To use your own voice, read the script over the same pictures.

| Scene | On screen | Narration |
|---|---|---|
| 1 | The sign-in page | agriSimulation is a working model of an Indian bank's lending desk, for farmers and small businesses. One app has two sides: applicants apply by chat, and underwriters decide on a desk. Every customer and every loan here is synthetic. |
| 2 | The architecture slide | The app is built in Next.js. Behind it, the journey is a LangGraph graph of fixed steps. It reaches the bank only through six MCP servers and a service bus, with simulated bank systems behind it. Cases live in PostgreSQL, and rules live in MongoDB. |
| 3 | The six products | There are six products: the crop loan, the tractor loan, dairy and poultry, SME working capital, Mudra, and kirana working capital. Each one is a rule set, with its own questions, documents, limit and repayment. |
| 4 | The applicant's home | An applicant signs in, and starts a new application. |
| 5 | The chat's first question | The assistant asks what she does for a living. One tap answers it. |
| 6 | The suggested loans | She says what the money is for, and how much. The assistant suggests the loan that fits, and says why. |
| 7 | Dummy documents uploaded | It asks for the documents that loan needs. For a demo, each one has a dummy copy to download and upload. |
| 8 | The offer | The journey checks her KYC, her credit report, her account and every document. A clean file gets an offer in seconds. |
| 9 | The harvest calendar | The repayments are fitted to her cash flow. Her money comes in around harvest, so the tractor instalments fall just after it, marked on her own calendar. |
| 10 | The underwriter's desk | On the underwriter's desk, nine scripted applicants are sent at once. Some go straight through and are paid, some wait for a person, and some are declined by the rules. |
| 11 | The queue | The queue shows what needs a person, and why, oldest first. |
| 12 | A weak SME case and the decision panel | Here, a small manufacturer asked for working capital. The case page shows the score, every reason with its policy clause, and a panel to approve or reject. |
| 13 | The GST and Udyam tab | His G S T returns show far less turnover than he declared, many were filed late, and there is no Oodyum registration. The limit is twenty percent of the lower turnover. |
| 14 | The credit report | The credit report shows the score, and two years of payment history on every account. |
| 15 | The audit trail | Every step, every tool call, and every decision is written to an audit trail, and each record is chained to the one before it. |
| 16 | The fault controls | On the systems page, you can break a service on purpose, and watch a case recover, or go to a person. |
| 17 | How to run it | To run it, use docker compose up, and open localhost, port 3000. The code, the tests, and the architecture notes are in the repository. |

## How GitHub plays it

GitHub does not play a video that is a file in a repository: the file's page only
offers it as a download. It plays a video in a README when the file was uploaded
through GitHub's own editor. GitHub then hosts the upload and gives back an address
that starts with `https://github.com/user-attachments/assets/`, and that address on a
line of its own becomes a player.

To replace the video, edit `README.md` on github.com, drag the new MP4 into the
editor, and put the address GitHub inserts where the old one was. GitHub accepts
videos up to 10 MB this way on a free plan.
