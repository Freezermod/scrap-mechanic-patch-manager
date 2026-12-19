"""World Studio desktop client. The MCP and UI edit the same versioned drafts."""

import math
from dataclasses import asdict
from functools import wraps

import numpy as np
from filelock import FileLock
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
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
    QSplitter,
)
from projects import Projects
from studio import Studio, Scene
from viewport import Renderer
from models import Models
from tile_format import Asset
from world_format import Placement
from intersection import intersections

STYLE = """
QWidget {background:#172129;color:#e6eef1;font:14px 'Inter';}
QLabel#title {font-weight:700;font-size:18px;color:#eff6f5;}
QLabel#muted {color:#96b1bc;font-size:12px;}
QLabel#status {background:#21343e;color:#b5d9da;padding:7px;}
QPushButton,QLineEdit,QComboBox,QDoubleSpinBox {padding:7px;border:1px solid #374d59;background:#23353f;border-radius:5px;}
QPushButton:hover {background:#304855;}
QPushButton:checked,QPushButton#primary {background:#47c9af;color:#11262b;font-weight:600;}
QPushButton:disabled {color:#79909a;background:#24323a;}
QListWidget {background:#111c23; border:1px solid #30444e;border-radius:5px;}
QListWidget::item {padding:6px;}
QListWidget::item:selected {background:#275a5b;color:white;}
QSplitter::handle {background:#101820;}
"""


def guarded(fn):
    @wraps(fn)
    def call(self, *args):
        try:
            return fn(self, *args)
        except Exception as exc:
            QMessageBox.warning(self, "World Studio", str(exc))

    return call


def label(text, style="muted"):
    result = QLabel(text)
    result.setObjectName(style)
    result.setTextFormat(Qt.PlainText)
    result.setWordWrap(True)
    return result


def button(layout, text, handler, primary=False, toggle=False):
    b = QPushButton(text)
    if primary:
        b.setObjectName("primary")
    b.setCheckable(toggle)
    b.clicked.connect(lambda: handler())
    layout.addWidget(b)
    return b


class Canvas(QLabel):
    def __init__(self, window):
        super().__init__()
        self.win = window
        self.setMinimumSize(360, 300)
        self.setScaledContents(True)
        self.setText("Open a project or create a draft")
        self.setAlignment(Qt.AlignCenter)
        self.start = None
        self.setStyleSheet("background:#102028;color:#acc3cc")
        self.setSizePolicy(self.sizePolicy().Policy.Ignored, self.sizePolicy().Policy.Ignored)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self.win, "draw_timer"):
            self.win.queue()

    def wheelEvent(self, event):
        self.win.distance = max(0.4, min(5000, self.win.distance * math.exp(-event.angleDelta().y() / 740)))
        self.win.queue()

    def mousePressEvent(self, event):
        self.start = self.last = event.position()

    def mouseMoveEvent(self, event):
        if self.start is None:
            return
        delta = event.position() - self.last
        self.last = event.position()
        w = self.win
        if event.buttons() & Qt.LeftButton and not event.modifiers() & Qt.ShiftModifier:
            w.angle -= delta.x() * 0.35
            w.tilt = min(90, max(-8, w.tilt + delta.y() * 0.35))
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
            self.win.select(self.win.renderer.pick(int(event.position().x()), int(event.position().y())))
        self.start = None

    def mouseDoubleClickEvent(self, event):
        if self.win.scene:
            self.win.select(self.win.renderer.pick(int(event.position().x()), int(event.position().y())))
            self.win.focus()


