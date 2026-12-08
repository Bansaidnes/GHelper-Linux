"""The in-app updater against throwaway git repositories: an 'origin' with release tags and a clone installed from it."""
import os
import subprocess
from pathlib import Path

import pytest

from ghelper_linux.services import self_update as su

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def run(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          env=ENV).stdout.strip()


def commit(repo: Path, path: str, text: str, msg: str):
    f = repo / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    run(repo, "add", "-A")
    run(repo, "commit", "-q", "-m", msg)


@pytest.fixture
def repos(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", ENV)       # self_update's git calls see the test identity and no user config
    origin = tmp_path / "origin"
    origin.mkdir()
    run(origin, "init", "-q", "-b", "main")
    commit(origin, "install.sh", "echo install\n", "first")
    commit(origin, "ghelper_linux/__init__.py", '__version__ = "0.2.0"\n', "0.2.0")
    run(origin, "tag", "-a", "v0.2.0", "-m", "0.2.0")
    clone = tmp_path / "clone"
    run(tmp_path, "clone", "-q", str(origin), str(clone))
    return origin, clone


def release(origin, version, path="ghelper_linux/__init__.py", text=None):
    commit(origin, path, text or f'__version__ = "{version}"\n', version)
    run(origin, "tag", "-a", f"v{version}", "-m", version)


def test_fast_forwards_main_to_the_release(repos):
    origin, clone = repos
    release(origin, "0.2.1")
    commit(origin, "notes.txt", "after the release\n", "work after 0.2.1")   # main moves on past the tag
    res = su.update_git(clone, "0.2.1")
    assert res.updated and res.tag == "v0.2.1" and not res.needs_system
    assert run(clone, "rev-parse", "HEAD") == run(origin, "rev-parse", "v0.2.1^{commit}")
    assert run(clone, "symbolic-ref", "--short", "HEAD") == "main"          # still on the branch
    assert not (clone / "notes.txt").exists()


def test_helper_change_needs_the_system_step(repos):
    origin, clone = repos
    release(origin, "0.2.1", "helper/ghelper-linux-helper", "#!/usr/bin/env python3\n")
    res = su.update_git(clone, "v0.2.1")
    assert res.needs_system and "helper/ghelper-linux-helper" in res.changed
    assert su.system_install_cmd(clone)[:2] == ["pkexec", "/bin/bash"]
    assert su.system_install_cmd(clone)[-1] == "--system"


def test_refuses_a_checkout_with_local_changes(repos):
    origin, clone = repos
    release(origin, "0.2.1")
    (clone / "install.sh").write_text("echo edited\n")
    assert su.status(clone).reason
    with pytest.raises(su.UpdateError, match="not committed"):
        su.update_git(clone, "0.2.1")
    assert (clone / "install.sh").read_text() == "echo edited\n"            # nothing touched


def test_refuses_a_checkout_that_diverged(repos):
    origin, clone = repos
    release(origin, "0.2.1")
    commit(clone, "mine.txt", "local work\n", "local commit")
    head = run(clone, "rev-parse", "HEAD")
    with pytest.raises(su.UpdateError, match="commits that are not in v0.2.1"):
        su.update_git(clone, "0.2.1")
    assert run(clone, "rev-parse", "HEAD") == head


def test_already_at_or_past_the_release(repos):
    origin, clone = repos
    commit(clone, "dev.txt", "ahead\n", "development past v0.2.0")
    res = su.update_git(clone, "0.2.0")
    assert not res.updated


def test_detached_checkout_moves_to_the_tag(repos):
    origin, clone = repos
    run(clone, "checkout", "-q", "v0.2.0")
    release(origin, "0.2.1")
    res = su.update_git(clone, "0.2.1")
    assert res.updated and run(clone, "describe", "--tags", "--exact-match") == "v0.2.1"


def test_missing_tag(repos):
    _origin, clone = repos
    with pytest.raises(su.UpdateError, match="v9.9.9 was not found"):
        su.update_git(clone, "9.9.9")


def test_install_kinds(tmp_path, repos):
    _origin, clone = repos
    assert su.status(clone).kind == "git"
    assert su.status(tmp_path / "nothing").kind == "other"
    assert su.status(Path("/usr/lib/python3/site-packages")).kind == "package"


def test_restart_waits_for_the_old_process():
    import threading
    import time
    p = subprocess.Popen(["sleep", "1"])
    threading.Thread(target=p.wait, daemon=True).start()     # reap it, as the session does for the real app
    cmd = su.restart_cmd(p.pid)
    script = cmd[2].rsplit("; exec ", 1)[0] + "; echo started"
    t = time.monotonic()
    out = subprocess.run(["/bin/sh", "-c", script], capture_output=True, text=True, timeout=20)
    took = time.monotonic() - t
    assert out.stdout.strip() == "started" and 0.8 <= took < 5, took
