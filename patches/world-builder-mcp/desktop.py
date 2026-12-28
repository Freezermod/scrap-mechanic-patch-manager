"""World Studio desktop client. The MCP and UI edit the same versioned drafts."""

import math
import sys
import time
from dataclasses import asdict
from functools import wraps
from pathlib import Path

import numpy as np
from filelock import FileLock
from PySide6.QtCore import Qt, QTimer, QCoreApplication, qVersion
from PySide6.QtGui import QImage, QPixmap, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QGroupBox,
    QTabWidget,
    QToolBar,
    QToolButton,
    QStyle,
    QLabel,
    QWidget,
    QPushButton,
    QHBoxLayout,
    QVBoxLayout,
    QListWidget,
    QLineEdit,
    QInputDialog,
    QMessageBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QScrollArea,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QDialog,
    QDialogButtonBox,
    QCheckBox,
)
from projects import Projects
from studio import (
    Studio,
    Scene,
    members,
    group_counts,
    assign_group,
    remove_objects,
    transform_group,
    linked_indices,
    instance_group,
    unlink_group,
)
from viewport import Renderer, camera_axes
from models import Models
from tile_format import Asset
from world_format import Placement
from intersection import intersections, collection_clearance


class InspectorField(QDoubleSpinBox):
    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class ChoiceBox(QComboBox):
    def wheelEvent(self, event):
        event.ignore()


def guarded(fn):
    @wraps(fn)
    def call(self, *args):
        try:
            return fn(self, *args)
        except Exception as exc:
            QMessageBox.warning(self, "World Studio", str(exc))

    return call


def label(text):
    result = QLabel(text)
    result.setTextFormat(Qt.PlainText)
    result.setWordWrap(True)
    return result


def button(layout, text, handler):
    b = QPushButton(text)
    b.clicked.connect(lambda: handler())
    layout.addWidget(b)
    return b


class Canvas(QLabel):
    def __init__(self, window):
        super().__init__()
        self.win = window
        self.setFocusPolicy(Qt.StrongFocus)
        self.held = set()
        self.motion = QTimer(self)
        self.motion.setInterval(16)
        self.motion.timeout.connect(self.advance)
        self.setMinimumSize(360, 300)
        self.setScaledContents(True)
        self.setText("Open a project or create a draft")
        self.setAlignment(Qt.AlignCenter)
        self.start = None
        self.setSizePolicy(self.sizePolicy().Policy.Ignored, self.sizePolicy().Policy.Ignored)

    def keyPressEvent(self, event):
        if event.key() not in (
            Qt.Key_W,
            Qt.Key_Z,
            Qt.Key_S,
            Qt.Key_A,
            Qt.Key_Q,
            Qt.Key_D,
            Qt.Key_E,
            Qt.Key_C,
        ) or (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)):
            return super().keyPressEvent(event)
        if not event.isAutoRepeat():
            self.held.add(event.key())
            if not self.motion.isActive():
                self.last_move = time.monotonic()
                self.motion.start()

    def keyReleaseEvent(self, event):
        if event.key() not in self.held:
            return super().keyReleaseEvent(event)
        if not event.isAutoRepeat():
            self.advance()
            self.held.remove(event.key())
            if not self.held:
                self.motion.stop()

    def focusOutEvent(self, event):
        self.motion.stop()
        self.held.clear()
        super().focusOutEvent(event)

    def advance(self):
        now = time.monotonic()
        dt = min(now - self.last_move, 0.1)
        self.last_move = now
        keys = self.held
        forward = (Qt.Key_W in keys or Qt.Key_Z in keys) - (Qt.Key_S in keys)
        right = (Qt.Key_D in keys) - (Qt.Key_A in keys or Qt.Key_Q in keys)
        up = (Qt.Key_E in keys) - (Qt.Key_C in keys)
        w = self.win
        lateral, back = camera_axes(w.angle, w.tilt)
        direction = right * lateral - forward * back
        direction[2] += up
        length = np.linalg.norm(direction)
        if length < 1e-6:
            return
        speed = 24.0
        if QApplication.keyboardModifiers() & Qt.ShiftModifier:
            speed *= 6
        w.target += direction * (speed * dt / length)
        w.queue()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self.win, "draw_timer"):
            self.win.queue()

    def wheelEvent(self, event):
        self.win.distance = max(0.4, min(5000, self.win.distance * math.exp(-event.angleDelta().y() / 740)))
        self.win.queue()

    def mousePressEvent(self, event):
        self.setFocus(Qt.MouseFocusReason)
        self.start = self.last = event.position()

    def mouseMoveEvent(self, event):
        if self.start is None:
            return
        delta = event.position() - self.last
        self.last = event.position()
        w = self.win
        if event.buttons() & Qt.MiddleButton:
            # Rotate about the eye instead of the current orbit target.
            eye = w.target + camera_axes(w.angle, w.tilt)[1] * w.distance
            w.angle -= delta.x() * 0.25
            w.tilt = min(89.9, max(-89.9, w.tilt + delta.y() * 0.25))
            w.target = eye - camera_axes(w.angle, w.tilt)[1] * w.distance
        elif event.buttons() & Qt.LeftButton and (self.held or not event.modifiers() & Qt.ShiftModifier):
            w.angle -= delta.x() * 0.35
            w.tilt = min(90, max(-89.9, w.tilt + delta.y() * 0.35))
        else:
            a = math.radians(w.angle)
            c, s = math.cos(a), math.sin(a)
            w.target += (
                w.distance
                / self.height()
                * np.array([-delta.x() * c - delta.y() * s, -delta.x() * s + delta.y() * c, 0])
            )
        w.queue()

    def mouseReleaseEvent(self, event):
        if (
            self.start is not None
            and (event.position() - self.start).manhattanLength() < 4
            and self.win.scene
        ):
            self.win.select(
                self.win.renderer.pick(int(event.position().x()), int(event.position().y())),
                additive=bool(event.modifiers() & Qt.ControlModifier),
            )
        self.start = None

    def mouseDoubleClickEvent(self, event):
        if self.win.scene:
            self.win.select(
                self.win.renderer.pick(int(event.position().x()), int(event.position().y())),
                additive=bool(event.modifiers() & Qt.ControlModifier),
            )
            self.win.focus()


