"""Refuse ambiguous or incomplete Orca manager identities before changing a worker."""

import json

import pytest

from tests.integration.launch.helpers import declare, launch, machine, target
from tests.integration.launch.test_manager_route import LOCAL_ID, PAIRED_ID, orca


@pytest.mark.parametrize(
    ("address", "incomplete"),
    [("Reviewer", {"id": PAIRED_ID}), (PAIRED_ID, {"name": "Reviewer"})],
    ids=["missing-name", "missing-id"],
)
def test_incomplete_local_identity_never_hands_the_route_to_a_paired_bot(
    tmp_path, address, incomplete
):
    """A local row missing the requested field could be the manager."""
    world = machine(tmp_path)
    plots = declare(tmp_path / "plots-declared", "example-app", "committed", commit="allow")
    repo = target(tmp_path / "repo")
    manager = {"name": "Reviewer", "id": PAIRED_ID}
    local = {"rows": [incomplete, manager | {"server": {"on": "laptop"}}]}
    bots = orca(tmp_path, plots, local=local, laptop={"rows": [manager]})
    result = launch(
        world,
        str(repo),
        "example-app",
        "example-app-worker",
        "--managed-by",
        f"bot:{address}",
        ok=None,
        **bots,
    )
    assert result.returncode != 0
    refusal = f"--managed-by bot:{address}: Orca did not list its bots: unreadable_reply"
    assert refusal in result.stderr
    assert not (repo / ".worktrees/example-app-worker").exists()


def test_redispatch_refuses_a_name_and_id_collision(tmp_path):
    world = machine(tmp_path)
    plots = declare(tmp_path / "plots-declared", "example-app", "committed", commit="allow")
    repo = target(tmp_path / "repo")
    manager = {"id": LOCAL_ID, "name": "Build | Manager"}
    args = (str(repo), "example-app", "example-app-worker")
    route = f"bot:{LOCAL_ID}"
    launch(world, *args, "--managed-by", route, **orca(tmp_path, plots, local={"rows": [manager]}))
    collision = {"id": PAIRED_ID, "name": LOCAL_ID}
    env = orca(tmp_path, plots, local={"rows": [manager, collision]})
    refused = launch(world, *args, "--redispatch", ok=None, **env)
    assert refused.returncode != 0 and "ambiguous bot address" in refused.stderr
    state = repo / ".git/worktrees/example-app-worker/slopmeister-config/state.json"
    assert json.loads(state.read_text())["manager_run"] == route
