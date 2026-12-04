# Walkthrough video

A two-minute narrated tour of the console. It plays at the top of the
[README](../README.md). The file is [`walkthrough.mp4`](walkthrough.mp4?raw=true):
1280 x 720, H.264 with AAC sound, 2 min 11 s, about 4 MB.

The pictures are screenshots of the running console. The voice is synthetic: the
script below read by [Kokoro](https://github.com/thewh1teagle/kokoro-onnx), an open
speech model (Apache 2.0), with its `af_heart` voice, a little slower than its normal
pace. To use your own voice, read the script over the same pictures.

| Scene | On screen | Narration |
|---|---|---|
| 1 | The sign-in page | agriSimulation is a working model of a bank's crop lending desk in India. A loan application travels a fixed journey, from consent to payout. Every customer and every loan here is synthetic. |
| 2 | The architecture slide | The journey is a LangGraph graph of fixed steps. It reaches the bank only through MCP servers, and they reach it only through a service bus, with simulated bank systems behind it. Cases and the audit log live in PostgreSQL, rules live in MongoDB, and documents are kept as files. |
| 3 | The desk after sending all nine applicants | On the desk, nine scripted applicants set off at once. Two go straight through, and are paid with no person involved. Five wait for an underwriter. Two are declined by the rules. |
| 4 | A case waiting for an underwriter | An underwriter opens a waiting case. The journey line shows where it stopped. The page gives the reasons, the policy clause behind each one, the credit memo, and the facts from every source. |
| 5 | The audit trail of that case | Every step, every tool call, and every decision is written to an audit trail. Each record carries a hash of the one before it, so a changed or missing record breaks the chain. |
| 6 | The applicant chat asking for a land record | Applicants can also apply by chat. Here, the land record service is down. The assistant tries three times, then asks the farmer for a land record extract. Whatever she uploads goes to the underwriter, marked as not verified. |
| 7 | The same chat after approval and payout | Once the underwriter approves, the farmer sees the offer and the Key Fact Statement, accepts, and the money is paid. |
| 8 | The fault controls on the Systems page | On the systems page, you can break a service on purpose, and watch a case recover on the third try, or go to a person. |
| 9 | The Rules page: stored versions and the rules | The rules are data in MongoDB. Change a rule set, and the next case is decided under the new version, with no code deployed. |
| 10 | How to run it | To run it, use docker compose up, and open localhost, port 8000. The code, the tests, and the architecture notes are in the repository. |

## How GitHub plays it

GitHub does not play a video that is a file in a repository: the file's page only
offers it as a download. It plays a video in a README when the file was uploaded
through GitHub's own editor. GitHub then hosts the upload and gives back an address
that starts with `https://github.com/user-attachments/assets/`, and that address on a
line of its own becomes a player.

To replace the video, edit `README.md` on github.com, drag the new MP4 into the
editor, and put the address GitHub inserts where the old one was. GitHub accepts
videos up to 10 MB this way on a free plan.
