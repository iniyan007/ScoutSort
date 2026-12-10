import pytest

from scoutsort.data import load_dataset
from scoutsort.engines import RuleEngine
from scoutsort.models import Need, Phase
from scoutsort.stages.orchestration import ScoutAgent


@pytest.fixture(scope="session")
def data():
    return load_dataset()


@pytest.fixture
def agent(data):
    return ScoutAgent(RuleEngine(), data)


@pytest.fixture
def search(agent):
    """Runs a search from a finished brief and returns the state."""
    def run(size=8, past=None, **need):
        state = agent.start("We need a midfielder", size)
        agent.revise(state, Need(**{"role": "midfielder", **need}))
        assert state.phase is Phase.READY
        return agent.run(state, past)
    return run


def by_name(candidates, name):
    return next((c for c in candidates if c.player.name == name), None)
