# Running agriSimulation

How to run it on your machine (Docker, WSL, or without Docker), sign-in with Google, optional models, deploying on Render, the project layout and the tests. Back to the [README](../README.md).

## Run it

Three ways to run it. In Docker, open the app at <http://localhost:3000> (the
console is at <http://localhost:8000>); the other two ways start the console at
<http://localhost:8000>, and the app with `npm run dev` as below.

| Way | Databases | Everything else | Start it with |
|---|---|---|---|
| Everything in Docker | PostgreSQL 17 with pgvector and MongoDB Community 8.0, in containers | Nine more containers | `docker compose up --build` |
| Databases in Docker | The same two containers | Python processes on your machine | `make local` |
| No Docker | In memory, gone when it stops | Python processes on your machine | `agrisim stack` |

### Everything in Docker (Linux, macOS, Windows with WSL)

```bash
git clone https://github.com/mahi80/agriSimulation.git
cd agriSimulation
docker compose up --build
```

Open <http://localhost:3000>. That starts eleven containers: PostgreSQL with
pgvector, MongoDB Community Server, the service bus, six MCP servers, the
console and the Next.js app. The first start downloads the two database images and builds the
application image, so allow it a few minutes.

| Address | What |
|---|---|
| <http://localhost:3000> | The app (Next.js) |
| <http://localhost:8000> | Console and its JSON API |
| <http://localhost:8080/catalogue> | Service bus catalogue |
| `localhost:54320` | PostgreSQL (user, password and database: `agrisim`) |
| `localhost:27020` | MongoDB (database `agrisim`, no password) |

`docker compose down` stops it. `docker compose down --volumes` also deletes the data.

To update a clone you already have:

```bash
git fetch origin && git reset --hard origin/main   # discards local edits
docker compose build esb && docker compose up -d
```

`git pull` also works unless your clone predates 4 December 2026, when the
history was rewritten. The business-data MCP server listens on port 9106 inside
the stack.

### Databases in Docker, code on your machine

PostgreSQL and MongoDB run in their containers and keep the data. The bus, the MCP
servers and the console run as ordinary Python processes, which is the quicker
loop when you are changing code. Needs Python 3.11 or newer.

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"   # once
docker compose up -d --wait postgres mongo                   # the two databases
.venv/bin/agrisim init --docker-db                           # check that both answer
.venv/bin/agrisim stack --docker-db                          # http://localhost:8000
```

`make local` runs the second and fourth lines. `--docker-db` points the code at
the two containers. It is short for:

```bash
export AGRISIM_DATABASE_URL=postgresql://agrisim:agrisim@127.0.0.1:54320/agrisim
export AGRISIM_MONGO_URL=mongodb://127.0.0.1:27020
```

If the full Docker stack is running, stop it first with `docker compose down`:
both want ports 8000 and 8080. To look inside the databases:

```bash
docker compose exec mongo mongosh agrisim --quiet --eval 'db.rule_sets.find({}, {title: 1, version: 1, status: 1})'
docker compose exec postgres psql -U agrisim -c 'select status, count(*) from cases group by status'
```

### On WSL Ubuntu

It is a plain Linux stack, so all three ways work inside WSL 2, and you open the
app at `http://localhost:3000` (the console and API are on `http://localhost:8000`)
from your Windows browser.

