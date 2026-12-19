"""Desktop interface for the Scrap Mechanic Patch Manager."""

import json
import os
from pathlib import Path
import shlex
import sys

from PySide6.QtCore import QProcess, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from manager_update import VERSION, identity, report_ready, running_image
from patch_manager import BULLET_EXPERIMENTS, BULLET_PROFILES, MCP, NOCLIP, WORLD_MCP
from patch_manager_config import APP_ID, Settings, config_path
from patch_sources import catalog, subscriptions


MANAGER = Path(__file__).with_name("patch_manager.py").resolve()
UPDATER = MANAGER.with_name("manager_update.py")
MCP_CLIENTS = {
    "Codex": ["codex", "mcp", "add"],
    "Claude Code": ["claude", "mcp", "add", "--scope", "user", "--transport", "stdio"],
}
DEFAULT_KEY = "V"
KEY_NAMES = [*("ABCDEFGHIJKLMNOPQRSTUVWXYZ"), *(f"F{i}" for i in range(1, 13))]
STYLE = """
QWidget { background: #181a1b; color: #f1eee8; font-size: 14px; }
QFrame#panel { background: #222526; border: 1px solid #373b3c; border-radius: 12px; }
QFrame#divider { background: #373b3c; }
QLabel { background: transparent; }
QLabel#title { font-size: 29px; font-weight: 700; }
QLabel#section, QLabel#patchTitle { font-size: 16px; font-weight: 650; }
QLabel#secondary, QLabel#message { color: #acb0af; font-size: 13px; }
QLabel#error { color: #ffb3a7; font-size: 13px; }
QLabel#state { border-radius: 7px; padding: 5px 9px; font-size: 12px; font-weight: 650; }
QLabel#state[kind="enabled"] { background: #2c4436; color: #b2e7c6; }
QLabel#state[kind="disabled"] { background: #343839; color: #d2d5d3; }
QLabel#state[kind="error"] { background: #513632; color: #ffc2b9; }
QLabel#state[kind="idle"] { background: #343839; color: #d2d5d3; }
QComboBox, QLineEdit, QPushButton {
    border: 1px solid #474c4d; border-radius: 8px; padding: 7px 12px;
    min-height: 20px;
}
QComboBox, QLineEdit { background: #191b1c; selection-background-color: #8c5838; }
QPushButton { background: #2c3031; font-weight: 600; }
QPushButton:hover { background: #383d3e; }
QLineEdit:focus, QPushButton:focus { border-color: #f3ad76; }
QPushButton[primary="true"] { background: #f3ad76; border-color: #f3ad76; color: #251a13; }
QPushButton[primary="true"]:hover { background: #ffc294; }
QPushButton:disabled, QPushButton[primary="true"]:disabled, QLineEdit:disabled {
    background: #282b2c; color: #989c9b; border-color: #3c4142;
}
QPushButton#configLink { border-color: transparent; background: transparent; color: #f3ad76; }
QPushButton#configLink:hover { background: #2c3031; }
QPushButton#configLink:focus { border-color: #f3ad76; }
"""


def mcp_setup_command(patch, client):
    action = {MCP: "mcp", WORLD_MCP: "world-mcp"}[patch]
    appimage = os.environ.get("APPIMAGE")
    if appimage:
        launch = [appimage, f"--{action}"]
    else:
        project = MANAGER.parent.parent / "patches" / patch
        launch = ["uv", "run", "--project", str(project), "python", str(MANAGER), action]
    if patch == MCP:
        launch.append("serve")
    return shlex.join([*MCP_CLIENTS[client], patch, "--", *launch])


