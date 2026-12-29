"""Desktop interface for the Scrap Mechanic Patch Manager."""

import json
import os
from pathlib import Path
import shlex
import sys

from PySide6.QtCore import QEvent, QProcess, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QStyle,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from manager_update import VERSION, identity, report_ready, running_image
from patch_manager import POPUP_MODES, QUIET_POPUPS
from patch_manager import BULLET_EXPERIMENTS, BULLET_PROFILES, MCP, NOCLIP, WORLD_MCP
from patch_manager_config import APP_ID, Settings, config_path
from patch_sources import catalog, subscriptions, version_key


MANAGER = Path(__file__).with_name("patch_manager.py").resolve()
UPDATER = MANAGER.with_name("manager_update.py")
MCP_CLIENTS = {
    "Codex": ["codex", "mcp", "add"],
    "Claude Code": ["claude", "mcp", "add", "--scope", "user", "--transport", "stdio"],
}
DEFAULT_KEY = "V"
KEY_NAMES = [*("ABCDEFGHIJKLMNOPQRSTUVWXYZ"), *(f"F{i}" for i in range(1, 13))]
PHYSICS_TABS = {
    BULLET_EXPERIMENTS: "Solver",
    "physics-performance": "Collisions",
    "water-performance": "Water",
    "lift-performance": "Lift",
}
POOL_PROFILES = ("native", "dynamic", "parallel4", "parallel6", "parallel8")
MULTI_QUALITY_PROFILES = ("parallel", "auto", "traction", *POOL_PROFILES)
FULL_PASS_PROFILES = (*MULTI_QUALITY_PROFILES, "callbacks", "baseline")
BULLET_MINIMUM_MINOR = {
    "combined": 2, "all": 2, "performance": 3, "continuous": 4, "sprint": 4,
    "adaptive": 4, "turbo": 4, "traction": 5, "parallel": 6, "express": 6,
    "momentum": 7, "momentum120": 7, "auto": 8,
    **dict.fromkeys(POOL_PROFILES, 11),
}


def bullet_quality_hint(key, minor, collisions=None):
    if key == "baseline":
        return "Uses the original game solver."
    if minor >= 11 and key in POOL_PROFILES:
        if key == "native":
            hint = "Simple 1–8 · All rows and native passes. "
            if collisions is None:
                return hint + "Compatible with Collisions 0.9 through 0.12. Turn it off to compare with the original calculations."
            if not collisions.get("enabled"):
                return hint + "Collisions is off. Uses the game's original row functions."
            if collisions.get("runtime_version") in ("0.9.0", "0.10.0", "0.11.0", "0.12.0"):
                return hint + "Collisions is on and compatible. Turn it off only to compare with the original calculations."
            return hint + "Collisions is on. Compatibility verified with versions 0.9 through 0.12."
        if key == "dynamic":
            if minor >= 12:
                return "Simple 1–8 · Keeps native passes, shares workers and uses optimized row calculations. Skips zero friction."
            return "Simple 1–8 · Keeps native passes and shares workers as groups overlap. Skips zero friction."
        return (f"Simple 1–8 · Up to {key[-1]} threads per group from a shared pool. "
                "Keeps native passes and skips zero friction.")
    if minor >= 10 and key == "parallel":
        return "Simple 1–8 · Keeps native passes. Up to two groups can use two threads each."
    if minor >= 9 and key in MULTI_QUALITY_PROFILES:
        return "Simple 1–8 · Keeps the native pass count for your in-game quality."
    if key in FULL_PASS_PROFILES:
        return "Simple 4 only · Keeps the native 210 passes."
    return "Simple 4 only · Reduced passes can affect train stability."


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


def label(text):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


class ChoiceBox(QComboBox):
    """Leave wheel scrolling to the patch list. The open popup scrolls normally."""

    def wheelEvent(self, event):
        event.ignore()


