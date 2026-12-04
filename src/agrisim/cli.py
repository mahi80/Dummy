"""Command line: `agrisim demo | init | web | stack | serve esb | serve mcp <name>`."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

from agrisim.config import (
    DEFAULT_ESB_PORT,
    DEFAULT_HOST,
    DEFAULT_MCP_PORTS,
    DEFAULT_WEB_PORT,
    MCP_SERVERS,
    Settings,
    default_mcp_urls,
)
from agrisim.money import inr


def _host(args: argparse.Namespace) -> str:
    return args.host or os.environ.get("AGRISIM_HOST") or DEFAULT_HOST


def _port(args: argparse.Namespace, default: int) -> int:
    # PORT is what hosting platforms such as Render hand to a web service.
    return int(args.port or os.environ.get("PORT") or default)


def _allowed_hosts() -> list[str] | None:
    names = [h.strip() for h in os.environ.get("AGRISIM_ALLOWED_HOSTS", "").split(",")]
    return [name for name in names if name] or None


# Where `docker compose up -d --wait postgres mongo` publishes the two databases on
# this machine. A test holds these against docker-compose.yml.
DOCKER_DATABASE_URL = "postgresql://agrisim:agrisim@127.0.0.1:54320/agrisim"
DOCKER_MONGO_URL = "mongodb://127.0.0.1:27020"


def _use_docker_databases(args: argparse.Namespace, environ=os.environ) -> None:
    """With --docker-db, keep the stores in the PostgreSQL and MongoDB containers.

    An address already set in the environment wins.
    """
    if getattr(args, "docker_db", False):
        environ.setdefault("AGRISIM_DATABASE_URL", DOCKER_DATABASE_URL)
        environ.setdefault("AGRISIM_MONGO_URL", DOCKER_MONGO_URL)


# --- demo -------------------------------------------------------------------------


async def _demo(settings: Settings, review: str) -> int:
    from agrisim.platform import open_platform

    async with open_platform(settings) as platform:
        runner, store = platform.runner, platform.store
        print(f"Store: {await store.ping()}")
        print(f"Rules: {await platform.rules.ping()}")
        print(f"Tools: {len(platform.gateway.tools)} across {len(MCP_SERVERS)} MCP servers\n")
        header = f"{'Persona':<19}{'Lane':<9}{'Score':>5}  {'Outcome':<24}{'Amount':>11}  Why"
        print(header)
        print("-" * len(header))
        applications = await platform.sim.persona_applications()
        for persona, application in applications.items():
            case_id = await runner.open_case(application, persona=persona, created_by="demo")
            state = await runner.run(case_id)
            if state["waiting"] and review != "none":
                proposed = (state["decision"]["offer"] or {}).get("amount")
                amount = proposed or min(application["requested_amount"], 50_000)
                state = await runner.review(
                    case_id,
                    action=review,
                    officer="demo.underwriter@example.com",
                    amount=amount if review == "approve" else None,
                    note="Decided by the demo command",
                )
            case = await store.get_case(case_id)
            decision = state.get("decision") or {}
            why = ", ".join(
                r["code"] for r in decision.get("reasons", []) if r["kind"] != "info"
            ) or (state.get("notice") or "")
            outcome = case["status"].replace("_", " ")
            if state.get("review"):
                outcome += (
                    " (approved)" if state["review"]["action"] == "approve" else " (rejected)"
                )
            score = decision.get("score")
            print(
                f"{persona:<19}{case['lane'] or '-':<9}{'-' if score is None else score:>5}  "
                f"{outcome:<24}{inr(case['amount']) if case['amount'] else '-':>11}  {why}"
            )
            check = await store.verify_audit(case_id)
            if not check["ok"]:
                print(f"  audit chain broken at record {check['broken_at']}", file=sys.stderr)
                return 1
        summary = await platform.sim.summary()
        print(
            f"\nSystems of truth now hold {summary['loans_booked']} booked and "
            f"{summary['loans_disbursed']} disbursed loans. Every audit chain verified."
        )
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    # Scripted source outages are part of the demo, so keep their warnings out of the table.
    # FastMCP reads this when it is first imported, which happens inside `_demo`.
    os.environ.setdefault("FASTMCP_LOG_LEVEL", "ERROR")
    settings = Settings.from_env()
    if not args.keep:
        # A throwaway run: nothing is written to the working folder or a database.
        settings = replace(
            settings,
            mode="inprocess",
            database_url=None,
            mongo_url=None,
            var_dir=Path(tempfile.mkdtemp(prefix="agrisim-demo-")),
        )
    return asyncio.run(_demo(settings, args.review))


# --- init -------------------------------------------------------------------------


async def _init(settings: Settings) -> int:
    from agrisim.platform import open_platform

    async with open_platform(settings) as platform:
        print(f"Mode:     {settings.mode}")
        print(f"Database: {await platform.store.ping()}")
        print(f"Rules:    {await platform.rules.ping()}")
        print(f"Files:    {settings.files_dir.resolve()}")
        print(f"Policy:   {await platform.store.count_chunks()} indexed passages")
        print(f"Bus:      {(await platform.sim.health())['status']}")
        print(f"Tools:    {len(platform.gateway.tools)} across {len(MCP_SERVERS)} MCP servers")
        print(f"Sign-in:  {settings.auth_mode}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    _use_docker_databases(args)
    return asyncio.run(_init(Settings.from_env()))


# --- servers ----------------------------------------------------------------------


def cmd_web(args: argparse.Namespace) -> int:
    import logging

    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")

    from agrisim.web import create_web_app

    _use_docker_databases(args)
    app = create_web_app(Settings.from_env())
    uvicorn.run(app, host=_host(args), port=_port(args, DEFAULT_WEB_PORT), log_level="info")
    return 0


def cmd_serve_esb(args: argparse.Namespace) -> int:
    import uvicorn

    from agrisim.audit import JsonlLog
    from agrisim.esb import create_esb_app
    from agrisim.platform import build_world_for, default_faults

    settings = Settings.from_env()
    world = build_world_for(settings)
    app = create_esb_app(
        world, JsonlLog(settings.var_dir / "bus_audit.jsonl"), default_faults(settings)
    )
    uvicorn.run(app, host=_host(args), port=_port(args, DEFAULT_ESB_PORT), log_level="info")
    return 0


def cmd_serve_mcp(args: argparse.Namespace) -> int:
    from agrisim.mcp_servers import build_server

    settings = Settings.from_env()
    server = build_server(args.name, settings.esb_url)
    allowed = _allowed_hosts()
    asyncio.run(
        server.run_http_async(
            show_banner=False,
            host=_host(args),
            port=_port(args, DEFAULT_MCP_PORTS[args.name]),
            path="/mcp",
            stateless_http=True,
            # Host and Origin checks (DNS-rebinding protection). With a list of names the
            # server answers only requests addressed to them or to localhost; without
            # one, the check applies when the server is bound to localhost.
            host_origin_protection=True if allowed else "auto",
            allowed_hosts=allowed,
            log_level="info",
        )
    )
    return 0


def _keep_local_calls_off_any_proxy() -> None:
    """Calls between the local services must never be sent to a corporate proxy."""
    for name in ("NO_PROXY", "no_proxy"):
        hosts = [h for h in os.environ.get(name, "").split(",") if h]
        os.environ[name] = ",".join(dict.fromkeys([*hosts, "127.0.0.1", "localhost"]))


def cmd_stack(args: argparse.Namespace) -> int:
    """The split-out topology on this machine, without Docker.

    Starts the service bus and the five MCP servers as separate processes on
    127.0.0.1, then runs the console in front of them. Stores follow the usual
    settings: in-memory unless AGRISIM_DATABASE_URL and AGRISIM_MONGO_URL are set,
    which --docker-db does for the two database containers.
    """
    import logging
    import subprocess
    import time
    import urllib.request

    import uvicorn

    from agrisim.web import create_web_app

    _keep_local_calls_off_any_proxy()
    _use_docker_databases(args)
    local = DEFAULT_HOST
    esb_url = f"http://{local}:{DEFAULT_ESB_PORT}"
    env = os.environ | {"AGRISIM_HOST": local, "AGRISIM_ESB_URL": esb_url}
    env.setdefault("AGRISIM_BUS_LATENCY_MS", "250")
    serve = [sys.executable, "-m", "agrisim.cli", "serve"]
    children = [("service bus", f"{esb_url}/health", subprocess.Popen([*serve, "esb"], env=env))]
    for name in MCP_SERVERS:
        health = f"http://{local}:{DEFAULT_MCP_PORTS[name]}/health"
        process = subprocess.Popen([*serve, "mcp", name], env=env)
        children.append((f"MCP server {name}", health, process))

    def up(url: str) -> bool:
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                return response.status == 200
        except OSError:
            return False

    try:
        for label, health, process in children:
            deadline = time.monotonic() + 60
            while not up(health):
                if process.poll() is not None or time.monotonic() > deadline:
                    print(
                        f"The {label} did not start. Is its port already in use? ({health})",
                        file=sys.stderr,
                    )
                    return 1
                time.sleep(0.2)
        settings = Settings.from_env(mode="http", esb_url=esb_url, mcp_urls=default_mcp_urls(local))
        port = _port(args, DEFAULT_WEB_PORT)
        logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
        print(f"\nBus and MCP servers are up. Console: http://localhost:{port}\n")
        uvicorn.run(create_web_app(settings), host=_host(args), port=port, log_level="info")
        return 0
    finally:
        for _, _, process in children:
            process.terminate()
        for _, _, process in children:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


# --- parser -----------------------------------------------------------------------


def _listen(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--host", help=f"address to bind (default {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, help="port to bind")


def _databases(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--docker-db",
        action="store_true",
        help="keep the data in the PostgreSQL and MongoDB containers that "
        "`docker compose up -d --wait postgres mongo` starts",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agrisim", description="Simulated AI-led crop lending platform."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    demo = commands.add_parser("demo", help="run the nine scripted applications and print results")
    demo.add_argument(
        "--review",
        choices=("approve", "reject", "none"),
        default="approve",
        help="what the stand-in underwriter does with cases that need review",
    )
    demo.add_argument(
        "--keep",
        action="store_true",
        help="use the configured database, MongoDB and var folder instead of a throwaway run",
    )
    demo.set_defaults(run=cmd_demo)

    init = commands.add_parser("init", help="set up the stores and report what is ready")
    _databases(init)
    init.set_defaults(run=cmd_init)

    web = commands.add_parser("web", help="run the web console")
    _listen(web)
    _databases(web)
    web.set_defaults(run=cmd_web)

    stack = commands.add_parser(
        "stack", help="run the bus, the MCP servers and the console as local processes"
    )
    _listen(stack)
    _databases(stack)
    stack.set_defaults(run=cmd_stack)

    serve = commands.add_parser("serve", help="run one simulated back-end service")
    kinds = serve.add_subparsers(dest="service", required=True)
    esb = kinds.add_parser("esb", help="the simulated enterprise service bus")
    _listen(esb)
    esb.set_defaults(run=cmd_serve_esb)
    mcp = kinds.add_parser("mcp", help="one MCP server")
    mcp.add_argument("name", choices=MCP_SERVERS)
    _listen(mcp)
    mcp.set_defaults(run=cmd_serve_mcp)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        # A store or a server that cannot be reached is a setup problem, and deserves
        # one clear line. Anything else is a bug and keeps its traceback.
        drivers = ("psycopg", "psycopg_pool", "pymongo", "httpx", "httpcore")
        from_a_driver = type(exc).__module__.split(".")[0] in drivers
        if not from_a_driver and not isinstance(exc, ConnectionError | TimeoutError):
            raise
        reason = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        # pymongo appends its settings and a description of every server it tried.
        reason = reason.split(" (configured timeouts", 1)[0].split(", Topology Description", 1)[0]
        print(f"agrisim: {reason}", file=sys.stderr)
        if getattr(args, "docker_db", False):
            print(
                "Are the two database containers up? Start them with:\n"
                "  docker compose up -d --wait postgres mongo",
                file=sys.stderr,
            )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
