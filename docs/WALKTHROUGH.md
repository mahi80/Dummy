# Walkthrough video

A three-minute narrated tour of the console. It plays at the top of the
[README](../README.md). The file is [`walkthrough.mp4`](walkthrough.mp4?raw=true):
1280 x 720, H.264 with AAC sound, 2 min 56 s, about 5.6 MB.

The pictures are screenshots of the running console. The voice is synthetic: the
script below read by [Kokoro](https://github.com/thewh1teagle/kokoro-onnx), an open
speech model (Apache 2.0), with its `af_heart` voice, a little slower than its normal
pace. A few words are respelled for the voice only (G S T, Oodyum, kiraana). To use your own voice, read the script over the same pictures.

| Scene | On screen | Narration |
|---|---|---|
| 1 | The sign-in page, with its two doors | agriSimulation is a working model of an Indian bank's lending desk, for farmers and small businesses. One app has two sides: applicants apply by chat, and underwriters decide on a desk. Every customer and every loan here is synthetic. |
| 2 | The architecture slide | The journey is a LangGraph graph of fixed steps. It reaches the bank only through six MCP servers, and they reach it only through a service bus, with simulated bank systems behind it, now including GST and Udyam. Cases and the audit log live in PostgreSQL, and rules live in MongoDB. |
| 3 | The six products | There are six products: the crop loan, the tractor loan, dairy and poultry, SME working capital, Mudra, and kirana working capital. Each one is a rule set, with its own questions, documents, limit and repayment. |
| 4 | The chat suggesting the tractor loan | An applicant tells the assistant what she does, and what the money is for. It suggests the loan that fits, and says why. |
| 5 | Dummy documents uploaded | It asks for the documents that product needs. For a demo, each one has a dummy copy to download and upload. |
| 6 | Document checks and harvest-timed instalments | The journey reads every upload and checks it against the application. Then it fits the repayments to her cash flow. Her money comes in around harvest, so the tractor instalments fall just after it. |
| 7 | The underwriter's credit report | The underwriter sees a CIBIL style credit report, with two years of payment history on every account, beside the documents and every check. |
| 8 | A weak SME file sent to an underwriter | Here, a small manufacturer asks for working capital. His GST returns show far less turnover than he declared, many were filed late, and there is no Udyam registration. So the file goes to an underwriter. |
| 9 | The GST and Udyam panel | The underwriter sees the GST and Udyam records beside what he declared, month by month. The limit is twenty percent of the lower turnover. |
| 10 | A kirana shop's cash credit offer | A kirana shop with steady sales gets a cash credit limit instead. Interest is paid monthly, and the limit is renewed every year. |
| 11 | The desk after sending the nine scripted applicants | On the desk, nine scripted applicants can be sent at once. Some go straight through and are paid, some wait for an underwriter, and some are declined by the rules. |
| 12 | The audit trail | Every step, every tool call, and every decision is written to an audit trail, and each record is chained to the one before it. |
| 13 | The fault controls on the Systems page | On the systems page, you can break a service on purpose, and watch a case recover on the third try, or go to a person. |
| 14 | How to run it | To run it, use docker compose up, and open localhost, port 8000. The code, the tests, and the architecture notes are in the repository. |

## How GitHub plays it

GitHub does not play a video that is a file in a repository: the file's page only
offers it as a download. It plays a video in a README when the file was uploaded
through GitHub's own editor. GitHub then hosts the upload and gives back an address
that starts with `https://github.com/user-attachments/assets/`, and that address on a
line of its own becomes a player.

To replace the video, edit `README.md` on github.com, drag the new MP4 into the
editor, and put the address GitHub inserts where the old one was. GitHub accepts
videos up to 10 MB this way on a free plan.