class PatchRow(QGroupBox):
    def __init__(self, name, description, has_source):
        super().__init__()
        self.name = name
        self.setAccessibleName(name)
        self.search_text = f"{name} {description}".casefold()
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        title = label(name)
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        title.setWordWrap(True)
        header.addWidget(title, 1)
        self.button = QCheckBox("Enabled")
        self.button.setAccessibleName(f"Enable {name}")
        header.addWidget(self.button)
        layout.addLayout(header)
        self.detail = label("")
        for line in (label(description), self.detail):
            line.setWordWrap(True)
            layout.addWidget(line)
        layout.addStretch()
        self.options = QVBoxLayout()
        layout.addLayout(self.options)

        actions = QHBoxLayout()
        self.versions_button = QPushButton()
        self.has_source = has_source
        self.versions_button.setToolTip(f"Choose a version of {name}")
        actions.addWidget(self.versions_button)
        self.local_version = label("")
        actions.addWidget(self.local_version)
        self.update_button = QPushButton()
        self.rollback_button = QPushButton("Roll back")
        self.rollback_button.setToolTip("Restore the previous cached version")
        actions.addWidget(self.update_button)
        actions.addWidget(self.rollback_button)
        actions.addStretch()
        layout.addLayout(actions)
        self.status = ""

    def update_status(self, result, missing, busy, error=None):
        result = result or {}
        ready = not missing and "enabled" in result and "error" not in result
        enabled = ready and result["enabled"]
        version = result.get("version")
        recovery = result.get("error", "").startswith("Update recovery pending.")
        download = ready and not enabled and version is None
        update = result.get("update_available")
        if missing:
            error = "Requires " + " and ".join(missing).lower() + "."
        elif not ready:
            error = result.get("error") or error or ("Checking…" if busy else "Status unknown")
        else:
            error = error or result.get("native_settings_error")
        self.status = "Unavailable"
        if ready:
            self.status = "Enabled" if enabled else "Disabled"
        self.detail.setText(error or "")
        self.detail.setVisible(bool(error))
        self.button.setChecked(enabled)
        self.button.setVisible(ready and not download)
        self.button.setEnabled(not busy and ready and not download)
        self.versions_button.setText(f"Version {version}…" if version else "Choose version…")
        self.versions_button.setAccessibleName(f"{self.name} – {self.versions_button.text()}")
        self.versions_button.setVisible(self.has_source and not missing)
        self.versions_button.setEnabled(not busy and not recovery)
        self.local_version.setVisible(not self.has_source and not missing)
        self.local_version.setText(f"Version {version}" if version else "Local patch")
        self.update_button.setVisible(bool(update or download or recovery))
        self.update_button.setEnabled(not busy and not missing)
        if recovery:
            self.update_button.setText("Resume update")
        elif download:
            self.update_button.setText("Download")
        elif update:
            self.update_button.setText(f"Update to {result['available_version']}")
        self.rollback_button.setVisible(bool(result.get("can_rollback")))
        self.rollback_button.setEnabled(not busy and not missing)


