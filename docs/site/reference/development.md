---
title: Development
description: Run G-Helper Linux from source, test it against fixture laptops, and build these docs.
---

G-Helper Linux is a Python 3 program that uses PySide6 (Qt for Python) and dbus-python. The source is at [github.com/Bansaidnes/GHelper-Linux](https://github.com/Bansaidnes/GHelper-Linux). For the code layout, see [Architecture](reference/architecture.md).

## Run from source

Install PySide6 and dbus-python from your distribution. dbus-python is easier to get as a system package than to build with pip. Create a virtual environment that can see the system packages:

```bash
git clone https://github.com/Bansaidnes/GHelper-Linux.git
cd GHelper-Linux
python3 -m venv --system-site-packages .venv
.venv/bin/pip install pytest ruff
```

Then run the app from the checkout:

```bash
.venv/bin/python -m ghelper_linux
.venv/bin/python -m ghelper_linux --tray
.venv/bin/python -m ghelper_linux -v
```

Running from source does not install the root helper, the polkit policy or the udev rules. Run `bash install.sh` for those. The installed `ghelper-linux` command is a small script that sets `PYTHONPATH` to your checkout, so after the installer runs, your edits take effect the next time you start the app.

The Python requirement is 3.10 or newer. The dependencies are `PySide6>=6.5` and `dbus-python>=1.3`. Optional packages: numpy (audio analysis), python-evdev (sending custom keys), ryzenadj and MangoHud.

## Tests

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
```

The `offscreen` platform lets the Qt tests run without a display. The suite has about 400 tests. They use mocked D-Bus and subprocess output and fake sysfs trees, so they need no ASUS hardware.

| Test file | Covers |
| --- | --- |
| `test_model.py` | Model predicates and limits |
| `test_perf.py` | Modes, apply sequence, limits, fan curve helpers |
| `test_backends.py`, `test_sensors.py` | asusd, sysfs, sensors, GPU discovery |
| `test_helper.py` | The root helper allowlist (with `GHELPER_HELPER_TEST=1`) |
| `test_lighting.py` | Aura packets, layouts, LampArray |
| `test_matrix.py` | AniMe Matrix and Slash packets and geometry |
| `test_ally.py` | ROG Ally packets, FPS limit, Auto TDP |
| `test_peripherals.py` | The mouse protocol |
| `test_display.py`, `test_desktop.py` | EDID, colour profiles, desktop layers |
| `test_input.py`, `test_hid.py` | Hotkeys and the hidraw transport |
| `test_shell.py` | Tray, footer, updates, battery, CLI, overlay |
| `test_winconfig.py` | Import from Windows G-Helper |
| `test_simulate.py` | Every window builds for every fixture |

Many packet tests compare against byte sequences taken from the C# source of Windows G-Helper.

## Lint

```bash
.venv/bin/ruff check ghelper_linux tests
```

The line length is 120. The rules are a short list that catches real errors: syntax problems, undefined names, unused imports and unused variables. See `[tool.ruff]` in `pyproject.toml`.

## Simulate another laptop

`--simulate` runs the whole UI against a fake sysfs tree instead of your hardware:

```bash
.venv/bin/python -m ghelper_linux --simulate amd_ga403
```

The simulation:

- Sets `GHELPER_SYSFS_ROOT` to the fixture, so every sysfs read comes from the fixture.
- Goes offline (`GHELPER_OFFLINE=1`): no asusd, no cardwired, no network.
- Uses the generic desktop backend.
- Uses a throwaway config directory.
- Never calls the root helper. Writes that need it fail safely.
- Reads the Updates window data from `tests/fixtures/updates/GetPDBIOS.json`.

To save a screenshot of every window and exit:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m ghelper_linux --simulate ally_rc71l --shots /tmp/shots
```

The files are named `<fixture>-<window>.png`, for example `ally_rc71l-handheld.png`. The pictures in these docs come from this command.

### Fixtures

The fixtures are in `tests/fixtures/sysfs/`:

| Fixture | Laptop |
| --- | --- |
| `gu605cw` | ROG Zephyrus G16 GU605CW (Slash). The development laptop. |
| `gu605cw_mice` | The same, plus fake ASUS mice and a ROG Delta S headset with simulated firmware |
| `amd_ga403` | GA403 (AMD) |
| `ga402_anime` | GA402 with an AniMe Matrix |
| `strix_g634` | ROG Strix G634 |
| `amd_g513qy` | G513QY |
| `tuf_fa507` | TUF FA507 |
| `duo_gx650` | GX650 Duo |
| `ally_rc71l` | ROG Ally (RC71L) |
| `ally_xbox` | Xbox Ally |

You can also pass the path of a directory instead of a fixture name. To add a laptop, copy the layout of an existing fixture: `sys/`, and where needed `proc/` and `display/`.

### Environment variables

| Variable | Effect |
| --- | --- |
| `GHELPER_SYSFS_ROOT` | Re-roots sysfs and procfs paths under a fake tree. |
| `GHELPER_OFFLINE` | Turns off D-Bus and network access. |
| `GHELPER_DESKTOP` | Forces the desktop backend: `kde`, `gnome`, `niri`, `wlroots`, `x11`, `generic`. |
| `GHELPER_MODEL` | Overrides the DMI product name. |
| `GHELPER_DMI` | A JSON file with `product_name`, `bios_version`, `sys_vendor` and `chassis_type`. |
| `GHELPER_UPDATES_JSON` | A saved answer of the BIOS API, so the Updates window works offline. |
| `GHELPER_HELPER_TEST` | Lets the root helper use a fake root. Only for the helper tests. |

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and on every pull request. One job on Ubuntu with Python 3.12 does this:

1. Installs the system libraries for Qt offscreen and dbus-python.
2. Installs `pytest`, `ruff`, `PySide6` and `dbus-python` with pip.
3. Runs `ruff check ghelper_linux tests`.
4. Runs `python -m pytest -q` with `QT_QPA_PLATFORM=offscreen`.

The job has a 15 minute limit. Run the same two commands before you open a pull request.

`.github/workflows/appimage.yml` builds the AppImage in an Ubuntu 22.04 container whenever a release is published, renders every window of four fixture models from it, renders them again under X11 on Arch, Debian 12 and 13, Ubuntu 24.04 and Fedora, and attaches `GHelper-Linux-x86_64.AppImage` and its `.sha256` to the release. The in-app updater downloads that file, so a release without it can't update AppImage installs. It also puts the install and uninstall commands from `packaging/release-install.md` at the top of the release notes, unless they already have an `## Uninstall` heading. You can also start the workflow by hand from the Actions tab: the AppImage is then a workflow artifact.

## Contributing

There is no `CONTRIBUTING.md` yet. These points come from the docs README, the Not ported page and the CI job:

- Keep behavior in line with Windows G-Helper where a Linux interface exists. If it cannot be done, add an entry to `docs/NOT-PORTED.md`, which feeds [Not ported](reference/not-ported.md).
- Run the CI commands above before opening a pull request.
- Open issues and pull requests on GitHub. See [Logs and bug reports](troubleshooting/logs.md) for what an issue should contain.

## Build these docs

The pages are Markdown files under `docs/site/`. `docs/site/nav.json` is the sidebar. `docs/site/build.py` renders everything into one `pages.json`.

```bash
.venv/bin/pip install markdown pygments
.venv/bin/python docs/site/build.py --out /tmp/pages.json
```

The command prints one warning for every problem it finds: missing front matter, a broken link between pages, or a missing image. Fix those before you publish. See `docs/site/README.md` for the page format:

- Every page starts with front matter that has a `title` and a `description`.
- Use `##` and `###` headings only. The title is the main heading.
- Link pages by file path from the `docs/site` folder, for example `[GPU](features/gpu.md)`.
- Put pictures in `docs/site/shots/` and link them as `![text](shots/name.png)`.
- Callouts use `> [!NOTE]`, `> [!TIP]`, `> [!WARNING]` and `> [!CAUTION]`.

## Packaging

`packaging/aur/PKGBUILD` builds an Arch package from a release tarball. It is not published to the AUR yet. Build it locally with `makepkg -si` from that directory.

### AppImage

`packaging/appimage/build.sh` builds `dist/GHelper-Linux-x86_64.AppImage`. With Docker installed, build it on any distribution:

```bash
bash packaging/appimage/build.sh --docker
```

Without `--docker` the script must run on Ubuntu 22.04 (it installs its build tools with `apt`). It:

1. Takes Python 3.13 from [python-build-standalone](https://github.com/astral-sh/python-build-standalone) (pinned version and checksum).
2. Installs PySide6-Essentials, dbus-python, numpy and python-evdev with pip, then `trim_qt.py` deletes the Qt modules, plugins and libraries the app never loads (Qt Quick, QML, Designer and so on).
3. Bundles the xcb libraries the Qt X11 plugin needs and that GTK desktops lack (`libxcb-cursor` and others).
4. Copies the app, `install.sh`, the helper and the packaging files to `usr/share/ghelper-linux`, and builds the idle helper.
5. Packs it with `appimagetool`, which embeds the static AppImage runtime (no `libfuse2` needed).

Ubuntu 22.04 is the oldest base the PySide6 wheels support, so the AppImage needs glibc 2.35 or newer. Test a build without FUSE, in a container for example, with `APPIMAGE_EXTRACT_AND_RUN=1` and `--simulate PATH --shots DIR`.

Inside the AppImage, `APPIMAGE` points at the AppImage file. `services/appimage.py` uses it to set up the user files (it runs the bundled `install.sh --user` with `GHELPER_PYTHON` set to the bundled Python, so the launcher starts the AppImage), to copy the root files out of the mount for `pkexec install.sh --system`, and to replace the file on update.