1. Get Docker, one of two ways. Either install Docker Desktop on Windows and turn
   on WSL integration for your Ubuntu under *Settings, Resources, WSL integration*.
   Or install Docker Engine inside Ubuntu, following
   [Docker's instructions for Ubuntu](https://docs.docker.com/engine/install/ubuntu/)
   or with its install script:

   ```bash
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker $USER     # then close the terminal and open it again
   sudo service docker start         # if `docker ps` cannot reach Docker
   ```

2. Clone inside the Linux file system (`~/agriSimulation`), not under `/mnt/c`. It
   is much faster.
3. Run `docker compose up --build`, or the databases-in-Docker way above.

If Windows cannot reach `localhost:3000`, publish on all interfaces and use the WSL
address instead: `AGRISIM_BIND=0.0.0.0 docker compose up`, then `hostname -I`
inside WSL gives the address. MongoDB needs a processor with AVX. Any recent PC
has it, but some virtual machines hide it, and then the `mongo` container stops
at once with an "illegal instruction" message.

### Without Docker

Needs only Python 3.11 or newer. Ubuntu 24.04 has it.

```bash
sudo apt install -y python3-venv      # once, on Ubuntu
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/agrisim demo                # the nine scripted applications in the terminal
.venv/bin/agrisim stack               # the whole thing on http://localhost:8000
```

Ubuntu 22.04 ships Python 3.10, which is too old. There, install
[uv](https://docs.astral.sh/uv/) and let it fetch a newer Python:
`uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e ".[dev]"`.
`make install` does the same with uv.

`agrisim stack` starts the bus and the six MCP servers as separate local
processes and the console in front of them, on <http://localhost:8000>. Ctrl-C
stops all of it. `agrisim web` is the same console with everything in one process.
Without `--docker-db` or the two addresses above, both keep everything in memory
and read the rules from the files shipped with the code.

### The Next.js app on your machine

Needs Node.js 20.9 or newer. With the console running on port 8000 (any of the
ways above):

```bash
cd web-next
npm install          # once
npm run dev          # http://localhost:3000
```

`AGRISIM_API_URL` points it at another console (default `http://127.0.0.1:8000`).
For Google sign-in through the app, set `AGRISIM_PUBLIC_URL=http://localhost:3000`
on the console and add `http://localhost:3000/auth/callback` to the Google client,
so Google returns people to the app.

## Sign in with Google

Any Google account with a verified email can sign in. Without a Google client the
console uses a demo sign-in that takes your word for your name, which is fine on
your own machine and wrong anywhere else.

1. In Google Cloud Console, open *Google Auth Platform*, set the app up as
   *External*, and create an OAuth client of type *Web application*.
2. Add the redirect address: `http://localhost:8000/auth/callback` for local use,
   and `https://<your-service>.onrender.com/auth/callback` for Render.
3. Copy `.env.example` to `.env` and fill in `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
4. `docker compose up` again.

Google shows a client secret once, when the client is created. Download the JSON
then. If it is lost, add a new secret on the client's page.

The console asks Google for the basic sign-in details only (`openid email profile`).
[Google's publishing rules](https://developers.google.com/identity/protocols/oauth2/production-readiness/overview)
treat that case leniently: while the project is in *Testing*, any Google account can
still sign in, not only the test users you list, and Google may show a notice that
the app is in testing. So the test-user list does not decide who gets in;
`AGRISIM_ALLOWED_DOMAINS` and `AGRISIM_UNDERWRITERS` below do. Google's limit of 100
users is for apps that ask for sensitive or restricted data, which this one does not.

To move out of *Testing*, publish the app. The *Publish app* button stays off until
the *Branding* page has a home page address and a privacy policy address. Once the
console is deployed, those are `https://<your-service>.onrender.com/login` and
`https://<your-service>.onrender.com/privacy`. Google shows the app's name and logo
on its own sign-in screen only after it has verified them.

| Setting | Effect |
|---|---|
| `AGRISIM_AUTH` | `auto` (Google if a client is set, else demo), `google`, or `demo` |
| `AGRISIM_ALLOWED_DOMAINS` | Narrow sign-in to these email domains. Empty: any Google account. |
| `AGRISIM_UNDERWRITERS` | Emails that may approve or reject. Empty: every signed-in user. |
| `AGRISIM_SESSION_SECRET` | Signs the session cookie. Empty: a new one at each start. |
| `AGRISIM_CONTACT_EMAIL` | An address shown on the public privacy page. Optional. |

## Optional models

Nothing here needs a language model or an API key. Two settings add one:

| Setting | Effect | Needs |
|---|---|---|
| `AGRISIM_LLM` | The applicant chat understands free text ("I'm Ramesh from Sehore, need a lakh for wheat") and words its questions warmly. Every value it picks out still passes the same validation, it never chooses the product or the consent, and a reworded message is dropped if it adds a number. It also writes a short assessment under the credit memo and words policy answers. | A key, for example `AGRISIM_LLM=anthropic:<model>` with `ANTHROPIC_API_KEY`, or `openai:<model>` with `OPENAI_API_KEY`, in `.env`. Both provider packages are in the Docker image; outside it, `pip install -e ".[llm]"`. |
| `AGRISIM_SMTP_USER`, `AGRISIM_SMTP_PASSWORD` | Emails the applicant their Key Fact Statement and sanction letter. Without them nothing is sent and the case says so. | A Gmail address and a [Google app password](https://myaccount.google.com/apppasswords) (needs 2-step verification). `AGRISIM_SMTP_HOST`, `AGRISIM_SMTP_PORT` (587) and `AGRISIM_MAIL_FROM` are optional. Render's free plan blocks outgoing SMTP: use Brevo there. |
| `AGRISIM_BREVO_API_KEY`, `AGRISIM_MAIL_FROM` | Sends the same emails over HTTPS through Brevo, for hosts that block SMTP. Used instead of SMTP when set. | A free [Brevo](https://www.brevo.com) account: verify your Gmail as a sender, then create an API key (SMTP & API, API keys). `AGRISIM_MAIL_FROM` is that verified address. |
| `AGRISIM_EMBEDDINGS` | A real embedding model for policy search instead of the hashing embedder. | The same, for example `openai:text-embedding-3-small`. |

## Deploy on Render

`render.yaml` puts it all on Render's free plan: the Next.js app (`agrisim`), the
console and its API with the bus and MCP servers in one process (`agrisim-api`).
Render allows one free PostgreSQL per workspace, so the API uses an existing one
(named in `render.yaml`) with its tables in a schema of their own,
`AGRISIM_DATABASE_SCHEMA=agrisim`. On Render, choose *New > Blueprint*
and pick this repository.

| You are asked for | Give |
|---|---|
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | The OAuth client from the section above |
| `AGRISIM_UNDERWRITERS` | The emails that may sign in as underwriters, comma-separated. Any Google account may apply. |
| `AGRISIM_CONTACT_EMAIL` | Optional, shown on the privacy page |
| `AGRISIM_LLM`, `ANTHROPIC_API_KEY` | Optional: the model for the chat, document and photo reading, and the guardrails' self-check |
| `AGRISIM_SMTP_USER`, `AGRISIM_SMTP_PASSWORD` | Not on the free plan: it blocks outgoing SMTP |
| `AGRISIM_BREVO_API_KEY`, `AGRISIM_MAIL_FROM` | Optional: a Brevo API key and the sender verified in Brevo, to email the loan documents |

In the Google client, add `https://<your app>.onrender.com/auth/callback` (this deploy: `https://agrisim-6wwb.onrender.com`) as a
redirect URI, and publish the consent screen (*Audience > Publish app*) so any
Google account can sign in, not only test users. If Render gives a service another
address, change `AGRISIM_PUBLIC_URL` on `agrisim-api` and `AGRISIM_API_URL` on
`agrisim` to match, and redeploy the app.

Things to know about the free plan:

- Services sleep when idle; the first visit after a quiet spell takes about a minute.
- The rule sets come from the files shipped with the code. Set `AGRISIM_MONGO_URL` on `agrisim-api` (MongoDB Atlas has a free tier) to keep them in MongoDB.
- There is no persistent disk, so PDFs are lost on restart. Their records stay, and generated ones can be recreated from the case page.
- The free PostgreSQL expires after 30 days.
- The simulated bank lives in memory, so loans booked before a restart are gone from it while the cases remain.

## Project layout

```
src/agrisim/
  world/         the synthetic customers, accounts, land, bureau files
  sot/           simulated systems of truth
  esb/           the service bus and fault injection
  mcp_servers/   six MCP servers
  journey/       gateway, graph, runner, memo, paperwork
  rules/         rule engine and the six bundled rule sets
  stores/        PostgreSQL, MongoDB, files, in-memory stand-ins
  documents/     PDFs, policy texts, chunking, embeddings, reading uploads
  guard/         NeMo Guardrails rails and their config, PII masking
  intake/        the applicant's questions, in order, and the chat model
  demo_kit.py    sample applicants and their documents
  mail.py        emailing the loan documents
  web/           console and JSON API: routes, sign-in, templates
tests/           268 tests
web-next/        the Next.js app: app/ pages, components/ (Saathi in components/assistant), lib/api.ts
```

## Tests

```bash
make test        # everything that needs no database server
make test-db     # all of it: starts the two database containers and tests on them
make lint
```

`make test-db` is short for setting `AGRISIM_TEST_DATABASE_URL` and
`AGRISIM_TEST_MONGO_URL` to the two containers. The PostgreSQL tests work in a
schema of their own and the MongoDB tests in a database of their own, and both
are dropped afterwards. Without a server, the MongoDB tests run on a stand-in.