class PhysicsGroup(QGroupBox):
    """Present the separately versioned physics patches as one card."""

    def __init__(self, rows, selected=None):
        super().__init__("Physics")
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setAccessibleName("Physics modules")
        QVBoxLayout(self).addWidget(self.tabs)
        self.modules = {key: rows[key] for key in PHYSICS_TABS if key in rows}
        for key, row in self.modules.items():
            title = PHYSICS_TABS[key]
            row.setFlat(True)
            row.search_text += f" physics {title.casefold()}"
            if key == BULLET_EXPERIMENTS:
                row.search_text += " " + " ".join(BULLET_PROFILES.values()).casefold()
            self.tabs.addTab(row, title)
        if selected in self.modules:
            self.tabs.setCurrentWidget(self.modules[selected])

    def selected(self):
        return next((key for key, row in self.modules.items() if row is self.tabs.currentWidget()), None)

    def filter_tabs(self, matches):
        # Reveal matches first so Qt can always switch to a visible page.
        for visible in (True, False):
            for index, key in enumerate(self.modules):
                if (key in matches) == visible:
                    self.tabs.setTabVisible(index, visible)

    def update_status(self, results):
        enabled = sum(row.status == "Enabled" for row in self.modules.values())
        self.setTitle(f"Physics · {enabled} of {len(self.modules)} enabled")
        for index, (key, row) in enumerate(self.modules.items()):
            icon = QIcon()
            status = row.status
            if results.get(key, {}).get("update_available"):
                icon = self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload)
                status += " · Update available"
            elif row.detail.isVisibleTo(row) and row.detail.text() != "Checking…":
                icon = self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning)
            elif status == "Enabled":
                icon = self.style().standardIcon(QStyle.StandardPixmap.SP_DialogApplyButton)
            self.tabs.setTabIcon(index, icon)
            self.tabs.setTabToolTip(index, f"{row.name} · {status}")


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
        self.resize(1040, 720)

        self.process = QProcess(self)
        self.process.finished.connect(self.finish)
        self.process.errorOccurred.connect(self.process_error)
        self.path_timer = QTimer(self)
        self.path_timer.setSingleShot(True)
        self.path_timer.setInterval(450)
        self.path_timer.timeout.connect(self.refresh)

        layout = QVBoxLayout(self)
        heading = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search patches…")
        self.search.setAccessibleName("Search patches")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(QIcon.fromTheme("edit-find"), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self.layout_patches)
        QShortcut(QKeySequence.StandardKey.Find, self, self.search.setFocus)
        heading.addWidget(self.search, 1)
        self.status_filter = ChoiceBox()
        self.status_filter.setAccessibleName("Filter by patch status")
        self.status_filter.addItems(["All patches", "Enabled", "Disabled", "Updates available", "Unavailable"])
        self.status_filter.currentIndexChanged.connect(self.layout_patches)
        heading.addWidget(self.status_filter)
        self.check_button = QPushButton(QIcon.fromTheme("system-software-update"), "Check updates")
        self.check_button.clicked.connect(self.check_updates)
        heading.addWidget(self.check_button)
        self.folders_button = QPushButton(QIcon.fromTheme("folder"), "Folders")
        self.folders_button.setCheckable(True)
        heading.addWidget(self.folders_button)
        more = QToolButton()
        fallback = self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarMenuButton)
        more.setIcon(QIcon.fromTheme("application-menu", fallback))
        more.setToolTip("More options")
        more.setAccessibleName("More options")
        menu = QMenu(more)
        self.refresh_button = menu.addAction("Refresh", lambda: self.run("refresh"))
        self.sources_button = menu.addAction("Patch sources…", self.edit_sources)
        menu.addAction("Open config folder", self.open_config)
        more.setMenu(menu)
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        heading.addWidget(more)
        layout.addLayout(heading)

        self.manager_banner = QWidget()
        banner = QHBoxLayout(self.manager_banner)
        banner.setContentsMargins(0, 0, 0, 0)
        self.manager_info = label("")
        self.manager_info.setWordWrap(True)
        banner.addWidget(self.manager_info, 1)
        self.manager_button = QPushButton("Update and restart")
        self.manager_button.clicked.connect(self.update_manager)
        self.manager_button.setToolTip("Replace this AppImage and keep the previous version beside it")
        banner.addWidget(self.manager_button)
        self.manager_banner.hide()
        layout.addWidget(self.manager_banner)

        paths = QWidget()
        form = QGridLayout(paths)
        form.setContentsMargins(0, 0, 0, 0)
        paths.hide()
        self.folders_button.toggled.connect(paths.setVisible)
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
        layout.addWidget(paths)
        self.setup_hint = label("Choose your game and user data folders to manage patches.")
        layout.addWidget(self.setup_hint)

        patches = QWidget()
        self.patches_layout = QGridLayout(patches)
        self.patches_layout.setContentsMargins(0, 0, 0, 0)
        self.spacer_row = 0
        self.empty = label("No matching patches. Try another search or filter.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.patch_scroll = QScrollArea()
        self.patch_scroll.setWidgetResizable(True)
        self.patch_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.patch_scroll.setWidget(patches)
        layout.addWidget(self.patch_scroll, 1)
        self.rows = {}
        self.physics = None
        self.build_patch_rows()

        footer = QHBoxLayout()
        self.message = label("")
        self.message.setWordWrap(True)
        footer.addWidget(self.message, 1)
        footer.addWidget(label("Close Scrap Mechanic before changing patches."))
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
        self.folders_button.setChecked(not all(field.text() for field in self.fields.values()))
        self.render()
        self.patch_scroll.viewport().installEventFilter(self)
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
        selected = None
        if self.physics:
            selected = self.physics.selected()
            self.physics.hide()
            self.physics.deleteLater()
        for row in self.rows.values():
            row.hide()
            row.deleteLater()
        self.rows = {}
        self.grid_items = None
        self.popup_mode = None
        self.bullet_profile = None
        for patch, entry in self.patches.items():
            row = PatchRow(entry["name"], entry["description"], bool(entry["source"]))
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
                row.options.addLayout(buttons)
            elif patch == NOCLIP:
                key_row = QHBoxLayout()
                key_row.addWidget(label("Toggle key"))
                self.noclip_key = ChoiceBox()
                self.noclip_key.setAccessibleName("Noclip toggle key")
                self.noclip_key.addItems(KEY_NAMES)
                self.noclip_key.setCurrentText(DEFAULT_KEY)
                self.noclip_key.currentTextChanged.connect(self.change_noclip_key)
                key_row.addWidget(self.noclip_key)
                key_row.addStretch()
                row.options.addLayout(key_row)
            elif patch == QUIET_POPUPS:
                mode_row = QHBoxLayout()
                mode_row.addWidget(label("Hide"))
                self.popup_mode = ChoiceBox()
                self.popup_mode.setAccessibleName("Popups to hide on next launch")
                for key, title in POPUP_MODES.items():
                    self.popup_mode.addItem(title, key)
                self.popup_mode.currentIndexChanged.connect(self.change_popup_mode)
                mode_row.addWidget(self.popup_mode)
                mode_row.addStretch()
                row.options.addLayout(mode_row)
            elif patch == BULLET_EXPERIMENTS:
                profile_row = QHBoxLayout()
                profile_row.addWidget(label("Profile"))
                self.bullet_profile = ChoiceBox()
                self.bullet_profile.setAccessibleName("Bullet profile on next game launch")
                for key, title in BULLET_PROFILES.items():
                    self.bullet_profile.addItem(title, key)
                self.bullet_profile.currentIndexChanged.connect(self.change_bullet_profile)
                self.bullet_profile.setSizeAdjustPolicy(
                    QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
                )
                self.bullet_profile.setMinimumContentsLength(20)
                self.bullet_profile.view().setMinimumWidth(
                    self.bullet_profile.view().sizeHintForColumn(0) + self.fontMetrics().height() * 2
                )
                profile_row.addWidget(self.bullet_profile, 3)
                profile_row.addStretch(1)
                row.options.addLayout(profile_row)
                self.bullet_quality = label("")
                self.bullet_quality.setWordWrap(True)
                row.options.addWidget(self.bullet_quality)
                self.reduced_passes = QCheckBox("Show reduced-pass profiles")
                self.reduced_passes.setToolTip("Fewer passes can change contacts and train stability. "
                                               "The active profile always stays visible.")
                self.reduced_passes.toggled.connect(self.refresh_profiles)
                row.options.addWidget(self.reduced_passes)
        self.physics = PhysicsGroup(self.rows, selected) if PHYSICS_TABS.keys() & self.rows.keys() else None

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched is self.patch_scroll.viewport():
            self.layout_patches()
        return super().eventFilter(watched, event)

    def layout_patches(self):
        query = self.search.text().strip().casefold()
        status = self.status_filter.currentText()
        visible = []
        modules = set()
        for patch, row in self.rows.items():
            if query and query not in row.search_text and query not in patch.casefold():
                continue
            if status == "Updates available":
                if not self.results.get(patch, {}).get("update_available"):
                    continue
            elif status != "All patches" and status != row.status:
                continue
            if patch in PHYSICS_TABS:
                if not modules:
                    visible.append(self.physics)
                modules.add(patch)
            else:
                visible.append(row)
        if modules:
            self.physics.filter_tabs(modules)
        grid = self.patches_layout
        # Allow about 50 characters of copy per column, or enough for the widest controls.
        width = max(self.fontMetrics().averageCharWidth() * 50,
                    max((row.minimumSizeHint().width() for row in visible), default=0))
        columns = 2 if self.patch_scroll.viewport().width() >= 2 * width + grid.horizontalSpacing() else 1
        if self.grid_items == (columns, visible):
            return
        self.grid_items = columns, visible
        while grid.count():
            widget = grid.takeAt(0).widget()
            if widget not in visible:
                widget.hide()
        grid.setRowStretch(self.spacer_row, 0)
        self.spacer_row = max(1, (len(visible) + columns - 1) // columns)
        grid.setRowStretch(self.spacer_row, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, columns - 1)
        for index, row in enumerate(visible):
            grid.addWidget(row, index // columns, index % columns)
            row.show()
        if not visible:
            grid.addWidget(self.empty, 0, 0, 1, columns)
        self.empty.setVisible(not visible)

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
        self.message.setText(f"Error: {text}" if error else text)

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
        initial_setup = not (settings.game or settings.user_data)
        self.setup_hint.setVisible(initial_setup)
        for patch, row in self.rows.items():
            missing = [self.fields[key].accessibleName() for key in self.patches[patch]["paths"]
                       if not getattr(settings, key)]
            row.update_status(self.results.get(patch), missing, busy, self.action_error.get(patch))
            if initial_setup:
                row.detail.hide()
        if self.bullet_profile is not None:
            bullet = self.results.get(BULLET_EXPERIMENTS, {})
            self.refresh_profiles()
            self.bullet_profile.setEnabled(not busy and bullet.get("enabled", False))
        if self.physics:
            self.physics.update_status(self.results)
        # Status messages and version buttons change the wrapped height of each card.
        self.grid_items = None
        self.layout_patches()
        noclip = self.results.get(NOCLIP, {})
        self.noclip_key.blockSignals(True)
        self.noclip_key.setCurrentText(noclip.get("binding", DEFAULT_KEY))
        self.noclip_key.setEnabled(not busy and "binding" in noclip)
        self.noclip_key.blockSignals(False)
        if self.popup_mode is not None:
            popups = self.results.get(QUIET_POPUPS, {})
            self.popup_mode.blockSignals(True)
            self.popup_mode.setCurrentIndex(self.popup_mode.findData(popups.get("mode", "tiles")))
            self.popup_mode.setEnabled(not busy and popups.get("enabled", False) and "mode" in popups)
            self.popup_mode.setToolTip("Close the game before changing this setting. All errors includes load and connection failures.")
            self.popup_mode.blockSignals(False)

    def refresh_profiles(self):
        bullet = self.results.get(BULLET_EXPERIMENTS, {})
        current = bullet.get("profile", "baseline")
        collisions = self.results.get("physics-performance")
        if collisions and ("enabled" not in collisions or collisions.get("error")):
            collisions = None
        try:
            major, minor, _ = version_key(bullet.get("runtime_version"))
            if major:
                minor = max(BULLET_MINIMUM_MINOR.values())
        except ValueError:
            minor = 1
        box = self.bullet_profile
        blocked = box.blockSignals(True)
        try:
            # Keep model items alive across asynchronous refreshes. Rebuilding
            # this model on every status event leaves stale wrappers in Qt 6.8.
            for index in range(box.count()):
                key = box.itemData(index)
                visible = key in FULL_PASS_PROFILES or key == current or self.reduced_passes.isChecked()
                if key in POOL_PROFILES and minor < BULLET_MINIMUM_MINOR[key]:
                    visible = False
                box.view().setRowHidden(index, not visible)
                item = box.model().item(index)
                minimum = BULLET_MINIMUM_MINOR.get(key, 1)
                item.setEnabled(visible and minor >= minimum)
                item.setToolTip(f"{bullet_quality_hint(key, minor, collisions)} Test on a copy. Multiplayer is unverified."
                                if minor >= minimum else f"Requires Bullet Experiments 0.{minimum}.0 or later.")
            box.setCurrentIndex(box.findData(current))
            self.bullet_quality.setText(bullet_quality_hint(current, minor, collisions))
            self.bullet_quality.setVisible(bool(bullet.get("enabled")))
            box.setToolTip(f"Next game launch — {box.currentText()}\nPhysics quality is set in the game.\nSmart and Advanced use the game solver.")
        finally:
            box.blockSignals(blocked)

    def change_noclip_key(self, key):
        self.run("bind", NOCLIP, key=key)

    def change_popup_mode(self, index):
        self.run("mode", QUIET_POPUPS, key=self.popup_mode.itemData(index))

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
                self.show_message("Loading versions…")
            elif action == "bind":
                args.append(key)
                self.show_message("Saving Noclip key…")
            elif action == "mode":
                args.append(key)
                self.show_message("Saving the popup filter…")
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
            elif action == "mode":
                self.show_message("Popup filter saved for the next game launch.")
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
    window = PatchManagerWindow()
    window.show()
    QTimer.singleShot(0, report_ready)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
