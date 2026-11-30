def test_main_imports_and_registers_handlers():
    import main

    handlers = main.client.list_event_handlers()
    assert len(handlers) >= 7
    assert main.parse_args([]).nospam is False
    assert main.parse_args(["--nospam"]).nospam is True


def test_nospam_disables_freedom_reactions(monkeypatch):
    import asyncio
    import handlers.reactions as reactions
    from core import state
    from tests.fakes import FakeEvent

    called = []

    async def fake_call(*args, **kwargs):
        called.append(args)

    monkeypatch.setattr(reactions, "client", fake_call)

    state.NOSPAM = True
    asyncio.run(reactions.handle_freedom_reaction(FakeEvent("Да здравствует демократия!", private=False)))
    assert called == []

    state.NOSPAM = False
    asyncio.run(reactions.handle_freedom_reaction(FakeEvent("Да здравствует демократия!", private=False)))
    assert len(called) == 1


def test_tools_import():
    import tools.backfill_names  # noqa: F401
    import tools.getchatid  # noqa: F401
