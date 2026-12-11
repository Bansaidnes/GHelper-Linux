"""--status output and the CLI's name checks."""
import json

from ghelper_linux import __main__ as cli
from ghelper_linux import status


def test_status_text_leaves_out_what_isnt_there():
    st = {"version": "1", "model": "GU605", "mode_name": "Turbo", "gpu_mode": "eco", "charge_limit": 80,
          "refresh_hz": None, "cpu_temp": 50, "gpu_temp": None, "battery_pct": 90, "battery_w": -12.5,
          "on_battery": True}
    out = status.text(st)
    assert "GPU mode: Eco" in out and "Charge limit: 80%" in out and "Battery: 90%, -12.5 W (on battery)" in out
    assert "Refresh" not in out and "GPU:" not in out


def test_status_json_is_one_object(monkeypatch):
    monkeypatch.setattr(status, "collect", lambda ctl=None: {"mode": "balanced"})
    assert json.loads(status.render(True)) == {"mode": "balanced"}


def test_unknown_action_and_window_exit_2(capsys):
    assert cli.main(["--action", "nope"]) == 2
    assert "unknown action" in capsys.readouterr().err
    assert cli.main(["--open", "nope"]) == 2
    assert "unknown window" in capsys.readouterr().err


def test_charge_full_is_an_operation():
    a = cli.build_parser().parse_args(["--charge-full"])
    assert cli.ops_of(a) == [("charge_full", "toggle")]


def test_new_actions_can_be_bound():
    from types import SimpleNamespace
    from ghelper_linux import hotkeys
    slash = SimpleNamespace(is_ally=False, is_duo=False, is_slash=True, is_anime_matrix=False, name="GU605")
    plain = SimpleNamespace(is_ally=False, is_duo=False, is_slash=False, is_anime_matrix=False, name="FA507")
    ids = lambda m: [i for i, _ in hotkeys.combo_actions("m4", m)]  # noqa: E731
    assert "matrix_brightness" in ids(slash) and "camera" in ids(slash)
    assert "matrix_brightness" not in ids(plain)