class Window(QMainWindow):
    def __init__(self, game, user):
        super().__init__()
        self.setWindowTitle("World Studio")
        self.resize(1440, 870)
        self.studio = Studio(Projects(game, user))
        self.lock = FileLock(self.studio.db.root / "editor.lock", timeout=5)
        self.models = Models(self.studio.db)
        self.renderer = Renderer()
        self.scene = self.draft = self.watch = None
        self.linked = set()
        self.target = np.zeros(3)
        self.distance, self.angle, self.tilt = 400, 20, 48
        self.selected = -1
        self.rows = []
        self.hits = []
        self.library = []
        self.draw_timer = QTimer(self)
        self.draw_timer.setSingleShot(True)
        self.draw_timer.timeout.connect(self.draw)
        self.build_toolbar()
        split = QSplitter()
        self.setCentralWidget(split)
        split.addWidget(self.library_panel())
        self.canvas = Canvas(self)
        split.addWidget(self.canvas)
        split.addWidget(self.inspector())
        split.setCollapsible(1, False)
        split.setSizes([270, 880, 290])
        split.setStretchFactor(1, 1)
        self.canvas.setFocus()
        self.status = label("")
        self.statusBar().addWidget(self.status, 1)
        self.revision = QLabel()
        self.statusBar().addPermanentWidget(self.revision)
        self.kind.currentIndexChanged.connect(self.filter)
        self.query.textChanged.connect(self.filter)
        self.list.currentRowChanged.connect(self.library_actions)
        self.list.itemDoubleClicked.connect(lambda *_: self.open_button.click())
        self.refresh()
        self.select(-1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1200)
        drafts = [i for i in self.library if i["kind"] == "Draft"]
        if drafts:
            self.open_latest(drafts)

    def build_toolbar(self):
        bar = QToolBar("World tools", self)
        bar.setMovable(False)
        bar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(bar)

        def action(text, handler, icon="", shortcut=None, toggle=False):
            item = bar.addAction(QIcon.fromTheme(icon), text) if icon else bar.addAction(text)
            item.setCheckable(toggle)
            item.triggered.connect(lambda: handler())
            if shortcut:
                item.setShortcut(shortcut)
            return item

        action("New draft…", self.new, "document-new", QKeySequence.New)
        self.export_action = action("Export world…", self.export, "document-export")
        self.export_action.setEnabled(False)
        bar.addSeparator()
        self.undo = action("Undo", self.history_step, "edit-undo", QKeySequence.Undo)
        self.redo = action("Redo", lambda: self.history_step(True), "edit-redo", QKeySequence.Redo)
        for item in (self.undo, self.redo):
            if not item.icon().isNull():
                bar.widgetForAction(item).setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.undo.setEnabled(False)
        self.redo.setEnabled(False)
        bar.addSeparator()
        action("Frame scene", self.home, "zoom-fit-best")
        action("Top view", self.overhead)
        bar.addSeparator()
        self.cutaway = action("Cutaway", self.queue, toggle=True)
        self.ceiling = QDoubleSpinBox()
        self.ceiling.setRange(-192, 600)
        self.ceiling.setValue(-1.1)
        self.ceiling.setSuffix(" m")
        self.ceiling.setAccessibleName("Cutaway height")
        self.ceiling.setToolTip("Hide terrain and everything above this height")
        self.ceiling.valueChanged.connect(self.queue)
        height = bar.addWidget(self.ceiling)
        height.setVisible(False)
        self.cutaway.toggled.connect(height.setVisible)
        self.grid = action("Grid", self.queue, toggle=True)
        self.collision = action("Collision", self.upload, toggle=True)
        bar.addSeparator()
        action("Controls", self.show_controls, "help-contents", QKeySequence.HelpContents)

    def show_controls(self):
        QMessageBox.information(
            self, "Viewport controls",
            "Click the view to fly with WASD or ZQSD. Hold Shift to fly faster.\n"
            "E / C   Move up or down\n\n"
            "Left drag   Orbit\nMiddle drag   Look around\nRight drag   Pan\n"
            "Wheel   Zoom\nDouble-click   Focus on a model\n"
            "Ctrl-click   Select multiple editable models",
        )

    def library_panel(self):
        left = QWidget()
        side = QVBoxLayout(left)
        row = QHBoxLayout()
        side.addLayout(row)
        self.kind = ChoiceBox()
        self.kind.setAccessibleName("Library category")
        self.kind.addItems(["Projects", "Tiles", "Terrain assets", "Mod parts"])
        row.addWidget(self.kind, 1)
        refresh = QToolButton()
        refresh.setIcon(QIcon.fromTheme("view-refresh", self.style().standardIcon(QStyle.SP_BrowserReload)))
        refresh.setToolTip("Refresh library")
        refresh.setAccessibleName("Refresh library")
        refresh.clicked.connect(lambda: self.refresh())
        row.addWidget(refresh)
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText("Search name, pack or ID…")
        self.query.setAccessibleName("Search library")
        self.query.addAction(QIcon.fromTheme("edit-find"), QLineEdit.LeadingPosition)
        QShortcut(QKeySequence.Find, self, self.query.setFocus)
        side.addWidget(self.query)
        self.list = QListWidget()
        self.list.setAccessibleName("Library")
        self.list.setAlternatingRowColors(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side.addWidget(self.list, 1)
        self.hint = label("")
        side.addWidget(self.hint)
        self.open_button = button(side, "Open", self.open_item)
        self.extract_button = button(side, "Extract editable copy…", self.extract_tile)
        self.tile_button = button(side, "Link tile at target…", self.place_tile)
        return left

    def inspector(self):
        right = QWidget()
        panel = QVBoxLayout(right)
        selection = QGroupBox("Selection")
        panel.addWidget(selection)
        info = QVBoxLayout(selection)
        self.selection = label("")
        info.addWidget(self.selection)
        self.detail = label("")
        info.addWidget(self.detail)
        self.properties = QWidget()
        info.addWidget(self.properties)
        properties = QVBoxLayout(self.properties)
        properties.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        properties.addLayout(form)
        self.fields = {}
        for key, name in [("x", "X"), ("y", "Y"), ("z", "Height"), ("yaw", "Yaw")]:
            field = InspectorField()
            field.setRange(-100000, 100000)
            field.setDecimals(3)
            field.setSuffix("°" if key == "yaw" else " m")
            field.setSingleStep(5 if key == "yaw" else 0.25)
            form.addRow(name, field)
            self.fields[key] = field
        row = QHBoxLayout()
        properties.addLayout(row)
        self.apply = button(row, "Apply", self.change)
        self.focus_button = button(row, "Focus", self.focus)
        self.remove = button(row, "Remove", lambda: self.change(True))

        tabs = QTabWidget()
        panel.addWidget(tabs, 1)
        groups = QWidget()
        tabs.addTab(groups, "Collections")
        self.group_panel(QVBoxLayout(groups))
        checks = QWidget()
        tabs.addTab(checks, "Checks")
        tools = QVBoxLayout(checks)
        self.check_button = button(tools, "Check overlaps", self.check)
        self.check_button.setEnabled(False)
        self.compare_button = button(tools, "Compare collections…", self.check_groups)
        self.compare_button.setEnabled(False)
        self.report = label("Open a draft to check for overlaps.")
        tools.addWidget(self.report)
        self.problems = QListWidget()
        tools.addWidget(self.problems, 1)
        self.problems.currentRowChanged.connect(self.show_pair)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(right)
        scroll.setMinimumWidth(right.minimumSizeHint().width() + scroll.verticalScrollBar().sizeHint().width())
        return scroll

    @guarded
    def open_latest(self, drafts):
        self.show_draft(
            self.studio.read(max(drafts, key=lambda v: self.studio.path(v["id"]).stat().st_mtime)["id"]),
            True,
        )

    @guarded
    def refresh(self):
        self.library = list(self.studio.items())
        for key, v in self.studio.db.library.items():
            self.library.append(
                dict(
                    id=key,
                    kind="Part" if v.get("reference") else "Asset",
                    name=v["name"],
                    source=v.get("source") or v.get("workshop", {}).get("name", "Game"),
                    categories=v["categories"],
                )
            )
        self.filter()

    def filter(self):
        group = self.kind.currentIndex()
        kinds = [("Draft", "MCP", "World"), ("Tile",), ("Asset",), ("Part",)][group]
        q = self.query.text().strip().casefold()
        self.rows = sorted(
            [
                i for i in self.library
                if i["kind"] in kinds
                and (not q or q in str(i).casefold() or q in i["name"].replace("_", " ").casefold())
            ],
            key=lambda i: (kinds.index(i["kind"]), i["name"].lower()),
        )
        previous = self.list.currentItem()
        key = previous.data(Qt.UserRole) if previous else None
        self.list.clear()
        for item in self.rows:
            name = item["name"]
            subtitle = item.get("source", item["kind"])
            if item["kind"] == "Tile":
                subtitle += f"  ·  {item['size'] * 64} m"
            if item["kind"] == "Asset" and subtitle == "Game":
                self.list.addItem(name.removeprefix("env_").replace("_", " ").capitalize())
            else:
                self.list.addItem(f"{name}\n{subtitle}")
            current = self.list.item(self.list.count() - 1)
            current.setData(Qt.UserRole, item["id"])
            if key == item["id"]:
                self.list.setCurrentItem(current)
            current.setToolTip(name + "\n" + subtitle + "\n" + item["id"])
        self.library_actions()
        self.tile_button.setVisible(group == 1)
        self.extract_button.setVisible(group == 1)
        hint = [
            "Imports create separate drafts",
            "Linked tiles retain native data",
            "Open a draft to place assets" if not self.draft else "",
            "Preview only. Parts cannot be written as terrain.",
        ][group]
        count = len(self.rows)
        results = "1 result" if count == 1 else f"{count:,} results"
        self.hint.setText(f"{results} · {hint}" if hint else results)

    def library_actions(self):
        index = self.list.currentRow()
        item = self.rows[index] if 0 <= index < len(self.rows) else None
        kind = item["kind"] if item else None
        action = ["Open", "Import as draft", "Place at target", "Add reference"][self.kind.currentIndex()]
        if kind in ("World", "MCP"):
            action = "Import as draft"
        self.open_button.setText(action)
        self.open_button.setEnabled(item is not None and (kind not in ("Asset", "Part") or self.draft is not None))
        self.tile_button.setEnabled(kind == "Tile" and self.draft is not None)
        self.extract_button.setEnabled(kind == "Tile")

    def current(self):
        i = self.list.currentRow()
        if i < 0:
            raise ValueError("Select a library entry first.")
        return self.rows[i]

    @guarded
    def new(self):
        name, ok = QInputDialog.getText(self, "New draft", "Name")
        if not ok:
            return
        size, ok = QInputDialog.getItem(
            self, "New draft", "Side length in cells", ["4", "8", "16", "32"], 2, False
        )
        if not ok:
            return
        with self.lock:
            d = self.studio.create(name, size=int(size))
        self.show_draft(d, True)

    @guarded
    def open_item(self):
        row = self.current()
        if row["kind"] in ("Asset", "Part"):
            asset = Asset(row["id"], float(self.target[0]), float(self.target[1]))
            self.edit(lambda d: d["assets"].append(asdict(asset)))
            self.select(self.scene.editable - 1)
        elif row["kind"] == "Draft":
            self.show_draft(self.studio.read(row["id"]), True)
        else:
            with self.lock:
                d = self.studio.create(row["name"][:48].strip(" ."), row["id"])
            self.show_draft(d, True)
            if row["kind"] == "Tile":
                n = row["size"]
                self.target[:2] = 32 * (n % 2)
                self.distance = 95 * n
                self.queue()

    @guarded
    def extract_tile(self):
        row = self.current()
        if (
            QMessageBox.question(
                self,
                "Extract tile",
                "Copy only terrain heights and known assets? The original stays intact. Paint layers, clutter and gameplay features will be absent from this copy.",
                defaultButton=QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        with self.lock:
            d = self.studio.create(row["name"][:36].strip(" .") + " copy", row["id"], extract=True)
        self.show_draft(d, True)
        self.target[:2] = 32 * (row["size"] % 2)
        self.distance = 95 * row["size"]
        self.queue()

    @guarded
    def place_tile(self):
        row = self.current()
        x, y = map(lambda v: math.floor(v / 64), self.target[:2])
        rotation, ok = QInputDialog.getItem(
            self, "Link tile", f"Rotation at cell ({x}, {y})", ["0", "90", "180", "270"], 0, False
        )
        if ok:
            self.edit(lambda d: d["tiles"].append(asdict(Placement(row["id"], x, y, int(rotation) // 90))))

    def edit(self, fn):
        if not self.draft:
            raise ValueError("Open a draft first.")
        with self.lock:
            d = self.studio.read(self.draft["id"], self.draft["revision"])
            fn(d)
            self.studio.save(d)
        self.show_draft(d)

    @guarded
    def change(self, remove=False):
        i = self.selected
        if not self.scene or not 0 <= i < self.scene.editable:
            return
        if remove:
            self.edit(lambda d: remove_objects(d, {i}))
        else:
            values = {k: v.value() for k, v in self.fields.items()}
            self.edit(lambda d: d["assets"][i].update(values))
            self.select(i)

    @guarded
    def history_step(self, redo=False):
        if not self.draft:
            return
        with self.lock:
            d = self.studio.restore(self.draft["id"], self.draft["revision"], redo)
        self.show_draft(d)

    @guarded
    def check_groups(self):
        if not self.draft or not self.nodes:
            raise ValueError("Group models before comparing collections.")
        dialog = QDialog(self)
        dialog.setWindowTitle("Compare collections")
        form = QFormLayout(dialog)
        source, target = ChoiceBox(), ChoiceBox()
        for field in (source, target):
            field.addItems(self.nodes)
        if self.tree.currentItem():
            source.setCurrentText(self.current_group())
        form.addRow("Models", source)
        form.addRow("Obstacles", target)
        paint = QLineEdit()
        paint.setPlaceholderText("Optional RRGGBB")
        form.addRow("Obstacle paint", paint)
        gap = QDoubleSpinBox()
        gap.setRange(0, 64)
        gap.setValue(0.1)
        form.addRow("Vertical gap (m)", gap)
        tops = QCheckBox("Only matching top heights (±2 mm)")
        form.addRow(tops)
        above = QCheckBox("Only objects protruding above obstacles")
        tops.toggled.connect(above.setDisabled)
        form.addRow(above)
        auto = QCheckBox("Recheck on each draft edit")
        auto.setChecked(self.watch is not None)
        form.addRow(auto)
        actions = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        actions.accepted.connect(dialog.accept)
        actions.rejected.connect(dialog.reject)
        form.addRow(actions)
        if dialog.exec():
            settings = dict(
                source=source.currentText(),
                target=target.currentText(),
                paint=paint.text().strip(),
                vertical_gap=gap.value(),
                matching_tops=tops.isChecked(),
                above_only=above.isChecked() and not tops.isChecked(),
            )
            self.watch = settings if auto.isChecked() else None
            self.compare(settings)
            self.upload()

    def compare(self, settings):
        result = collection_clearance(self.draft, self.scene, self.models, **settings)
        self.problems.clear()
        self.hits = result["pairs"]
        self.report.setText(
            f"{len(self.hits)}{'+' if result['limited'] else ''} possible conflicts · "
            f"{len(result['missing'])} unresolved · {'watching edits' if self.watch else 'visual bounds'}"
        )
        self.problems.addItems([f"#{p['a']} × #{p['b']}  ·  {p['overlap']:.2f} m" for p in self.hits])

    def group_panel(self, side):
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(12)
        self.tree.setMinimumHeight(60)
        self.tree.itemChanged.connect(self.visibility_changed)
        self.tree.itemDoubleClicked.connect(lambda *_: self.frame_group())
        side.addWidget(self.tree, 1)
        self.group_hint = label("Ctrl-click models, then choose Group to create a collection.")
        self.group_hint.setAlignment(Qt.AlignTop)
        side.addWidget(self.group_hint)
        self.nodes = {}
        self.picks = set()
        self.solo = ""
        self.paths = {}
        row = QHBoxLayout()
        side.addLayout(row)
        self.solo_button = button(row, "Solo", self.isolate)
        self.show_all_button = button(row, "Show all", self.show_all)
        row = QHBoxLayout()
        side.addLayout(row)
        self.assign = button(row, "Group", self.assign_picks)
        self.assign.setToolTip("Ctrl-click models to select several, then assign a collection path.")
        self.transform = button(row, "Transform…", self.move_group)
        self.tree.currentItemChanged.connect(self.group_actions)
        self.group_actions()

    def group_actions(self):
        selected = self.tree.currentItem() is not None
        self.solo_button.setEnabled(selected)
        self.transform.setEnabled(selected)
        self.show_all_button.setEnabled(bool(self.nodes))
        self.tree.setVisible(bool(self.nodes))
        self.group_hint.setVisible(not self.nodes)

    def current_group(self):
        item = self.tree.currentItem()
        if not item:
            raise ValueError("Select a collection in the tree.")
        return item.data(0, Qt.UserRole)

    def rebuild_tree(self, reset):
        previous = (
            {}
            if reset
            else {
                path: (item.isExpanded(), item.checkState(0), item.isSelected())
                for path, item in self.nodes.items()
            }
        )
        self.tree.blockSignals(True)
        try:
            self.tree.clear()
            self.nodes.clear()
            self.paths = {i: path for path, ids in self.draft.get("groups", {}).items() for i in ids}
            for path, count in group_counts(self.draft).items():
                parent, _, name = path.rpartition("/")
                if path in self.draft.get("instances", {}):
                    name += " [linked]"
                item = QTreeWidgetItem(self.nodes.get(parent, self.tree), [f"{name}  ·  {count:,}"])
                item.setData(0, Qt.UserRole, path)
                item.setToolTip(0, path + "   ·   Double-click to frame")
                expanded, state, selected = previous.get(path, (False, Qt.Checked, False))
                item.setCheckState(0, state)
                item.setExpanded(expanded)
                if selected:
                    self.tree.setCurrentItem(item)
                self.nodes[path] = item
            if reset or self.solo not in self.nodes:
                self.solo = ""
        finally:
            self.tree.blockSignals(False)
        self.group_actions()
        self.compare_button.setEnabled(bool(self.nodes))

    def visible_indices(self):
        if self.solo:
            return members(self.draft, self.solo)
        hidden = [path for path, node in self.nodes.items() if node.checkState(0) == Qt.Unchecked]
        if not hidden:
            return None
        visible = set(range(len(self.scene.objects)))
        for path in hidden:
            visible.difference_update(members(self.draft, path))
        return visible

    def visibility_changed(self, item=None, column=0):
        if not self.scene:
            return
        if item:
            self.solo = ""
        self.select(-1)
        self.upload()

    @guarded
    def isolate(self):
        name = self.current_group()
        self.solo = "" if name == self.solo else name
        self.visibility_changed()

    def show_all(self):
        self.solo = ""
        self.tree.blockSignals(True)
        for node in self.nodes.values():
            node.setCheckState(0, Qt.Checked)
        self.tree.blockSignals(False)
        self.visibility_changed()

    @guarded
    def frame_group(self):
        ids = members(self.draft, self.current_group())
        points = np.array([(a.x, a.y, a.z) for a in (self.scene.objects[i] for i in ids)])
        self.target = (points.min(axis=0) + points.max(axis=0)) / 2
        self.distance = max(24, float(np.ptp(points, axis=0).max()) * 1.4)
        self.canvas.setFocus()
        self.queue()

    @guarded
    def assign_picks(self):
        if not self.picks:
            raise ValueError("Select an editable model. Ctrl-click to add more.")
        initial = self.current_group() if self.tree.currentItem() else ""
        path, ok = QInputDialog.getText(
            self, "Group models", "Collection path (e.g. Subway/Stations). Blank to ungroup.", text=initial
        )
        if ok:
            self.edit(lambda d: assign_group(d, self.picks, path.strip()))

    @guarded
    def move_group(self):
        path = self.current_group()
        dialog = QDialog(self)
        dialog.setWindowTitle("Transform collection")
        form = QFormLayout(dialog)
        form.addRow(
            label(
                f"{path} · {len(members(self.draft, path)):,} models\nTerrain stays fixed. Changes save immediately."
            )
        )
        target = QLineEdit(path)
        form.addRow("Collection path", target)
        duplicate = QCheckBox("Duplicate into new path")
        form.addRow(duplicate)
        linked = QCheckBox("Link new copy to source")
        linked.setEnabled(False)
        duplicate.toggled.connect(linked.setEnabled)
        form.addRow(linked)
        unlink = QCheckBox("Make independent")
        if path in self.draft.get("instances", {}):
            form.addRow(unlink)
            duplicate.setEnabled(False)
            target.setReadOnly(True)
        offsets = []
        for title in ("Move X (m)", "Move Y (m)", "Move Z (m)", "Rotate (°)"):
            field = QDoubleSpinBox()
            field.setRange(-4096, 4096)
            field.setDecimals(3)
            form.addRow(title, field)
            offsets.append(field)
        actions = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        actions.accepted.connect(dialog.accept)
        actions.rejected.connect(dialog.reject)
        form.addRow(actions)
        if dialog.exec():
            dest = target.text().strip()
            if unlink.isChecked():
                self.edit(lambda d: unlink_group(d, path))
                return
            if duplicate.isChecked() and linked.isChecked():
                self.edit(lambda d: instance_group(d, path, dest, *(field.value() for field in offsets)))
                return
            self.edit(
                lambda d: transform_group(
                    d,
                    path,
                    *(field.value() for field in offsets),
                    destination=dest if dest != path else None,
                    duplicate=duplicate.isChecked(),
                )
            )

    def poll(self):
        try:
            if self.draft:
                path = self.studio.path(self.draft["id"])
                if path.stat().st_mtime_ns != self.modified:
                    self.show_draft(self.studio.read(self.draft["id"]))
            if self.studio.folder.exists() and self.studio.folder.stat().st_mtime_ns != self.list_stamp:
                self.refresh()
                self.list_stamp = self.studio.folder.stat().st_mtime_ns
        except Exception as exc:
            self.status.setText(str(exc))

    list_stamp = 0

    def show_draft(self, d, reset=False):
        if reset:
            self.watch = None
            self.cutaway.setChecked(False)
        self.linked = linked_indices(d)
        history = self.studio.history(d)
        self.undo.setEnabled(bool(history["undo"]))
        self.redo.setEnabled(bool(history["redo"]))
        self.scene = Scene(self.studio, d)
        self.draft = d
        self.rebuild_tree(reset)
        self.modified = self.studio.path(d["id"]).stat().st_mtime_ns
        if self.studio.read(d["id"])["revision"] != d["revision"]:
            self.modified = 0
        self.setWindowTitle(f"{d['name']} — World Studio")
        self.revision.setText(f"Revision {d['revision']} · Saved locally")
        self.export_action.setEnabled(True)
        self.check_button.setEnabled(True)
        self.problems.clear()
        self.hits = []
        self.report.setText("Run Check overlaps for this revision.")
        self.select(-1)
        if self.watch:
            try:
                self.compare(self.watch)
            except ValueError as exc:
                self.report.setText(str(exc))
                self.watch = None
        self.upload()
        if reset:
            self.home()
            self.refresh()

    def home(self):
        if not self.scene:
            return
        self.target = np.array([0.0, 0.0, 0.0])
        if self.scene.editable and not self.draft["native_base"]:
            points = np.array([(a.x, a.y, a.z) for a in self.scene.objects[: self.scene.editable]])
            self.target = (points.min(axis=0) + points.max(axis=0)) / 2
            self.distance = max(24, float(np.ptp(points, axis=0).max()) * 1.12)
        else:
            self.distance = self.scene.size * 75
        self.angle, self.tilt = 0, 64
        self.queue()

    def overhead(self):
        self.tilt, self.angle = 90, 0
        self.queue()

    def focus(self):
        if self.selected < 0:
            return
        a = self.scene.objects[self.selected]
        self.target = np.array([a.x, a.y, a.z], float)
        self.distance = min(self.distance, 24)
        self.queue()

    def select(self, i, additive=False):
        if not self.scene or not 0 <= i < len(self.scene.objects):
            i = -1
        self.selected = i
        editable = i >= 0 and i < self.scene.editable and i not in self.linked
        if not additive:
            self.picks.clear()
        if editable:
            if additive and i in self.picks:
                self.picks.remove(i)
            else:
                self.picks.add(i)
        self.assign.setText(f"Group ({len(self.picks)})…" if self.picks else "Group…")
        self.assign.setEnabled(bool(self.picks))
        self.apply.setEnabled(editable)
        self.remove.setEnabled(editable)
        self.focus_button.setEnabled(i >= 0)
        self.detail.setVisible(i >= 0)
        self.properties.setVisible(i >= 0)
        if i >= 0:
            a = self.scene.objects[i]
            meta = self.scene.db.library.get(a.asset_id, {})
            self.selection.setText(f"#{i}  " + meta.get("name", "Unknown asset"))
            source = meta.get("source") or meta.get("workshop", {}).get("name", "Game")
            kind = (
                "Linked instance"
                if i in self.linked
                else "Reference"
                if meta.get("reference")
                else "Editable"
                if editable
                else "Linked tile"
            )
            details = [f"{source} · {kind} · Z {a.z:.2f} m", self.paths.get(i)]
            self.detail.setText("\n".join(filter(None, details)))
        else:
            self.selection.setText("Click a model to inspect it.")
        for key, field in self.fields.items():
            field.setEnabled(editable)
            field.setValue(self.draft["assets"][i][key] if editable else getattr(a, key) if i >= 0 else 0)
        self.queue()

    @guarded
    def check(self):
        if not self.scene:
            return
        self.watch = None
        result = intersections(self.scene, self.models)
        self.hits = result["pairs"]
        self.report.setText(
            f"{len(self.hits)}{'+' if result['limited'] else ''} surface intersections · checks include intentional contact"
        )
        self.problems.clear()
        self.problems.addItems([f"#{p['a']}   ×   #{p['b']}" for p in self.hits])
        self.upload()

    def show_pair(self, i):
        if i >= 0:
            self.select(self.hits[i]["a"])
            self.focus()

    def upload(self):
        if not self.scene:
            return
        marked = {pair[key] for pair in self.hits for key in ("a", "b")}
        stats = self.renderer.upload(
            self.scene, self.models, self.collision.isChecked(), marked, visible=self.visible_indices()
        )
        self.status.setText(
            (f"Solo {self.solo}   ·   " if self.solo else "")
            + f"{len(self.scene.objects):,} objects"
            + "".join(f"   ·   {v:,} {k}" for k, v in stats.items())
            + (
                f"    /    {len(self.scene.warnings)} unresolved tiles    " + self.scene.warnings[0][:75]
                if self.scene.warnings
                else ""
            )
        )
        self.status.setToolTip("\n".join(self.scene.warnings))
        self.queue()

    def queue(self):
        if not self.draw_timer.isActive():
            self.draw_timer.start(12)

    def draw(self):
        if not self.scene:
            return
        w, h = self.canvas.width(), self.canvas.height()
        pixels = self.renderer.render(
            w,
            h,
            self.target,
            self.distance,
            self.angle,
            self.tilt,
            self.selected,
            self.grid.isChecked(),
            clip_above=self.ceiling.value() if self.cutaway.isChecked() else None,
            hide_ground=self.cutaway.isChecked(),
        )
        self.canvas.setPixmap(
            QPixmap.fromImage(QImage(pixels, w, h, w * 4, QImage.Format_RGBA8888).mirrored())
        )

    @guarded
    def export(self):
        if not self.draft:
            return
        name, ok = QInputDialog.getText(
            self, "Export new world", "New World Builder name", text=self.draft["name"][:30] + " export"
        )
        if not ok:
            return
        refs = sum(a["asset_id"].startswith("shape:") for a in self.draft["assets"])
        if (
            refs
            and QMessageBox.question(
                self,
                "Preview references",
                f"Export without {refs} mod parts or blocks? They stay in the draft.",
                defaultButton=QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        with self.lock:
            d = self.studio.read(self.draft["id"], self.draft["revision"])
            result = self.studio.export(d, name, False, bool(refs))
        density = ""
        if result["dense_cells"]:
            density = (
                f" {len(result['dense_cells'])} cells contain 10,000 or more assets. "
                f"The busiest has {result['busiest_cell']:,}. Check performance in game."
            )
        QMessageBox.information(
            self,
            "World exported",
            f"Created {name} with {result['generated_tiles']} generated tiles.{density} Restart World Builder to load it.",
        )

    def closeEvent(self, event):
        self.draw_timer.stop()
        self.timer.stop()
        self.renderer.close()
        super().closeEvent(event)


def launch(game, user):
    # PySide wheels omit the distribution's desktop theme plugins.
    if sys.platform.startswith("linux"):
        lib = Path("/usr/lib")
        plugins = lib / "qt6/plugins"
        paths = QCoreApplication.libraryPaths()
        if plugins.is_dir() and str(plugins) not in paths and (lib / f"libQt6Core.so.{qVersion()}").is_file():
            QCoreApplication.setLibraryPaths([*paths, str(plugins)])
    app = QApplication([])
    app.setApplicationName("World Studio")
    window = Window(game, user)
    window.show()
    return app.exec()
