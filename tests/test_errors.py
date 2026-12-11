import errno

from ghelper_linux import errors
from ghelper_linux.backend.asusd import AsusdError
from ghelper_linux.sysfs import SysfsError


def test_asusd_missing_says_how_to_start_it():
    e = AsusdError("asusd not reachable: The name xyz.ljones.Asusd was not provided by any .service files")
    text = errors.explain("Charge limit", e)
    assert text.startswith("Charge limit failed:\n")
    assert "systemctl enable --now asusd" in text


def test_dismissed_password_prompt_is_a_cancel_not_an_error():
    e = SysfsError("Error executing command as another user: Request dismissed")
    assert errors.explain("Panel overdrive", e) == "Panel overdrive: cancelled at the password prompt."
    assert errors.explain(None, e) == "Cancelled at the password prompt."


def test_permission_denied_points_at_the_system_files():
    for e in (PermissionError(errno.EACCES, "Permission denied"), SysfsError("write /sys/x: [Errno 13] Permission denied")):
        assert "system files" in errors.explain("Write", e)


def test_missing_helper_gives_the_setup_command():
    assert "--system" in errors.explain(None, SysfsError("Root helper not installed (run install.sh)"))


def test_unknown_errors_stay_as_they_are():
    assert errors.explain("Boost", RuntimeError("boom")) == "Boost failed:\nboom"