class Window(QMainWindow):
    def __init__(self, game, user):
        super().__init__()
        self.setWindowTitle("World Studio  /  Scrap Mechanic")
        self.resize(1440, 870)
        self.studio = Studio(Projects(game, user))
        self.lock = FileLock(self.studio.db.root / "editor.lock", timeout=5)
        self.models = Models(self.studio.db)
        self.renderer = Renderer()
        self.scene = self.draft = None
        self.target = np.zeros(3)
        self.distance, self.angle, self.tilt = 400, 20, 48
        self.selected = -1
        self.rows = []
        self.hits = []
        self.library = []
        self.draw_timer = QTimer(self)
        self.draw_timer.setSingleShot(True)
        self.draw_timer.timeout.connect(self.draw)
        base = QWidget()
        self.setCentralWidget(base)
        root = QVBoxLayout(base)
        top = QHBoxLayout()
        root.addLayout(top)
        top.addWidget(label("World Studio", "title"))
        top.addSpacing(14)
        self.title = label("Local workspace")
        top.addWidget(self.title, 1)
        button(top, "New draft", self.new)
        button(top, "Frame scene", self.home)
        button(top, "Top view", self.overhead)
        self.grid = button(top, "Grid", self.queue, toggle=True)
        self.collision = button(top, "Collision", self.upload, toggle=True)
        button(top, "Check overlaps", self.check)
        button(top, "Export world", self.export, True)
        split = QSplitter()
        root.addWidget(split, 1)
        left = QWidget()
        side = QVBoxLayout(left)
        side.addWidget(label("LIBRARY"))
        self.kind = QComboBox()
        self.kind.addItems(["Projects", "Tiles", "Terrain assets", "Mod parts"])
        side.addWidget(self.kind)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search name, pack or ID")
        side.addWidget(self.query)
        self.list = QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side.addWidget(self.list, 1)
        self.hint = label("")
        side.addWidget(self.hint)
        self.open_button = button(side, "Open", self.open_item, True)
        self.extract_button = button(side, "Extract editable copy", self.extract_tile)
        self.tile_button = button(side, "Link tile at target", self.place_tile)
        button(side, "Refresh library", self.refresh)
        split.addWidget(left)
        self.canvas = Canvas(self)
        split.addWidget(self.canvas)
        right = QWidget()
        panel = QVBoxLayout(right)
        panel.addWidget(label("SELECTION"))
        self.selection = label("Click a model to inspect it", "title")
        panel.addWidget(self.selection)
        self.detail = label("")
        panel.addWidget(self.detail)
        form = QFormLayout()
        panel.addLayout(form)
        self.fields = {}
        for key, name in [("x", "X   m"), ("y", "Y   m"), ("z", "Height   m"), ("yaw", "Yaw   °")]:
            field = QDoubleSpinBox()
            field.setRange(-100000, 100000)
            field.setDecimals(3)
            field.setSingleStep(5 if key == "yaw" else 0.25)
            form.addRow(name, field)
            self.fields[key] = field
        row = QHBoxLayout()
        panel.addLayout(row)
        self.apply = button(row, "Apply", self.change)
        self.remove = button(row, "Remove", lambda: self.change(True))
        button(row, "Focus", self.focus)
        panel.addWidget(label("OVERLAPS"))
        self.report = label("Check nearby surfaces for intersections. Intentional joins may appear.")
        panel.addWidget(self.report)
        self.problems = QListWidget()
        panel.addWidget(self.problems, 1)
        self.problems.currentRowChanged.connect(self.show_pair)
        panel.addWidget(label("Drag to orbit · Right drag to pan\nWheel to zoom · Double-click to focus"))
        split.addWidget(right)
        split.setSizes([255, 925, 260])
        split.setStretchFactor(1, 1)
        self.status = label("Open an MCP recipe, native world or tile to create a separate draft.", "status")
        root.addWidget(self.status)
        self.kind.currentIndexChanged.connect(self.filter)
        self.query.textChanged.connect(self.filter)
        self.list.itemDoubleClicked.connect(lambda *_: self.open_item())
        self.refresh()
        self.select(-1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1200)
        drafts = [i for i in self.library if i["kind"] == "Draft"]
        if drafts:
            self.open_latest(drafts)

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
        q = self.query.text().casefold()
        self.rows = sorted(
            [i for i in self.library if i["kind"] in kinds and q in str(i).casefold()],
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
            self.list.addItem(f"{name}\n{subtitle}")
            current = self.list.item(self.list.count() - 1)
            current.setData(Qt.UserRole, item["id"])
            if key == item["id"]:
                self.list.setCurrentItem(current)
            self.list.item(self.list.count() - 1).setToolTip(name + "\n" + subtitle + "\n" + item["id"])
        self.open_button.setText(
            ["Open / import", "Import as draft", "Place at target", "Add reference"][group]
        )
        self.tile_button.setVisible(group == 1)
        self.extract_button.setVisible(group == 1)
        self.hint.setText(
            f"{len(self.rows)} results  ·  "
            + [
                "Imports create separate drafts",
                "Linked tiles retain native data",
                "Places at the camera target",
                "Preview only. Parts cannot be written as terrain.",
            ][group]
        )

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
            self.edit(lambda d: d["assets"].pop(i))
        else:
            values = {k: v.value() for k, v in self.fields.items()}
            self.edit(lambda d: d["assets"][i].update(values))
            self.select(i)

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
        self.scene = Scene(self.studio, d)
        self.draft = d
        self.modified = self.studio.path(d["id"]).stat().st_mtime_ns
        if self.studio.read(d["id"])["revision"] != d["revision"]:
            self.modified = 0
        self.title.setText(f"{d['name']}   /   Revision {d['revision']}   ·   Saved locally")
        self.problems.clear()
        self.hits = []
        self.report.setText("Run Check overlaps for this revision.")
        self.select(-1)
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

    def select(self, i):
        if not self.scene or not 0 <= i < len(self.scene.objects):
            i = -1
        self.selected = i
        editable = i >= 0 and i < self.scene.editable
        self.apply.setEnabled(editable)
        self.remove.setEnabled(editable)
        self.selection.setText("No selection")
        self.detail.setText("Click a model to inspect it.")
        if i >= 0:
            a = self.scene.objects[i]
            meta = self.scene.db.library.get(a.asset_id, {})
            self.selection.setText(str(i) + "  " + meta.get("name", "Unknown asset"))
            source = meta.get("source") or meta.get("workshop", {}).get("name", "Game")
            kind = "Reference" if meta.get("reference") else "Editable" if editable else "Linked tile"
            self.detail.setText(f"{source}\n{kind}  ·  World Z {a.z:.2f} m")
        for key, field in self.fields.items():
            field.setEnabled(editable)
            field.setValue(self.draft["assets"][i][key] if editable else getattr(a, key) if i >= 0 else 0)
        self.queue()

    @guarded
    def check(self):
        if not self.scene:
            return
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
        stats = self.renderer.upload(self.scene, self.models, self.collision.isChecked(), marked)
        self.status.setText(
            f"{len(self.scene.objects):,} objects    /    "
            + "   ·   ".join(f"{v:,} {k}" for k, v in stats.items())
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
            w, h, self.target, self.distance, self.angle, self.tilt, self.selected, self.grid.isChecked()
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
    app = QApplication([])
    app.setStyleSheet(STYLE)
    window = Window(game, user)
    window.show()
    return app.exec()
