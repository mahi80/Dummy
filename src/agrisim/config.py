"""Runtime settings, read from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

# The MCP servers in the tool layer, in the order the journey first touches them.
MCP_SERVERS = (
    "customer-kyc",
    "core-banking",
    "loan-system",
    "credit-data",
    "agri-data",
    "business-data",
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_ESB_PORT = 8080
DEFAULT_WEB_PORT = 8000
DEFAULT_MCP_PORTS = dict(zip(MCP_SERVERS, range(9101, 9101 + len(MCP_SERVERS)), strict=True))

# The simulated "today". Every synthetic date is generated relative to it, so runs
# are reproducible whatever the wall clock says.
BUSINESS_DATE = date(2026, 12, 1)

GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"


def default_mcp_urls(host: str = DEFAULT_HOST) -> dict[str, str]:
    return {name: f"http://{host}:{port}/mcp" for name, port in DEFAULT_MCP_PORTS.items()}


def consumer_token(consumer: str) -> str:
    """Bearer token a bus consumer presents. Simulation only: not a secret."""
    return f"sim-token-{consumer}"


def _list(value: str | None) -> tuple[str, ...]:
    return tuple(item.strip().lower() for item in (value or "").split(",") if item.strip())


def _env(*names: str) -> str | None:
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return None


@dataclass(frozen=True)
class Settings:
    # "inprocess": bus, MCP servers and journey share one process (no ports).
    # "http": the journey reaches MCP servers over HTTP, and they reach the bus over HTTP.
    mode: str = "inprocess"
    seed: int = 7
    extra_customers: int = 40  # random farmers generated beyond the nine personas
    var_dir: Path = Path("var")  # PDFs (var/files) and the bus-side audit file live here
    esb_url: str = f"http://{DEFAULT_HOST}:{DEFAULT_ESB_PORT}"
    mcp_urls: dict[str, str] = field(default_factory=default_mcp_urls)
    business_date: date = BUSINESS_DATE
    bus_latency_ms: int = 0  # delay added to every bus call, so steps are visible in the console

    # Tool calls: how long one attempt may take, and how often an outage is retried.
    tool_timeout_s: float = 10.0
    tool_retries: int = 2  # extra attempts for a read that hit an outage
    tool_backoff_s: float = 0.3  # wait before the first retry; doubles each time

    # Stores. Unset means the in-memory store and the bundled rule files.
    database_url: str | None = None  # PostgreSQL with pgvector
    database_schema: str | None = None  # a schema of its own in a shared database
    mongo_url: str | None = None  # MongoDB, for rule sets
    mongo_db: str = "agrisim"

    # Optional models. Unset means the template memo and the hashing embedder.
    llm: str | None = None  # e.g. "anthropic:<model>", for the credit-memo narrative
    vision: bool = True  # with a model: read photos and scans of documents
    # Emailing loan documents to the applicant (SMTP, e.g. Gmail with an app password).
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_user: str | None = None
    smtp_password: str | None = field(default=None, repr=False)
    mail_from: str | None = None
    # Or an HTTPS mail API, for hosts that block SMTP (Render's free plan does).
    brevo_api_key: str | None = field(default=None, repr=False)
    embeddings: str | None = None  # e.g. "openai:text-embedding-3-small"

    # Web console sign-in. "auto" uses Google when a client ID is set, else demo sign-in.
    auth: str = "auto"  # "auto" | "google" | "demo"
    google_client_id: str | None = None
    google_client_secret: str | None = None
    oidc_metadata_url: str = GOOGLE_METADATA_URL
    session_secret: str | None = None
    public_url: str | None = None  # e.g. https://agrisim.onrender.com
    # Any Google account may sign in unless domains are listed here.
    allowed_domains: tuple[str, ...] = ()
    # Who may approve or reject. Empty means every signed-in user.
    underwriters: tuple[str, ...] = ()
    # Shown on the privacy page as the address to write to.
    contact_email: str | None = None

    @property
    def files_dir(self) -> Path:
        return self.var_dir / "files"

    @property
    def auth_mode(self) -> str:
        if self.auth == "auto":
            return "google" if self.google_client_id else "demo"
        return self.auth

    @classmethod
    def from_env(cls, **overrides: object) -> Settings:
        env = os.environ
        mcp_urls = default_mcp_urls()
        for name in MCP_SERVERS:
            url = env.get(f"AGRISIM_MCP_URL_{name.upper().replace('-', '_')}")
            if url:
                mcp_urls[name] = url
        settings = cls(
            mode=env.get("AGRISIM_MODE", cls.mode),
            seed=int(env.get("AGRISIM_SEED", cls.seed)),
            extra_customers=int(env.get("AGRISIM_EXTRA_CUSTOMERS", cls.extra_customers)),
            var_dir=Path(env.get("AGRISIM_VAR_DIR", str(cls.var_dir))),
            esb_url=env.get("AGRISIM_ESB_URL", cls.esb_url),
            mcp_urls=mcp_urls,
            bus_latency_ms=int(env.get("AGRISIM_BUS_LATENCY_MS", cls.bus_latency_ms)),
            tool_timeout_s=float(env.get("AGRISIM_TOOL_TIMEOUT_S", cls.tool_timeout_s)),
            tool_retries=int(env.get("AGRISIM_TOOL_RETRIES", cls.tool_retries)),
            tool_backoff_s=float(env.get("AGRISIM_TOOL_BACKOFF_S", cls.tool_backoff_s)),
            database_url=_env("AGRISIM_DATABASE_URL", "DATABASE_URL"),
            database_schema=_env("AGRISIM_DATABASE_SCHEMA"),
            mongo_url=_env("AGRISIM_MONGO_URL", "MONGO_URL"),
            mongo_db=env.get("AGRISIM_MONGO_DB", cls.mongo_db),
            llm=_env("AGRISIM_LLM"),
            vision=(_env("AGRISIM_VISION") or "on").lower() not in ("0", "off", "false", "no"),
            smtp_host=_env("AGRISIM_SMTP_HOST"),
            smtp_port=int(env["AGRISIM_SMTP_PORT"]) if env.get("AGRISIM_SMTP_PORT") else None,
            smtp_user=_env("AGRISIM_SMTP_USER"),
            smtp_password=_env("AGRISIM_SMTP_PASSWORD"),
            mail_from=_env("AGRISIM_MAIL_FROM"),
            brevo_api_key=_env("AGRISIM_BREVO_API_KEY"),
            embeddings=_env("AGRISIM_EMBEDDINGS"),
            auth=env.get("AGRISIM_AUTH", cls.auth),
            google_client_id=_env("GOOGLE_CLIENT_ID"),
            google_client_secret=_env("GOOGLE_CLIENT_SECRET"),
            oidc_metadata_url=env.get("AGRISIM_OIDC_METADATA_URL", cls.oidc_metadata_url),
            session_secret=_env("AGRISIM_SESSION_SECRET"),
            public_url=_env("AGRISIM_PUBLIC_URL", "RENDER_EXTERNAL_URL"),
            allowed_domains=_list(env.get("AGRISIM_ALLOWED_DOMAINS")),
            underwriters=_list(env.get("AGRISIM_UNDERWRITERS")),
            contact_email=_env("AGRISIM_CONTACT_EMAIL"),
        )
        clean = {k: v for k, v in overrides.items() if v is not None}
        settings = replace(settings, **clean) if clean else settings
        if settings.mode not in ("inprocess", "http"):
            raise ValueError(f"AGRISIM_MODE must be 'inprocess' or 'http', not {settings.mode!r}")
        if settings.auth not in ("auto", "google", "demo"):
            raise ValueError(f"AGRISIM_AUTH must be auto, google or demo, not {settings.auth!r}")
        return settings
