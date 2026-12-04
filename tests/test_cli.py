"""The command line's database switch, held against the Compose file it relies on."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml

from agrisim import cli

COMPOSE = Path(__file__).resolve().parents[1] / "docker-compose.yml"


@pytest.mark.parametrize("command", ["init", "web", "stack"])
def test_docker_db_points_the_stores_at_the_two_containers(command):
    args = cli.build_parser().parse_args([command, "--docker-db"])
    environ: dict[str, str] = {}
    cli._use_docker_databases(args, environ)
    assert environ == {
        "AGRISIM_DATABASE_URL": cli.DOCKER_DATABASE_URL,
        "AGRISIM_MONGO_URL": cli.DOCKER_MONGO_URL,
    }


def test_docker_db_leaves_an_address_that_is_already_set():
    args = cli.build_parser().parse_args(["stack", "--docker-db"])
    environ = {"AGRISIM_MONGO_URL": "mongodb://elsewhere:27017"}
    cli._use_docker_databases(args, environ)
    assert environ["AGRISIM_MONGO_URL"] == "mongodb://elsewhere:27017"
    assert environ["AGRISIM_DATABASE_URL"] == cli.DOCKER_DATABASE_URL


def test_without_the_switch_nothing_is_set():
    args = cli.build_parser().parse_args(["stack"])
    environ: dict[str, str] = {}
    cli._use_docker_databases(args, environ)
    assert environ == {}


def _host_port(service: dict, inside: int) -> int:
    """The port on this machine that Compose maps to the container's `inside` port."""
    for mapping in service["ports"]:
        *_, outside, target = str(mapping).split(":")
        if int(target) == inside:
            return int(outside)
    raise AssertionError(f"port {inside} is not published")


def test_the_compose_file_publishes_what_docker_db_expects():
    services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]

    postgres, wanted = services["postgres"], urlsplit(cli.DOCKER_DATABASE_URL)
    assert wanted.port == _host_port(postgres, 5432)
    assert wanted.username == postgres["environment"]["POSTGRES_USER"]
    assert wanted.password == postgres["environment"]["POSTGRES_PASSWORD"]
    assert wanted.path.lstrip("/") == postgres["environment"]["POSTGRES_DB"]
    assert "pgvector" in postgres["image"]

    mongo = services["mongo"]
    assert urlsplit(cli.DOCKER_MONGO_URL).port == _host_port(mongo, 27017)
    assert mongo["image"].startswith("mongo:")

    # Both must report healthy for `docker compose up --wait` and for the console's start.
    for name in ("postgres", "mongo"):
        assert services[name]["healthcheck"]["test"], name
        assert services["web"]["depends_on"][name] == {"condition": "service_healthy"}


@pytest.mark.parametrize("switch", [["--docker-db"], []])
def test_a_database_that_does_not_answer_gets_one_line_and_a_way_to_start_it(
    monkeypatch, capsys, switch
):
    async def no_database(settings):
        raise ConnectionError(
            "MongoDB did not answer within 60 s: 127.0.0.1:27020: [Errno 111] Connection refused"
            " (configured timeouts: socketTimeoutMS: 20000.0ms), Timeout: 5.0s,"
            " Topology Description: <TopologyDescription id: 1, servers: []>"
        )

    monkeypatch.setenv("AGRISIM_DATABASE_URL", cli.DOCKER_DATABASE_URL)
    monkeypatch.setenv("AGRISIM_MONGO_URL", cli.DOCKER_MONGO_URL)
    monkeypatch.setattr(cli, "_init", no_database)

    assert cli.main(["init", *switch]) == 1
    said = capsys.readouterr().err
    first, _, rest = said.partition("\n")
    assert first == (
        "agrisim: MongoDB did not answer within 60 s: 127.0.0.1:27020: "
        "[Errno 111] Connection refused"
    )
    assert "Topology" not in said
    assert ("docker compose up -d --wait postgres mongo" in said) is bool(switch)
