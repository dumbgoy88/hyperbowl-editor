from hbeditor.views.workflow import game_environment


def test_game_environment(monkeypatch):
    monkeypatch.delenv("APPIMAGE", raising=False)
    monkeypatch.delenv("APPDIR", raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/bundle/lib")
    monkeypatch.setenv("QT_PLUGIN_PATH", "/bundle/plugins")
    monkeypatch.setenv("WINEPREFIX", "/game/prefix")
    assert game_environment() is None
    monkeypatch.setenv("APPDIR", "/bundle")
    env = game_environment()
    assert env["WINEPREFIX"] == "/game/prefix"
    assert {"APPDIR", "LD_LIBRARY_PATH", "QT_PLUGIN_PATH"}.isdisjoint(env)
