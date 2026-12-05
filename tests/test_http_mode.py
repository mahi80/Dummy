"""The split-out topology: bus and MCP servers as separate processes, reached over HTTP.

This is what Docker Compose runs, minus the containers: the same commands, the
same environment variables, real sockets.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from dataclasses import replace

import httpx
import pytest

from agrisim.config import MCP_SERVERS
from agrisim.platform import open_platform

pytestmark = pytest.mark.anyio


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def wait_for(url: str, process: subprocess.Popen, timeout: float = 40.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError(f"{process.args} exited with {process.returncode}")
        try:
            if httpx.get(url, timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise AssertionError(f"{url} did not come up")


@pytest.fixture(scope="module")
def services(tmp_path_factory):
    """Start `agrisim serve esb` and one `agrisim serve mcp <name>` per server."""
    var_dir = tmp_path_factory.mktemp("http-mode")
    esb_port = free_port()
    esb_url = f"http://127.0.0.1:{esb_port}"
    env = os.environ | {
        "AGRISIM_ESB_URL": esb_url,
        "AGRISIM_VAR_DIR": str(var_dir),
        "AGRISIM_EXTRA_CUSTOMERS": "0",
        "FASTMCP_LOG_LEVEL": "ERROR",
    }
    command = [sys.executable, "-m", "agrisim.cli", "serve"]
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    processes = [subprocess.Popen([*command, "esb", "--port", str(esb_port)], env=env, **quiet)]
    mcp_urls, health = {}, {}
    for name in MCP_SERVERS:
        port = free_port()
        mcp_urls[name] = f"http://127.0.0.1:{port}/mcp"
        health[name] = f"http://127.0.0.1:{port}/health"
        # Each server is told the one name it may be addressed by, as in Compose.
        named = env | {"AGRISIM_ALLOWED_HOSTS": f"mcp-{name}"}
        processes.append(
            subprocess.Popen([*command, "mcp", name, "--port", str(port)], env=named, **quiet)
        )
    try:
        wait_for(f"{esb_url}/health", processes[0])
        for name, process in zip(MCP_SERVERS, processes[1:], strict=True):
            wait_for(health[name], process)
        yield {"esb_url": esb_url, "mcp_urls": mcp_urls}
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            process.wait(timeout=10)


@pytest.fixture
def http_settings(settings, services):
    return replace(settings, mode="http", **services)


async def test_the_journey_runs_across_real_processes(http_settings):
    async with open_platform(http_settings) as platform:
        assert platform.world is None, "the synthetic world lives in the bus process"
        assert len(platform.gateway.tools) == 17
        applications = await platform.sim.persona_applications()

        green = await platform.runner.open_case(applications["green"])
        state = await platform.runner.run(green)
        assert (await platform.store.get_case(green))["status"] == "disbursed"
        assert state["loan"]["loan_id"].startswith("LN-")
        assert len(await platform.sim.bus_audit(green)) == 12
        assert (await platform.sim.summary())["loans_disbursed"] == 1

        outage = await platform.runner.open_case(applications["rail-down"])
        state = await platform.runner.run(outage)
        assert state["data_gaps"] == ["land records"] and state["waiting"]

        declined = await platform.runner.open_case(applications["decline-watchlist"])
        await platform.runner.run(declined)
        assert (await platform.store.get_case(declined))["status"] == "declined"


async def test_a_fault_set_through_the_console_client_reaches_the_bus_process(http_settings):
    async with open_platform(http_settings) as platform:
        try:
            await platform.sim.set_faults(
                {"bureau.report.get.v1": {"latency_ms": 0, "fail_rate": 1.0, "status": 503}}
            )
            applications = await platform.sim.persona_applications()
            case_id = await platform.runner.open_case(applications["green-capped"])
            state = await platform.runner.run(case_id)
            assert state["data_gaps"] == ["credit bureau"] and state["waiting"]
        finally:
            await platform.sim.set_faults({})


def test_an_mcp_server_answers_only_to_its_own_name(services):
    url = services["mcp_urls"]["core-banking"]
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    headers = {"Accept": "application/json, text/event-stream"}
    as_named = httpx.post(url, json=body, headers=headers | {"Host": "mcp-core-banking:9102"})
    assert as_named.status_code == 200
    as_stranger = httpx.post(url, json=body, headers=headers | {"Host": "evil.example"})
    assert as_stranger.status_code == 421
    from_a_web_page = httpx.post(
        url, json=body, headers=headers | {"Origin": "https://evil.example"}
    )
    assert from_a_web_page.status_code == 403


async def test_a_server_that_dies_is_retried_and_reconnected_to_when_it_returns(
    http_settings, services
):
    """Kill one MCP server mid-run: its reads become a gap. Bring it back: no restart needed."""
    port = free_port()
    env = os.environ | {
        "AGRISIM_ESB_URL": services["esb_url"],
        "AGRISIM_EXTRA_CUSTOMERS": "0",
        "FASTMCP_LOG_LEVEL": "ERROR",
    }
    command = [sys.executable, "-m", "agrisim.cli", "serve", "mcp", "credit-data"]
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}

    def start() -> subprocess.Popen:
        process = subprocess.Popen([*command, "--port", str(port)], env=env, **quiet)
        wait_for(f"http://127.0.0.1:{port}/health", process)
        return process

    own = http_settings.mcp_urls | {"credit-data": f"http://127.0.0.1:{port}/mcp"}
    settings = replace(http_settings, mcp_urls=own, tool_timeout_s=3)
    server = start()
    try:
        async with open_platform(settings) as platform:
            applications = await platform.sim.persona_applications()

            server.terminate()
            server.wait(timeout=10)
            down = await platform.runner.open_case(applications["green"])
            state = await platform.runner.run(down)
            assert state["data_gaps"] == ["credit bureau"] and state["waiting"]
            attempts = [
                record["summary"]
                for record in await platform.store.audit_trail(down)
                if "get_bureau_report" in record["summary"]
            ]
            failed = "credit-data.get_bureau_report failed: MCP-UNREACHABLE"
            assert attempts == [
                f"{failed} (attempt 1 of 3, trying again)",
                f"{failed} (attempt 2 of 3, trying again)",
                f"{failed} (attempt 3 of 3, giving up)",
            ]

            server = start()
            back = await platform.runner.open_case(applications["green"])
            state = await platform.runner.run(back)
            assert state["data_gaps"] == []
            assert (await platform.store.get_case(back))["status"] == "disbursed"
    finally:
        server.terminate()
        server.wait(timeout=10)
