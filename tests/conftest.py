import pytest

from tests.fakes import FakeChatPlatform, FakeStore


@pytest.fixture
def platform() -> FakeChatPlatform:
    return FakeChatPlatform()


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()