def refresh_style(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def label(text, name=None):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        widget.setObjectName(name)
    return widget


class PatchRow(QWidget):
    def __init__(self, name, description):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        copy = QVBoxLayout()
        copy.setSpacing(4)
        copy.addWidget(label(name, "patchTitle"))
        summary = label(description, "secondary")
        summary.setWordWrap(True)
        copy.addWidget(summary)
        self.detail = label("", "secondary")
        self.detail.setWordWrap(True)
        self.detail.hide()
        copy.addWidget(self.detail)
        self.versions_button = QPushButton("Versions…")
        self.versions_button.setAccessibleName(f"Choose a version of {name}")
        self.versions_button.setToolTip("Choose any release listed by this patch source")
        copy.addWidget(self.versions_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addLayout(copy, 1)

        actions = QVBoxLayout()
        actions.setSpacing(5)
        self.state = label("Waiting", "state")
        self.state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        actions.addWidget(self.state)
        self.button = QPushButton("Enable")
        self.button.setAccessibleName(f"Enable {name}")
        self.button.setMinimumWidth(100)
        self.button.setEnabled(False)
        self.name = name
        self.copy_layout = copy
        actions.addWidget(self.button)
        self.update_button = QPushButton("Update")
        self.rollback_button = QPushButton("Roll back")
        actions.addWidget(self.update_button)
        actions.addWidget(self.rollback_button)
        layout.addLayout(actions)

    def update_status(self, result, has_path, busy, error=None):
        if not has_path:
            state, kind = "Choose path", "idle"
        elif not result:
            state, kind = ("Checking…" if busy else "Unknown"), "idle"
        elif "error" in result:
            state, kind = "Unavailable", "error"
            error = result["error"]
        else:
            enabled = result["enabled"]
            state, kind = ("Enabled", "enabled") if enabled else ("Disabled", "disabled")
            error = error or result.get("native_settings_error")
        if result and result.get("version"):
            state += f" · {result['version']}"

        self.state.setText(state)
        self.state.setProperty("kind", kind)
        refresh_style(self.state)
        self.detail.setObjectName("error" if error else "secondary")
        self.detail.setText(error or "")
        self.detail.setVisible(bool(error))
        refresh_style(self.detail)

        action = "Disable" if kind == "enabled" else "Enable"
        self.button.setText(action)
        self.button.setAccessibleName(f"{action} {self.name}")
        self.button.setProperty("primary", kind == "disabled")
        downloadable = bool(result and result.get("update_available"))
        needs_package = bool(result and result.get("version") is None and kind == "disabled")
        needs_recovery = bool(result and result.get("error", "").startswith("Update recovery pending."))
        self.button.setEnabled(not busy and not needs_package and kind in ("enabled", "disabled"))
        refresh_style(self.button)
        self.update_button.setVisible(downloadable or needs_package or needs_recovery)
        self.update_button.setEnabled(not busy and has_path)
        self.update_button.setText(
            f"Update to {result['available_version']}" if downloadable else "Download" if needs_package else "Update"
        )
        self.rollback_button.setVisible(bool(result and result.get("can_rollback")))
        self.rollback_button.setEnabled(not busy and has_path)
        self.versions_button.setEnabled(not busy and has_path and not needs_recovery)


class PatchManagerWindow(QWidget):
    def __init__(self, settings_file=None):
        super().__init__()
        self.settings_file = settings_file if settings_file is not None else config_path()
        self.results = {}
        self.action_error = {}
        self.command = None
        self.close_when_done = False
        self.patches = catalog()
        self.setWindowTitle(f"Scrap Mechanic Patch Manager {VERSION}")
        self.manager_release = None
        self.image_id = None
        self.image = running_image()
        self.manager_check = QProcess(self)
        self.manager_check.finished.connect(self.checked_manager)
        self.manager_check.errorOccurred.connect(self.manager_check_failed)
        self.setMinimumWidth(650)
        self.resize(820, 585)
        self.setStyleSheet(STYLE)

        self.process = QProcess(self)
        self.process.finished.connect(self.finish)
        self.process.errorOccurred.connect(self.process_error)
        self.path_timer = QTimer(self)
        self.path_timer.setSingleShot(True)
        self.path_timer.setInterval(450)
        self.path_timer.timeout.connect(self.refresh)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 23, 28, 20)
        layout.setSpacing(16)
        heading = QHBoxLayout()
        heading.addWidget(label("Patch Manager", "title"), 1)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setToolTip("Discover new patches and refresh local status")
        self.refresh_button.clicked.connect(lambda: self.run("refresh"))
        heading.addWidget(self.refresh_button)
        self.check_button = QPushButton("Check updates")
        self.check_button.clicked.connect(self.check_updates)
        heading.addWidget(self.check_button)
        self.sources_button = QPushButton("Patch sources…")
        self.sources_button.clicked.connect(self.edit_sources)
        heading.addWidget(self.sources_button)
        layout.addLayout(heading)

        self.manager_banner = QWidget()
        banner = QHBoxLayout(self.manager_banner)
        banner.setContentsMargins(0, 0, 0, 0)
        self.manager_info = label("", "secondary")
        self.manager_info.setWordWrap(True)
        banner.addWidget(self.manager_info, 1)
        self.manager_button = QPushButton("Update and restart")
        self.manager_button.setProperty("primary", True)
        self.manager_button.clicked.connect(self.update_manager)
        self.manager_button.setToolTip("Replace this AppImage and keep the previous version beside it")
        banner.addWidget(self.manager_button)
        self.manager_banner.hide()
        layout.addWidget(self.manager_banner)

        paths, paths_layout = self.panel("Paths")
        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(9)
        self.fields = {}
        self.browse_buttons = []
        for row, (key, name, placeholder) in enumerate((
            ("game", "Game installation", "Folder containing Release/ScrapMechanic.exe"),
            ("user_data", "User data", "Folder named User_<Steam ID>"),
        )):
            field = QLineEdit()
            field.setAccessibleName(name)
            field.setPlaceholderText(placeholder)
            field.textChanged.connect(self.path_changed)
            field.returnPressed.connect(self.refresh)
            browse = QPushButton("Browse…")
            browse.setAccessibleName(f"Browse for {name.lower()}")
            browse.clicked.connect(lambda checked=False, key=key: self.browse(key))
            form.addWidget(label(name), row, 0)
            form.addWidget(field, row, 1)
            form.addWidget(browse, row, 2)
            self.fields[key] = field
            self.browse_buttons.append(browse)
        form.setColumnStretch(1, 1)
        paths_layout.addLayout(form)
        layout.addWidget(paths)

        patches, self.patches_layout = self.panel("Patches")
        scroll = QScrollArea()
        self.patch_scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(patches)
        layout.addWidget(scroll, 1)
        self.build_patch_rows()
        layout.addWidget(label("Close Scrap Mechanic before changing patches.", "secondary"))

        footer = QHBoxLayout()
        self.message = label("", "message")
        self.message.setWordWrap(True)
        footer.addWidget(self.message, 1)
        open_config = QPushButton("Open config folder")
        open_config.setObjectName("configLink")
        open_config.setToolTip(str(self.settings_file.parent))
        open_config.clicked.connect(self.open_config)
        footer.addWidget(open_config)
        layout.addLayout(footer)

        self.saved_settings = Settings()
        try:
            self.saved_settings = Settings.read(self.settings_file)
        except (OSError, ValueError) as error:
            self.show_message(f"Could not read config. {error}", error=True)
        for key, field in self.fields.items():
            field.blockSignals(True)
            field.setText(getattr(self.saved_settings, key))
            field.setToolTip(field.text())
            field.blockSignals(False)
        self.render()
        QTimer.singleShot(0, lambda: self.run("refresh"))
        if self.image:
            try:
                self.image_id = identity(self.image)
            except (OSError, ValueError) as error:
                self.manager_notice(f"Manager updates unavailable. {error}")
            else:
                self.check_manager(manual=False)

    def manager_notice(self, text, release=None):
        self.manager_release = release
        self.manager_info.setTextFormat(Qt.TextFormat.PlainText)
        self.manager_info.setText(text)
        self.manager_button.setVisible(release is not None)
        self.manager_banner.setVisible(bool(text))

    def check_updates(self):
        if self.image_id:
            self.check_manager(manual=True)
        settings = self.current_settings()
        if settings.game or settings.user_data:
            self.run("check")

    def check_manager(self, manual):
        self.manual_manager_check = manual
        if self.manager_check.state() != QProcess.ProcessState.NotRunning:
            return
        self.manager_notice("Checking for a manager update…" if manual else "")
        self.manager_check.start(sys.executable, [str(UPDATER), "check"])

    def manager_check_failed(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.manager_notice(f"Could not check the manager. {self.manager_check.errorString()}")

    def checked_manager(self):
        try:
            result = json.loads(bytes(self.manager_check.readAllStandardOutput()))
        except ValueError:
            result = {"error": "Invalid response from the updater."}
        if result.get("error"):
            if self.manual_manager_check:
                self.manager_notice(f"Manager update check failed. {result['error']}")
        elif release := result.get("release"):
            self.manager_notice(f"Patch Manager {release['version']} is available. Installed version {VERSION}.",
                                release)
        elif self.manual_manager_check:
            self.manager_notice(f"Patch Manager {VERSION} is up to date.")

    def update_manager(self):
        release = self.manager_release
        if not release or self.command is not None or self.save_paths() != self.saved_settings:
            return
        self.path_timer.stop()
        self.command = ("manager-update", None)
        self.render()
        self.show_message("Downloading and verifying Patch Manager. It will restart automatically…")
        self.process.start(sys.executable, [str(UPDATER), "install", self.image_id,
                                            release["version"], release["sha256"]])

    def build_patch_rows(self):
        patches_layout = self.patches_layout
        while patches_layout.count() > 1:
            patches_layout.takeAt(1).widget().deleteLater()
        self.rows = {}
        self.bullet_profile = None
        for index, (patch, entry) in enumerate(self.patches.items()):
            if index:
                divider = QFrame()
                divider.setObjectName("divider")
                divider.setFixedHeight(1)
                patches_layout.addWidget(divider)
            row = PatchRow(entry["name"], entry["description"])
            row.versions_button.setVisible(bool(entry["source"]))
            row.button.clicked.connect(lambda checked=False, patch=patch: self.toggle(patch))
            row.update_button.clicked.connect(lambda checked=False, patch=patch: self.run("update", patch))
            row.rollback_button.clicked.connect(lambda checked=False, patch=patch: self.run("rollback", patch))
            row.versions_button.clicked.connect(lambda checked=False, patch=patch: self.run("versions", patch))
            self.rows[patch] = row
            if patch in (MCP, WORLD_MCP):
                buttons = QHBoxLayout()
                setup = QPushButton("Copy setup")
                setup.setAccessibleName(f"Copy setup command for {row.name}")
                setup.setToolTip("Copy a terminal command for Codex or Claude Code")
                menu = QMenu(setup)
                for client in MCP_CLIENTS:
                    menu.addAction(client).triggered.connect(
                        lambda checked=False, patch=patch, client=client: self.copy_mcp_setup(patch, client)
                    )
                setup.setMenu(menu)
                buttons.addWidget(setup)
                if patch == WORLD_MCP:
                    studio = QPushButton("Open World Studio")
                    studio.clicked.connect(self.open_studio)
                    buttons.addWidget(studio)
                    preview = QPushButton("Open live plan…")
                    preview.clicked.connect(self.open_world_plan)
                    buttons.addWidget(preview)
                buttons.addStretch()
                row.copy_layout.addLayout(buttons)
            elif patch == NOCLIP:
                key_row = QHBoxLayout()
                key_row.addWidget(label("Toggle key", "secondary"))
                self.noclip_key = QComboBox()
                self.noclip_key.setAccessibleName("Noclip toggle key")
                self.noclip_key.addItems(KEY_NAMES)
                self.noclip_key.setCurrentText(DEFAULT_KEY)
                self.noclip_key.currentTextChanged.connect(self.change_noclip_key)
                key_row.addWidget(self.noclip_key)
                key_row.addStretch()
                row.copy_layout.addLayout(key_row)
            elif patch == BULLET_EXPERIMENTS:
                profile_row = QHBoxLayout()
                profile_row.addWidget(label("Profile on next game launch", "secondary"))
                self.bullet_profile = QComboBox()
                self.bullet_profile.setAccessibleName("Bullet profile on next game launch")
                for key, title in BULLET_PROFILES.items():
                    self.bullet_profile.addItem(title, key)
                self.bullet_profile.currentIndexChanged.connect(self.change_bullet_profile)
                profile_row.addWidget(self.bullet_profile)
                profile_row.addStretch()
                row.copy_layout.addLayout(profile_row)
            patches_layout.addWidget(row)

    def edit_sources(self):
        choices = {"Add a patch or catalog": None, "Manage catalogs…": "catalogs"}
        choices.update({f"{entry['name']} ({patch})": patch for patch, entry in self.patches.items()})
        choice, accepted = QInputDialog.getItem(self, "Patch sources", "Choose a source", list(choices), editable=False)
        if not accepted:
            return
        patch = choices[choice]
        if choice == "Manage catalogs…":
            options = {("Resume" if item.get("paused") else "Pause") + "  ·  " + url: url
                       for url, item in subscriptions().items()}
            choice, accepted = QInputDialog.getItem(
                self, "Manage catalogs", "Pause or resume discovery. Existing patches stay listed.",
                list(options), editable=False
            )
            if accepted:
                self.source_command("pause-catalog" if choice.startswith("Pause") else "add-source", options[choice])
            return
        current = (self.patches[patch]["source"] or "") if patch else ""
        prompt = "Manifest URL" if patch else "Manifest or catalog URL"
        source, accepted = QInputDialog.getText(
            self, "Patch source", prompt + " from a publisher you trust", text=current
        )
        if accepted and source.strip():
            self.source_command("add-source", source.strip(), patch)

    def source_command(self, action, source, patch=None):
        args = [action, source]
        if patch:
            args.extend(["--patch", patch])
        self.command = (action, patch)
        self.render()
        self.process.start(sys.executable, [str(MANAGER), *args])

    def reload_catalog(self):
        patches = catalog()
        if self.patches != patches:
            self.patches = patches
            self.build_patch_rows()

    @staticmethod
    def panel(title):
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(17, 14, 17, 15)
        layout.setSpacing(13)
        layout.addWidget(label(title, "section"))
        return panel, layout

    def current_settings(self):
        values = {}
        for key, field in self.fields.items():
            path = field.text().strip()
            values[key] = os.path.abspath(os.path.expanduser(path)) if path else ""
        return Settings(**values)

    def save_paths(self):
        settings = self.current_settings()
        if settings != self.saved_settings:
            try:
                settings.write(self.settings_file)
            except OSError as error:
                self.show_message(f"Could not save paths. {error}", error=True)
            else:
                self.saved_settings = settings
                self.show_message("Paths saved.")
        return settings

    def path_changed(self):
        for field in self.fields.values():
            field.setToolTip(field.text())
        self.results.clear()
        self.action_error.clear()
        self.render()
        self.path_timer.start()

    def browse(self, key):
        value = getattr(self.current_settings(), key)
        initial = Path(value) if value else Path.home()
        if not initial.is_dir():
            initial = Path.home()
        selected = QFileDialog.getExistingDirectory(
            self, f"Choose {self.fields[key].accessibleName().lower()}", str(initial)
        )
        if selected:
            self.fields[key].setText(selected)
            self.refresh()

    def show_message(self, text, error=False):
        self.message.setObjectName("error" if error else "message")
        self.message.setText(text)
        refresh_style(self.message)

    def copy_mcp_setup(self, patch, client):
        if self.save_paths() != self.saved_settings:
            return
        QApplication.clipboard().setText(mcp_setup_command(patch, client))
        self.show_message(f"Copied setup for {self.rows[patch].name}. Run it in a terminal and restart {client}.")

    def open_studio(self):
        settings = self.save_paths()
        if settings != self.saved_settings or not settings.game or not settings.user_data:
            self.show_message("Set and save both paths first.", error=True)
            return
        if not (Path(settings.user_data) / ".world-builder-mcp/enabled").is_file():
            self.show_message("Enable World Builder MCP first.", error=True)
            return
        if self.results.get(WORLD_MCP, {}).get("version") == "0.1.0":
            self.show_message("Update World Builder MCP to 0.2.0 or later to open World Studio.", error=True)
            return
        if image := os.environ.get("APPIMAGE"):
            program, args = image, ["--world-mcp", "studio"]
        else:
            project = MANAGER.parent.parent / "patches" / WORLD_MCP
            program, args = "uv", ["run", "--project", str(project), "python", str(MANAGER), "world-mcp", "studio"]
        started, _ = QProcess.startDetached(program, args)
        self.show_message("Starting World Studio…" if started else "Could not launch World Studio.", error=not started)

    def open_world_plan(self):
        user = self.current_settings().user_data
        if not user:
            self.show_message("Choose the User data folder first.", error=True)
            return
        plans = {}
        root = Path(user) / ".world-builder-mcp"
        for path in sorted(root.glob("*/preview.html")):
            if root.is_symlink() or path.parent.is_symlink() or path.is_symlink():
                continue
            try:
                project = json.loads(path.with_name("project.json").read_text("utf-8"))
                plans[f"{project['name']} · {path.parent.name[:8]}"] = path
            except (OSError, ValueError, KeyError, TypeError):
                continue
        if not plans:
            self.show_message("Create a world with World Builder MCP to see its live plan here.")
            return
        name = next(iter(plans))
        if len(plans) > 1:
            name, ok = QInputDialog.getItem(self, "Live world plan", "World", sorted(plans), 0, False)
            if not ok:
                return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(plans[name]))):
            self.show_message(f"Could not open {plans[name]}", error=True)
        else:
            self.show_message(f"Opening the live plan for {name} in your browser.")

    def open_config(self):
        directory = self.settings_file.parent
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self.show_message(f"Could not open config folder. {error}", error=True)
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory))):
            self.show_message(f"Could not open {directory}", error=True)

    def render(self):
        settings = self.current_settings()
        busy = self.command is not None
        # Disabling the focused button otherwise makes Qt focus and scroll to another row.
        if busy and self.patch_scroll.isAncestorOf(QApplication.focusWidget()):
            self.patch_scroll.setFocus()
        self.refresh_button.setEnabled(not busy)
        self.check_button.setEnabled(not busy and bool(self.image_id or settings.game or settings.user_data))
        self.manager_button.setEnabled(not busy)
        self.sources_button.setEnabled(not busy)
        for widget in (*self.fields.values(), *self.browse_buttons):
            widget.setEnabled(not busy)
        for patch, row in self.rows.items():
            paths_ready = all(getattr(settings, path) for path in self.patches[patch]["paths"])
            row.update_status(self.results.get(patch), paths_ready, busy,
                              self.action_error.get(patch))
        noclip = self.results.get(NOCLIP, {})
        self.noclip_key.blockSignals(True)
        self.noclip_key.setCurrentText(noclip.get("binding", DEFAULT_KEY))
        self.noclip_key.setEnabled(not busy and "binding" in noclip)
        self.noclip_key.blockSignals(False)
        if self.bullet_profile is not None:
            bullet = self.results.get(BULLET_EXPERIMENTS, {})
            self.bullet_profile.blockSignals(True)
            self.bullet_profile.setCurrentIndex(self.bullet_profile.findData(bullet.get("profile", "baseline")))
            self.bullet_profile.setEnabled(not busy and bullet.get("enabled", False))
            self.bullet_profile.blockSignals(False)

    def change_noclip_key(self, key):
        self.run("bind", NOCLIP, key=key)

    def change_bullet_profile(self, index):
        self.run("profile", BULLET_EXPERIMENTS, key=self.bullet_profile.itemData(index))

    def refresh(self):
        if self.command is not None:
            return
        self.path_timer.stop()
        settings = self.save_paths()
        self.action_error.clear()
        if not (settings.game or settings.user_data):
            self.results.clear()
            self.render()
            return
        self.run("status", settings=settings)

    def toggle(self, patch):
        state = self.results.get(patch, {})
        if "enabled" in state:
            self.run("disable" if state["enabled"] else "enable", patch)

    def choose_version(self, patch, releases):
        current = self.results.get(patch, {}).get("version")
        dialog = QInputDialog(self)
        dialog.setWindowTitle(self.patches[patch]["name"])
        dialog.setLabelText("Choose a release. Enabled patches will be switched immediately.")
        labels = []
        for i, release in enumerate(releases):
            tags = (["latest"] if i == 0 else []) + (["current"] if release["version"] == current else [])
            labels.append(release["version"] + ("  ·  " + ", ".join(tags) if tags else ""))
        dialog.setComboBoxItems(labels)
        dialog.setComboBoxEditable(False)
        dialog.setOption(QInputDialog.InputDialogOption.UseListViewForComboBoxItems)
        dialog.setOkButtonText("Use version")
        if not dialog.exec() or dialog.textValue() not in labels:
            self.show_message("Version unchanged.")
            return
        release = releases[labels.index(dialog.textValue())]
        if release["version"] == current:
            self.show_message(f"Already on {current}.")
        else:
            self.run("select", patch, release=release)

    def run(self, action, patch=None, settings=None, key=None, release=None):
        if self.command is not None:
            return
        settings = settings if settings is not None else self.save_paths()
        args = [str(MANAGER)]
        if settings.game:
            args += ["--game", settings.game]
        if settings.user_data:
            args += ["--user-data", settings.user_data]
        args.append(action)
        if patch:
            self.action_error.pop(patch, None)
            args.append(patch)
            if action == "select":
                args += [release["version"], "--sha256", release["sha256"]]
                self.show_message(f"Switching to {release['version']}…")
            elif action == "versions":
                self.show_message("Loading published versions…")
            elif action == "bind":
                args.append(key)
                self.show_message("Saving Noclip key…")
            elif action == "profile":
                args.append(key)
                self.show_message("Saving the Bullet profile…")
            else:
                verb = {"enable": "Enabling", "disable": "Disabling", "update": "Updating", "rollback": "Rolling back"}
                self.show_message(f"{verb[action]} {self.patches[patch]['name']}…")
        elif action == "check":
            self.show_message("Checking for new patches and updates…")
        elif action == "refresh":
            self.path_timer.stop()
            self.show_message("Refreshing patch catalogs…")
        self.command = (action, patch)
        self.render()
        self.process.start(sys.executable, args)

    def finish(self):
        if self.command is None:
            return
        action, patch = self.command
        stdout = bytes(self.process.readAllStandardOutput()).decode(errors="replace")
        stderr = bytes(self.process.readAllStandardError()).decode(errors="replace")
        try:
            result = json.loads(stdout)
            if not isinstance(result, dict):
                raise ValueError("Expected a JSON object.")
        except ValueError:
            self.handle_process_error(stderr.strip() or "The patch manager returned an invalid response.")
            return

        if action == "manager-update":
            if result.get("error") or not result.get("backup"):
                self.handle_process_error(result.get("error") or "Manager update failed.")
            else:
                self.command = None
                self.close()
            return
        if action in ("add-source", "refresh", "pause-catalog"):
            if result.get("error"):
                self.show_message(result["error"], error=True)
                self.complete()
                return
            self.reload_catalog()
            failures = result.get("errors", {})
            count = len(result.get("added", []))
            if failures:
                self.show_message(f"{count} new. Keeping saved patches. {next(iter(failures.values()))}", error=True)
            elif action == "pause-catalog":
                self.show_message("Catalog paused. Existing patches stay available.")
            elif "patch" in result:
                self.show_message("Patch source saved.")
            elif action == "add-source":
                self.show_message(f"Catalog subscribed. {count} new patches.")
            else:
                self.show_message(f"{len(self.patches)} patches listed. {count} new.")
            self.complete()
            if not self.close_when_done and action != "pause-catalog":
                if "patch" in result and (self.current_settings().game or self.current_settings().user_data):
                    self.run("check")
                else:
                    self.refresh()
            return
        if action in ("status", "check"):
            self.reload_catalog()
            self.results = result
            if action == "check":
                count = sum(row.get("update_available", False) for row in result.values())
                failed = sum("error" in row for row in result.values())
                if stderr.strip():
                    self.show_message(f"{count} updates available. {stderr.strip()}", error=True)
                elif failed:
                    self.show_message(f"{count} updates available. Could not check {failed} patches.", error=True)
                else:
                    self.show_message(f"{count} patch updates available." if count else "No patch updates found.")
        elif "error" in result.get(patch, {}):
            self.action_error[patch] = result[patch]["error"]
            verb = {"versions": "load versions for", "select": "switch versions for"}.get(action, action)
            self.show_message(f"Could not {verb} {self.patches[patch]['name']}.", error=True)
        elif action == "versions" and result.get(patch, {}).get("versions"):
            self.complete()
            if not self.close_when_done:
                self.choose_version(patch, result[patch]["versions"])
            return
        elif "enabled" in result.get(patch, {}):
            self.results[patch] = result[patch]
            if action == "bind":
                self.show_message(f"Noclip toggle key set to {result[patch]['binding']}.")
            elif action == "profile":
                self.show_message("Bullet profile saved. Restart Scrap Mechanic to apply it.")
            elif action in ("update", "rollback", "select"):
                self.show_message(f"{self.patches[patch]['name']} is now on {result[patch]['version']}.")
            else:
                state = "enabled" if result[patch]["enabled"] else "disabled"
                self.show_message(f"{self.patches[patch]['name']} {state}.")
        else:
            self.handle_process_error("The patch manager did not report the patch state.")
            return
        self.complete()

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.handle_process_error(self.process.errorString())

    def handle_process_error(self, error):
        if self.command and self.command[0] == "status":
            self.results.clear()
        self.show_message(error, error=True)
        self.complete()

    def complete(self):
        self.command = None
        self.render()
        if self.close_when_done:
            self.close()

    def closeEvent(self, event):
        if self.command is not None:
            self.close_when_done = True
            event.ignore()
            return
        if self.manager_check.state() != QProcess.ProcessState.NotRunning:
            self.manager_check.kill()
            self.manager_check.waitForFinished(1000)
        self.save_paths()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Scrap Mechanic Patch Manager")
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(QIcon.fromTheme("applications-games"))
    app.setFont(QFont("Inter"))
    window = PatchManagerWindow()
    window.show()
    QTimer.singleShot(0, report_ready)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
