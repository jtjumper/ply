"""Ply: a desktop chess game review. Qt via PySide6, no browser."""

from __future__ import annotations

import html
import json
import math
import os
import sys
import threading
from pathlib import Path

import chess
from PySide6.QtCore import QByteArray, QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPen,
    QPolygonF,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pieces import PIECES
from traps import TRAPS
from ply_lib import (
    LABELS,
    MARKS,
    PRIMARY_OPTIONS,
    EngineError,
    GameData,
    ReviewMove,
    Stopped,
    UciEngine,
    annotate,
    format_eval,
    is_key_moment,
    load_pgn,
    rating_estimate,
    review_game,
    side_accuracy,
    stage_accuracy,
)

INK = "#1c1712"
INK2 = "#271f18"
PANEL = "#32281f"
LINE = "#4a3c2e"
IVORY = "#f6efe4"
DIM = "#cbbba6"
BRASS = "#e0a24b"
LIGHT = "#f0d9b5"
DARK = "#b58863"
LAST = "#c9a227"
BLUNDER = "#e15d4a"
ARROW = "#3ecf8e"

_PIECE_RENDERERS: dict[str, QSvgRenderer] = {}


def piece_renderer(symbol: str) -> QSvgRenderer:
    renderer = _PIECE_RENDERERS.get(symbol)
    if renderer is None:
        renderer = QSvgRenderer(QByteArray(PIECES[symbol].encode()))
        _PIECE_RENDERERS[symbol] = renderer
    return renderer

CONFIG = Path.home() / ".config" / "ply" / "config.json"
DEPTHS = (8, 10, 12, 14, 16, 18, 20)

STYLESHEET = f"""
QMainWindow, QDialog, QWidget {{
    background: {INK};
    color: {IVORY};
    font-family: "DejaVu Sans";
    font-size: 13px;
}}
QLabel {{ background: transparent; color: {IVORY}; }}
QPushButton {{
    background: {PANEL};
    color: {IVORY};
    border: none;
    padding: 8px 12px;
}}
QPushButton:hover {{ background: {LINE}; }}
QPushButton#brass {{
    background: {BRASS};
    color: {INK};
    font-weight: 600;
}}
QPushButton#brass:hover {{ background: #f0b86a; }}
QComboBox, QLineEdit, QTextEdit, QListWidget, QTreeWidget {{
    background: {INK2};
    color: {IVORY};
    border: 1px solid {LINE};
    padding: 4px;
    selection-background-color: #4a3b28;
    selection-color: {IVORY};
}}
QComboBox::drop-down {{ border: none; width: 18px; }}
QTreeWidget {{ border: none; }}
QHeaderView::section {{
    background: {PANEL};
    color: {DIM};
    border: none;
    padding: 4px 6px;
}}
QCheckBox {{ background: transparent; spacing: 8px; }}
QTreeWidget::item:selected {{ background: #4a3b28; color: {IVORY}; }}
QListWidget::item:selected {{ background: {BRASS}; color: {INK}; }}
"""


def bundled_stockfish() -> Path | None:
    names = ("stockfish.exe", "stockfish") if os.name == "nt" else ("stockfish",)
    roots = [Path(sys.executable).resolve().parent] if getattr(sys, "frozen", False) else [Path(__file__).resolve().parent]
    if getattr(sys, "frozen", False):
        roots.append(Path(sys.executable).resolve().parent / "_internal")
    for root in roots:
        for name in names:
            path = root / name
            if path.is_file() and (os.name == "nt" or os.access(path, os.X_OK)):
                return path
    return None


def load_config() -> dict:
    if CONFIG.is_file():
        try:
            data = json.loads(CONFIG.read_text())
        except json.JSONDecodeError:
            data = {}
    else:
        data = {}
    engines = data.get("engines") or []
    bundled = bundled_stockfish()
    if bundled and not any(item.get("path") == str(bundled) for item in engines):
        engines.insert(0, {"name": "Stockfish 18", "path": str(bundled), "options": {}})
    data["engines"] = engines
    data.setdefault("selected", engines[0]["path"] if engines else "")
    data.setdefault("depth", 14)
    return data


def save_config(data: dict) -> None:
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(data, indent=2))


class BoardView(QWidget):
    def __init__(self, app: "App") -> None:
        super().__init__()
        self.app = app
        self.setMinimumSize(360, 360)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        self.app.paint_board(painter)
        painter.end()

    def mousePressEvent(self, event) -> None:
        self.app.board_press(event.position().x(), event.position().y())


class EvalBar(QWidget):
    def __init__(self, app: "App") -> None:
        super().__init__()
        self.app = app
        self.setFixedWidth(22)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        self.app.paint_eval(painter)
        painter.end()


class GraphView(QWidget):
    def __init__(self, app: "App") -> None:
        super().__init__()
        self.app = app
        self.setFixedHeight(88)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        self.app.paint_graph(painter)
        painter.end()

    def mousePressEvent(self, event) -> None:
        self.app.graph_click(event.position().x())


class App(QMainWindow):
    progress_sig = Signal(object, int, int)
    done_sig = Signal(bool)
    error_sig = Signal(str)
    retry_sig = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Ply")
        self.resize(1180, 760)
        self.setMinimumSize(880, 640)
        host = QApplication.instance()
        if host is not None:
            host.setStyle("Fusion")
            if not host.styleSheet():
                host.setStyleSheet(STYLESHEET)
        self.config_data = load_config()
        self.games: list[GameData] = []
        self.game_index = 0
        self.cursor = -1
        self.reviews: list[ReviewMove] | None = None
        self.trap_note: str | None = None
        self.sandbox_mode: str | None = None
        self.sandbox_root = ""
        self.sandbox_moves: list[str] = []
        self.sandbox_line: list[str] = []
        self.sandbox_ply = 0
        self.sandbox_human = "w"
        self.sandbox_wait = False
        self.pick: int | None = None
        self.flip = False
        self.show_best = True
        self.stop_flag = threading.Event()
        self.worker: threading.Thread | None = None
        self._filling = False
        self._build()
        self.progress_sig.connect(self._on_progress, Qt.ConnectionType.QueuedConnection)
        self.done_sig.connect(self._on_done, Qt.ConnectionType.QueuedConnection)
        self.error_sig.connect(self._on_error, Qt.ConnectionType.QueuedConnection)
        self.retry_sig.connect(self._on_retry, Qt.ConnectionType.QueuedConnection)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    @property
    def game(self) -> GameData | None:
        if not self.games:
            return None
        return self.games[min(self.game_index, len(self.games) - 1)]

    def _build(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        open_btn = QPushButton("Open PGN")
        open_btn.clicked.connect(self.open_pgn)
        bar.addWidget(open_btn)
        traps_btn = QPushButton("Traps")
        traps_btn.clicked.connect(self.open_traps)
        bar.addWidget(traps_btn)
        self.engine_box = QComboBox()
        self.engine_box.setMinimumWidth(220)
        self.engine_box.currentIndexChanged.connect(self._select_engine)
        bar.addWidget(self.engine_box)
        add_btn = QPushButton("Add engine")
        add_btn.clicked.connect(self.add_engine)
        bar.addWidget(add_btn)
        remove_btn = QPushButton("Remove")
        remove_btn.clicked.connect(self.remove_engine)
        bar.addWidget(remove_btn)
        options_btn = QPushButton("UCI options")
        options_btn.clicked.connect(self.edit_options)
        bar.addWidget(options_btn)
        self.depth_box = QComboBox()
        self.depth_box.addItems([str(depth) for depth in DEPTHS])
        self.depth_box.setFixedWidth(72)
        wanted = str(self.config_data.get("depth", 14))
        self.depth_box.setCurrentText(wanted if wanted in [str(d) for d in DEPTHS] else "14")
        self.depth_box.currentTextChanged.connect(self._save_depth)
        bar.addWidget(self.depth_box)
        self.review_btn = QPushButton("Review")
        self.review_btn.setObjectName("brass")
        self.review_btn.clicked.connect(self.toggle_review)
        bar.addWidget(self.review_btn)
        export_btn = QPushButton("Export PGN")
        export_btn.clicked.connect(self.export_pgn)
        bar.addWidget(export_btn)
        bar.addStretch(1)
        root.addLayout(bar)

        body = QHBoxLayout()
        body.setSpacing(12)
        left = QWidget()
        left_layout = QHBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)
        self.eval_bar = EvalBar(self)
        left_layout.addWidget(self.eval_bar)
        board_col = QVBoxLayout()
        board_col.setSpacing(8)
        self.board = BoardView(self)
        board_col.addWidget(self.board, 1)
        controls = QHBoxLayout()
        controls.setSpacing(6)
        for text, slot in (
            ("Start", self.to_start),
            ("Back", lambda: self.step(-1)),
            ("Forward", lambda: self.step(1)),
            ("End", self.to_end),
            ("Flip", self.toggle_flip),
        ):
            button = QPushButton(text)
            button.clicked.connect(slot)
            controls.addWidget(button)
        self.best_box = QCheckBox("Best move")
        self.best_box.setChecked(True)
        self.best_box.toggled.connect(self._toggle_best)
        controls.addWidget(self.best_box)
        controls.addStretch(1)
        board_col.addLayout(controls)
        left_layout.addLayout(board_col, 1)
        body.addWidget(left, 1)

        right = QWidget()
        right.setFixedWidth(390)
        side = QVBoxLayout(right)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(6)
        self.title_label = QLabel("No game")
        title_font = self.title_label.font()
        title_font.setPointSize(16)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        side.addWidget(self.title_label)
        self.players = QLabel("")
        self.players.setStyleSheet(f"color: {DIM}; background: transparent;")
        side.addWidget(self.players)
        self.white_acc = QLabel("White")
        self.black_acc = QLabel("Black")
        self.white_acc.setWordWrap(True)
        self.black_acc.setWordWrap(True)
        side.addWidget(self.white_acc)
        side.addWidget(self.black_acc)
        actions = QHBoxLayout()
        actions.setSpacing(6)
        for text, slot in (
            ("Line", self.show_line),
            ("Retry", self.start_retry),
            ("Moment", self.next_moment),
            ("Game", self.leave_sandbox),
        ):
            button = QPushButton(text)
            button.clicked.connect(slot)
            actions.addWidget(button)
        side.addLayout(actions)
        self.comment = QTextEdit()
        self.comment.setReadOnly(True)
        self.comment.setFixedHeight(230)
        side.addWidget(self.comment)
        self.graph = GraphView(self)
        side.addWidget(self.graph)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["", "Moves"])
        self.tree.setColumnWidth(0, 40)
        self.tree.setRootIsDecorated(False)
        self.tree.currentItemChanged.connect(self._tree_select)
        side.addWidget(self.tree, 1)
        self.status = QLabel("Add a UCI engine, then open a PGN.")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {DIM}; background: transparent;")
        side.addWidget(self.status)
        body.addWidget(right)
        root.addLayout(body, 1)
        self._refresh_engines()

    def eventFilter(self, obj, event) -> bool:
        if event.type() != QEvent.Type.KeyPress or not self.isActiveWindow():
            return super().eventFilter(obj, event)
        if isinstance(obj, (QLineEdit, QComboBox, QTextEdit)):
            return super().eventFilter(obj, event)
        key = event.key()
        if key == Qt.Key.Key_Left:
            self.step(-1)
            return True
        if key == Qt.Key.Key_Right:
            self.step(1)
            return True
        if key == Qt.Key.Key_Home:
            self.to_start()
            return True
        if key == Qt.Key.Key_End:
            self.to_end()
            return True
        if key == Qt.Key.Key_F:
            self.toggle_flip()
            return True
        return super().eventFilter(obj, event)

    def _engine_names(self) -> list[str]:
        return [item["name"] for item in self.config_data["engines"]]

    def _refresh_engines(self) -> None:
        self.engine_box.blockSignals(True)
        self.engine_box.clear()
        self.engine_box.addItems(self._engine_names())
        selected = self.config_data.get("selected", "")
        picked = 0
        for index, item in enumerate(self.config_data["engines"]):
            if item["path"] == selected:
                picked = index
                break
        if self.engine_box.count():
            self.engine_box.setCurrentIndex(picked)
            self.config_data["selected"] = self.config_data["engines"][picked]["path"]
        self.engine_box.blockSignals(False)

    def _current_engine(self) -> dict | None:
        index = self.engine_box.currentIndex()
        engines = self.config_data["engines"]
        if 0 <= index < len(engines):
            return engines[index]
        return None

    def _select_engine(self, _index: int = -1) -> None:
        item = self._current_engine()
        if item:
            self.config_data["selected"] = item["path"]
            save_config(self.config_data)

    def _save_depth(self, text: str) -> None:
        if not text:
            return
        self.config_data["depth"] = int(text)
        save_config(self.config_data)

    def _toggle_best(self, checked: bool) -> None:
        self.show_best = checked
        self.board.update()

    def add_engine(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(self, "Choose a UCI engine")
        if not path:
            return
        if not os.access(path, os.X_OK):
            QMessageBox.critical(self, "Ply", "That file is not executable.")
            return
        self.status.setText("Asking the engine who it is…")
        QApplication.processEvents()
        try:
            engine = UciEngine(path)
            try:
                identity = engine.handshake()
            finally:
                engine.close()
        except EngineError as exc:
            QMessageBox.critical(self, "Ply", str(exc))
            self.status.setText("That program did not answer as a UCI engine.")
            return
        name = identity.name or Path(path).name
        existing = [item["name"] for item in self.config_data["engines"]]
        if name in existing:
            name = f"{name} ({Path(path).name})"
        self.config_data["engines"].append({"name": name, "path": path, "options": {}})
        self.config_data["selected"] = path
        save_config(self.config_data)
        self._refresh_engines()
        self.status.setText(f"Added {identity.name}" + (f" · {identity.author}" if identity.author else ""))

    def remove_engine(self) -> None:
        item = self._current_engine()
        if not item:
            return
        self.config_data["engines"] = [eng for eng in self.config_data["engines"] if eng["path"] != item["path"]]
        self.config_data["selected"] = self.config_data["engines"][0]["path"] if self.config_data["engines"] else ""
        save_config(self.config_data)
        self._refresh_engines()

    def edit_options(self) -> None:
        item = self._current_engine()
        if not item:
            QMessageBox.information(self, "Ply", "Add a UCI engine first.")
            return
        self.status.setText("Reading UCI options…")
        QApplication.processEvents()
        try:
            engine = UciEngine(item["path"])
            try:
                identity = engine.handshake()
            finally:
                engine.close()
        except EngineError as exc:
            QMessageBox.critical(self, "Ply", str(exc))
            return
        options = [opt for opt in identity.options if opt.name in PRIMARY_OPTIONS]
        if not options:
            options = identity.options[:12]
        dialog = QDialog(self)
        dialog.setWindowTitle(identity.name or item["name"])
        layout = QVBoxLayout(dialog)
        saved = item.get("options") or {}
        fields: list[tuple[str, QWidget, str]] = []
        for opt in options:
            row = QHBoxLayout()
            label = QLabel(opt.name)
            label.setMinimumWidth(180)
            row.addWidget(label)
            current = str(saved.get(opt.name, opt.default))
            if opt.type == "check":
                widget: QWidget = QCheckBox()
                widget.setChecked(current.lower() == "true")
            elif opt.type == "combo" and opt.var:
                widget = QComboBox()
                widget.addItems(opt.var)
                if current in opt.var:
                    widget.setCurrentText(current)
            else:
                widget = QLineEdit(current)
                widget.setMinimumWidth(160)
            row.addWidget(widget, 1)
            layout.addLayout(row)
            fields.append((opt.name, widget, opt.type))

        def save() -> None:
            out = {}
            for name, widget, kind in fields:
                if kind == "check" and isinstance(widget, QCheckBox):
                    out[name] = "true" if widget.isChecked() else "false"
                elif isinstance(widget, QComboBox):
                    out[name] = widget.currentText()
                elif isinstance(widget, QLineEdit):
                    out[name] = widget.text()
            item["options"] = out
            save_config(self.config_data)
            dialog.accept()

        save_btn = QPushButton("Save")
        save_btn.setObjectName("brass")
        save_btn.clicked.connect(save)
        layout.addWidget(save_btn)
        self.status.setText(identity.name)
        dialog.exec()

    def open_pgn(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self,
            "Open a PGN",
            "",
            "PGN files (*.pgn);;Text (*.txt);;All files (*)",
        )
        if not path:
            return
        try:
            text = Path(path).read_text(errors="replace")
            games = load_pgn(text)
        except OSError as exc:
            QMessageBox.critical(self, "Ply", str(exc))
            return
        if not games:
            QMessageBox.critical(self, "Ply", "No games in that file.")
            return
        self.trap_note = None
        self.sandbox_mode = None
        self.pick = None
        self._load_games(games, Path(path).name)

    def open_traps(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Opening traps")
        dialog.resize(760, 480)
        layout = QVBoxLayout(dialog)
        row = QHBoxLayout()
        box = QListWidget()
        box.setMinimumWidth(240)
        for trap in TRAPS:
            box.addItem(f"{trap.name}   {trap.winner}")
        box.setCurrentRow(0)
        detail = QTextEdit()
        detail.setReadOnly(True)

        def show() -> None:
            trap = TRAPS[box.currentRow()]
            detail.setHtml(
                f"<p style='margin:0 0 8px 0; color:{BRASS}; font-weight:600;'>{html.escape(trap.name)}</p>"
                f"<p style='margin:0 0 8px 0; color:{DIM};'>{html.escape(trap.opening)} · {html.escape(trap.winner)} wins</p>"
                f"<p style='margin:0; color:{IVORY};'>{html.escape(trap.idea)}</p>"
            )

        box.currentRowChanged.connect(lambda _index: show())
        show()
        row.addWidget(box)
        row.addWidget(detail, 1)
        layout.addLayout(row, 1)
        buttons = QHBoxLayout()
        load_btn = QPushButton("Load")
        load_btn.setObjectName("brass")

        def load() -> None:
            row_index = box.currentRow()
            if row_index < 0:
                return
            self._load_trap(TRAPS[row_index])
            dialog.accept()

        load_btn.clicked.connect(load)
        box.itemDoubleClicked.connect(lambda _item: load())
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(dialog.reject)
        buttons.addWidget(load_btn)
        buttons.addWidget(close_btn)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        dialog.exec()

    def _load_trap(self, trap) -> None:
        games = load_pgn(trap.pgn)
        if not games:
            QMessageBox.critical(self, "Ply", f"{trap.name} did not load.")
            return
        self.trap_note = trap.idea
        self._load_games(games, f"{trap.name} · {trap.winner} wins")
        if self.game and self.game.moves:
            self.go(len(self.game.moves) - 1)

    def _load_games(self, games: list[GameData], label: str) -> None:
        self.games = games
        self.game_index = 0
        if len(games) > 1:
            picked = self._pick_game(games)
            if picked is None:
                return
            self.game_index = picked
        self.reviews = None
        self.sandbox_mode = None
        self.pick = None
        self.cursor = -1
        self._fill_moves()
        self.draw()
        self._paint_scores()
        self.status.setText(label)

    def _pick_game(self, games: list[GameData]) -> int | None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Games in this file")
        layout = QVBoxLayout(dialog)
        box = QListWidget()
        for index, game in enumerate(games):
            white = game.headers.get("White") or "White"
            black = game.headers.get("Black") or "Black"
            box.addItem(f"{index + 1}. {white} – {black}  {game.result}")
        box.setCurrentRow(0)
        box.itemDoubleClicked.connect(lambda _item: dialog.accept())
        layout.addWidget(box)
        open_btn = QPushButton("Open")
        open_btn.setObjectName("brass")
        open_btn.clicked.connect(dialog.accept)
        layout.addWidget(open_btn)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        row = box.currentRow()
        return row if row >= 0 else 0

    def _fill_moves(self) -> None:
        self._filling = True
        self.tree.clear()
        game = self.game
        if not game:
            self._filling = False
            return
        white = game.headers.get("White") or "White"
        black = game.headers.get("Black") or "Black"
        event = game.headers.get("Event") or "Game"
        self.title_label.setText(event)
        self.players.setText(f"{white}  {game.result}  {black}")
        for index, move in enumerate(game.moves):
            number = index // 2 + 1
            prefix = f"{number}. " if move.color == "w" else f"{number}... "
            mark = ""
            if self.reviews and index < len(self.reviews):
                mark = MARKS[self.reviews[index].klass]
            item = QTreeWidgetItem([mark, prefix + move.san])
            item.setData(0, Qt.ItemDataRole.UserRole, index)
            item.setTextAlignment(0, Qt.AlignmentFlag.AlignCenter)
            self.tree.addTopLevelItem(item)
        if self.cursor >= 0:
            current = self.tree.topLevelItem(self.cursor)
            if current is not None:
                self.tree.setCurrentItem(current)
        self._filling = False

    def _tree_select(self, current: QTreeWidgetItem | None, _previous: QTreeWidgetItem | None) -> None:
        if self._filling or current is None:
            return
        self.go(int(current.data(0, Qt.ItemDataRole.UserRole)), from_tree=True)

    def go(self, index: int, from_tree: bool = False) -> None:
        game = self.game
        if not game:
            return
        self.cursor = max(-1, min(len(game.moves) - 1, index))
        if not from_tree:
            self._filling = True
            if self.cursor >= 0:
                item = self.tree.topLevelItem(self.cursor)
                if item is not None:
                    self.tree.setCurrentItem(item)
                    self.tree.scrollToItem(item)
            else:
                self.tree.clearSelection()
                self.tree.setCurrentItem(None)
            self._filling = False
        self.draw()
        self._show_comment()

    def toggle_flip(self) -> None:
        self.flip = not self.flip
        self.board.update()

    def _fen(self) -> str:
        if self.sandbox_mode:
            board = chess.Board(self.sandbox_root)
            for uci in self._shown_tries():
                board.push_uci(uci)
            return board.fen()
        game = self.game
        if not game:
            return chess.STARTING_FEN
        if self.cursor < 0:
            return game.start_fen
        return game.moves[self.cursor].after

    def _shown_tries(self) -> list[str]:
        if self.sandbox_mode == "line":
            return self.sandbox_line[: self.sandbox_ply]
        if self.sandbox_mode == "retry":
            return list(self.sandbox_moves)
        return []

    def draw(self) -> None:
        self.board.update()
        self.eval_bar.update()
        self.graph.update()

    def paint_board(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        width = max(self.board.width(), 64)
        height = max(self.board.height(), 64)
        painter.fillRect(0, 0, width, height, QColor(INK))
        square = max(8, min(width, height) // 8)
        size = square * 8
        origin_x = (width - size) // 2
        origin_y = (height - size) // 2
        board = chess.Board(self._fen())
        shown = self._shown_tries()
        last = None
        if shown:
            played = chess.Move.from_uci(shown[-1])
            last = {played.from_square, played.to_square}
        elif self.game and self.cursor >= 0 and not self.sandbox_mode:
            move = self.game.moves[self.cursor]
            last = {chess.parse_square(move.from_sq), chess.parse_square(move.to_sq)}
        targets: set[int] = set()
        if self.sandbox_mode == "retry" and self.pick is not None:
            for legal in board.legal_moves:
                if legal.from_square == self.pick:
                    targets.add(legal.to_square)
        king = board.king(board.turn) if board.is_check() else None
        coord_font = QFont("DejaVu Sans", 9)
        for rank in range(8):
            for file in range(8):
                display_rank = rank if self.flip else 7 - rank
                display_file = 7 - file if self.flip else file
                sq = chess.square(display_file, display_rank)
                x0 = origin_x + file * square
                y0 = origin_y + rank * square
                light = (display_file + display_rank) % 2 == 1
                color = LIGHT if light else DARK
                if last and sq in last:
                    color = LAST
                if king == sq:
                    color = BLUNDER
                painter.fillRect(x0, y0, square, square, QColor(color))
                if self.pick is not None and sq == self.pick:
                    painter.fillRect(x0, y0, square, square, QColor("#e0a24b"))
                elif sq in targets:
                    painter.fillRect(x0, y0, square, square, QColor("#7dcea0"))
                piece = board.piece_at(sq)
                if piece:
                    inset = square * 0.06
                    piece_renderer(piece.symbol()).render(
                        painter, QRectF(x0 + inset, y0 + inset, square - 2 * inset, square - 2 * inset)
                    )
                painter.setFont(coord_font)
                painter.setPen(QColor(DARK if light else LIGHT))
                if file == 0:
                    painter.drawText(QRectF(x0 + 3, y0 + 1, square / 2, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, str(display_rank + 1))
                if rank == 7:
                    painter.drawText(QRectF(x0, y0 + square - 16, square - 4, 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, chess.FILE_NAMES[display_file])
        self._paint_arrow(painter, origin_x, origin_y, square)

    def _paint_arrow(self, painter: QPainter, origin_x: float, origin_y: float, square: float) -> None:
        if self.sandbox_mode:
            return
        if not self.show_best or not self.reviews or self.cursor < 0 or self.cursor >= len(self.reviews):
            return
        review = self.reviews[self.cursor]
        if not review.best_uci or len(review.best_uci) < 4:
            return
        move = self.game.moves[self.cursor] if self.game else None
        if move and review.best_uci == move.uci:
            return

        def center(square_name: str) -> tuple[float, float]:
            sq = chess.parse_square(square_name)
            file = chess.square_file(sq)
            rank = chess.square_rank(sq)
            col = 7 - file if self.flip else file
            row = rank if self.flip else 7 - rank
            return origin_x + (col + 0.5) * square, origin_y + (row + 0.5) * square

        x0, y0 = center(review.best_uci[:2])
        x1, y1 = center(review.best_uci[2:4])
        angle = math.atan2(y1 - y0, x1 - x0)
        tip_x = x1 - math.cos(angle) * square * 0.18
        tip_y = y1 - math.sin(angle) * square * 0.18
        painter.setPen(QPen(QColor(ARROW), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(x0, y0), QPointF(tip_x, tip_y))
        length = max(12.0, square * 0.22)
        wing = 0.45
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ARROW))
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(tip_x + math.cos(angle) * 6, tip_y + math.sin(angle) * 6),
                    QPointF(tip_x - length * math.cos(angle - wing), tip_y - length * math.sin(angle - wing)),
                    QPointF(tip_x - length * math.cos(angle + wing), tip_y - length * math.sin(angle + wing)),
                ]
            )
        )

    def paint_eval(self, painter: QPainter) -> None:
        height = max(self.eval_bar.height(), 8)
        width = self.eval_bar.width()
        white_share = 0.5
        cp = 0.0
        if self.reviews:
            cp = self.reviews[0].eval_before if self.cursor < 0 else self.reviews[min(self.cursor, len(self.reviews) - 1)].eval_after
            if cp >= 9000:
                white_share = 1
            elif cp <= -9000:
                white_share = 0
            else:
                clipped = max(-1000, min(1000, cp))
                white_share = 1 / (1 + math.exp(-0.00368208 * clipped))
        white_h = height * white_share
        painter.fillRect(0, 0, width, height, QColor("#1a120e"))
        painter.fillRect(0, int(height - white_h), width, int(white_h) + 1, QColor("#f4efe6"))
        label = format_eval(cp) if self.reviews else "0.0"
        painter.setPen(QColor(INK if white_share >= 0.5 else IVORY))
        painter.setFont(QFont("DejaVu Sans", 8))
        y = 2 if white_share < 0.5 else height - 16
        painter.drawText(QRectF(0, y, width, 14), Qt.AlignmentFlag.AlignCenter, label.replace("+", "").replace("-", "")[:4])

    def paint_graph(self, painter: QPainter) -> None:
        width = max(self.graph.width(), 10)
        height = max(self.graph.height(), 10)
        painter.fillRect(0, 0, width, height, QColor(INK2))
        painter.setPen(QColor(LINE))
        painter.drawLine(0, height // 2, width, height // 2)
        if not self.reviews:
            return
        points = [self.reviews[0].eval_before] + [review.eval_after for review in self.reviews]
        step = width / max(1, len(points) - 1)

        def y_of(value: float) -> float:
            pawns = 6 if value >= 9000 else -6 if value <= -9000 else max(-6, min(6, value / 100))
            return height / 2 - (pawns / 6) * (height / 2 - 6)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(BRASS), 2))
        for index in range(1, len(points)):
            painter.drawLine(QPointF((index - 1) * step, y_of(points[index - 1])), QPointF(index * step, y_of(points[index])))
        if self.cursor >= 0:
            x = self.cursor * step
            y = y_of(points[self.cursor + 1])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(IVORY))
            painter.drawEllipse(QPointF(x, y), 3.5, 3.5)

    def step(self, delta: int) -> None:
        if self.sandbox_mode == "line":
            self.sandbox_ply = max(0, min(len(self.sandbox_line), self.sandbox_ply + delta))
            self._sandbox_refresh("Line")
            return
        if self.sandbox_mode == "retry":
            if delta < 0:
                self._undo_try()
            return
        self.go(self.cursor + delta)

    def to_start(self) -> None:
        if self.sandbox_mode == "line":
            self.sandbox_ply = 0
            self._sandbox_refresh("Line")
            return
        if self.sandbox_mode == "retry":
            self.sandbox_moves.clear()
            self.pick = None
            self.sandbox_wait = False
            self._sandbox_refresh("Retry")
            return
        self.go(-1)

    def to_end(self) -> None:
        if self.sandbox_mode == "line":
            self.sandbox_ply = len(self.sandbox_line)
            self._sandbox_refresh("Line")
            return
        if self.sandbox_mode:
            return
        self.go(len(self.game.moves) - 1 if self.game else -1)

    def _decision(self):
        game = self.game
        if not game or not self.reviews or self.cursor < 0 or self.cursor >= len(self.reviews):
            return None
        return game.moves[self.cursor], self.reviews[self.cursor]

    def show_line(self) -> None:
        found = self._decision()
        if found is None:
            QMessageBox.information(self, "Ply", "Review the game, then pick a move.")
            return
        move, review = found
        if not review.pv_uci:
            QMessageBox.information(self, "Ply", "This move has no stored continuation.")
            return
        self.sandbox_mode = "line"
        self.sandbox_root = move.before
        self.sandbox_line = list(review.pv_uci[:8])
        self.sandbox_ply = 1
        self.pick = None
        self.sandbox_wait = False
        self._sandbox_refresh("Line")

    def start_retry(self) -> None:
        found = self._decision()
        if found is None:
            QMessageBox.information(self, "Ply", "Review the game, then pick the position you want to replay.")
            return
        if not self._current_engine():
            QMessageBox.information(self, "Ply", "Add a UCI engine first.")
            return
        if self.worker and self.worker.is_alive():
            QMessageBox.information(self, "Ply", "Wait until the review finishes.")
            return
        move, _review = found
        self.sandbox_mode = "retry"
        self.sandbox_root = move.before
        self.sandbox_moves = []
        self.sandbox_human = move.color
        self.pick = None
        self.sandbox_wait = False
        who = "White" if move.color == "w" else "Black"
        self._sandbox_refresh(f"Retry {move.san}. Play a move for {who}.")

    def leave_sandbox(self) -> None:
        if not self.sandbox_mode:
            return
        self.sandbox_mode = None
        self.pick = None
        self.sandbox_wait = False
        self.draw()
        self._show_comment()
        self.status.setText("Back in the game.")

    def next_moment(self) -> None:
        if not self.reviews:
            QMessageBox.information(self, "Ply", "Review the game first.")
            return
        self.leave_sandbox()
        count = len(self.reviews)
        for offset in range(count):
            index = (self.cursor + 1 + offset) % count
            if is_key_moment(self.reviews[index]):
                self.go(index)
                self.status.setText("Key moment.")
                return
        self.status.setText("No key moment in this game.")

    def _undo_try(self) -> None:
        if not self.sandbox_moves or self.sandbox_wait:
            return
        self.sandbox_moves.pop()
        board = chess.Board(self.sandbox_root)
        for uci in self.sandbox_moves:
            board.push_uci(uci)
        side = "w" if board.turn == chess.WHITE else "b"
        if self.sandbox_moves and side != self.sandbox_human:
            self.sandbox_moves.pop()
        self.pick = None
        self._sandbox_refresh("Retry")

    def _sandbox_refresh(self, label: str) -> None:
        if self.sandbox_mode == "line":
            shown = " ".join(self._line_sans()[: self.sandbox_ply]) or "the position before the move"
            self.status.setText(f"{label}: {shown}")
        elif label:
            self.status.setText(label)
        self.draw()
        self._show_comment()

    def _line_sans(self) -> list[str]:
        board = chess.Board(self.sandbox_root)
        names: list[str] = []
        for uci in self.sandbox_line:
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                break
            names.append(board.san(move))
            board.push(move)
        return names

    def board_press(self, x: float, y: float) -> None:
        if self.sandbox_mode != "retry" or self.sandbox_wait:
            return
        square = self._square_at(x, y)
        if square is None:
            return
        board = chess.Board(self._fen())
        side = chess.WHITE if self.sandbox_human == "w" else chess.BLACK
        if board.turn != side:
            return
        piece = board.piece_at(square)
        if self.pick is None:
            if piece is not None and piece.color == side:
                self.pick = square
                self.draw()
            return
        chosen = None
        for legal in board.legal_moves:
            if legal.from_square == self.pick and legal.to_square == square:
                if legal.promotion in (None, chess.QUEEN):
                    chosen = legal if chosen is None or legal.promotion == chess.QUEEN else chosen
        if chosen is None:
            if piece is not None and piece.color == side:
                self.pick = square
            else:
                self.pick = None
            self.draw()
            return
        self.sandbox_moves.append(chosen.uci())
        self.pick = None
        self.draw()
        self._show_comment()
        self._ask_reply()

    def _square_at(self, x: float, y: float) -> int | None:
        width = max(self.board.width(), 64)
        height = max(self.board.height(), 64)
        square = max(8, min(width, height) // 8)
        size = square * 8
        origin_x = (width - size) // 2
        origin_y = (height - size) // 2
        file = int((x - origin_x) // square)
        rank_row = int((y - origin_y) // square)
        if not (0 <= file <= 7 and 0 <= rank_row <= 7):
            return None
        display_file = 7 - file if self.flip else file
        display_rank = rank_row if self.flip else 7 - rank_row
        return chess.square(display_file, display_rank)

    def _ask_reply(self) -> None:
        board = chess.Board(self._fen())
        if board.is_game_over():
            self.status.setText("That try ends the game.")
            self._show_comment()
            return
        side = "w" if board.turn == chess.WHITE else "b"
        if side == self.sandbox_human:
            who = "White" if side == "w" else "Black"
            self.status.setText(f"Your move, {who}.")
            return
        item = self._current_engine()
        if not item:
            self.status.setText("Add an engine to answer the try.")
            return
        fen = board.fen()
        depth = int(self.depth_box.currentText())
        self.sandbox_wait = True
        self.status.setText("Engine is answering…")

        def work() -> None:
            engine = None
            try:
                engine = UciEngine(item["path"])
                engine.handshake()
                engine.configure(item.get("options") or {})
                analysis = engine.analyze(fen, max(8, min(depth, 14)), None)
                self.retry_sig.emit(analysis.bestmove or "")
            except Exception as exc:
                self.retry_sig.emit(f"error:{exc}")
            finally:
                if engine:
                    engine.close()

        threading.Thread(target=work, daemon=True).start()

    def _on_retry(self, answer: str) -> None:
        self.sandbox_wait = False
        if self.sandbox_mode != "retry":
            return
        if answer.startswith("error:"):
            self.status.setText(answer[6:])
            return
        board = chess.Board(self._fen())
        try:
            move = chess.Move.from_uci(answer)
        except ValueError:
            move = None
        if move is None or move not in board.legal_moves:
            self.status.setText("The engine did not answer with a legal move.")
            return
        san = board.san(move)
        self.sandbox_moves.append(answer)
        self.draw()
        self._show_comment()
        self.status.setText(f"Engine plays {san}.")

    def graph_click(self, x: float) -> None:
        if not self.reviews:
            return
        width = max(self.graph.width(), 1)
        index = round(x / width * max(1, len(self.reviews)))
        self.go(index - 1)

    def _show_comment(self) -> None:
        if not (self.reviews and 0 <= self.cursor < len(self.reviews)):
            if self.trap_note and self.game:
                self.comment.setHtml(
                    f"<p style='margin:0 0 8px 0; color:{BRASS}; font-weight:600;'>Opening trap</p>"
                    f"<p style='margin:0; color:{IVORY};'>{html.escape(self.trap_note)}</p>"
                )
            else:
                self.comment.clear()
            return
        review = self.reviews[self.cursor]
        bits = [LABELS[review.klass]]
        if review.klass not in {"book", "forced"}:
            bits.append(f"{review.accuracy:.0f}% accurate")
        if review.loss >= 1:
            bits.append(f"−{review.loss:.0f} win chance")
        head = " · ".join(bits)
        body = "".join(
            f"<p style='margin:0 0 8px 0; color:{IVORY};'>{html.escape(part)}</p>"
            for part in review.comment.split("\n\n")
            if part.strip()
        )
        coach = ""
        for block in review.coach.split("\n\n"):
            if ":" not in block:
                continue
            label, rest = block.split(":", 1)
            coach += (
                f"<p style='margin:8px 0 0 0; color:{DIM};'>{html.escape(label)}</p>"
                f"<p style='margin:0 0 2px 0; color:{IVORY};'>{html.escape(rest.strip())}</p>"
            )
        banner = ""
        if self.sandbox_mode == "line":
            banner = f"<p style='margin:0 0 8px 0; color:{BRASS};'>Engine line, ply {self.sandbox_ply} of {len(self.sandbox_line)}. Forward steps through it.</p>"
        elif self.sandbox_mode == "retry":
            banner = f"<p style='margin:0 0 8px 0; color:{BRASS};'>Retry. Click a piece, then a square. The engine plays the other side.</p>"
        self.comment.setHtml(
            f"{banner}<p style='margin:0 0 8px 0; color:{BRASS}; font-weight:600;'>{html.escape(head)}</p>{body}{coach}"
        )

    def _paint_scores(self) -> None:
        game = self.game
        if not game or not self.reviews:
            self.white_acc.setText("White")
            self.black_acc.setText("Black")
            self._fill_moves()
            self._show_comment()
            self.draw()
            return
        white = side_accuracy(game.moves, self.reviews, "w")
        black = side_accuracy(game.moves, self.reviews, "b")

        def stage_text(color: str) -> str:
            stages = stage_accuracy(game.moves, self.reviews, color)
            bits = []
            for key, label in (("opening", "Open"), ("middlegame", "Mid"), ("endgame", "End")):
                item = stages[key]
                bits.append(f"{label} —" if item is None else f"{label} {item[0]:.0f}")
            return "  ".join(bits)

        def line(name: str, value: float | None, count: int, color: str) -> str:
            if value is None:
                return name
            estimate = f"  ·  about {rating_estimate(value)}" if count >= 8 else ""
            return f"{name}  {value:.0f}{estimate}\n{stage_text(color)}"

        self.white_acc.setText(line("White", white, sum(1 for move in game.moves if move.color == "w"), "w"))
        self.black_acc.setText(line("Black", black, sum(1 for move in game.moves if move.color == "b"), "b"))
        self._fill_moves()
        self._show_comment()
        self.draw()

    def toggle_review(self) -> None:
        if self.worker and self.worker.is_alive():
            self.stop_flag.set()
            self.review_btn.setText("Stopping…")
            return
        self.start_review()

    def start_review(self) -> None:
        game = self.game
        item = self._current_engine()
        if not game or not game.moves:
            QMessageBox.information(self, "Ply", "Open a PGN first.")
            return
        if not item:
            QMessageBox.information(self, "Ply", "Add a UCI engine first. Any engine that speaks UCI will do.")
            return
        depth = int(self.depth_box.currentText())
        self.stop_flag = threading.Event()
        self.reviews = []
        self.review_btn.setText("Stop")
        self.status.setText("Starting the engine…")

        def work() -> None:
            engine = None
            try:
                engine = UciEngine(item["path"])
                engine.handshake()
                engine.configure(item.get("options") or {})

                def progress(reviews, done, total):
                    self.progress_sig.emit(list(reviews), done, total)

                review_game(game, engine, depth, progress, self.stop_flag)
                self.done_sig.emit(False)
            except Stopped:
                self.done_sig.emit(True)
            except Exception as exc:
                self.error_sig.emit(str(exc))
            finally:
                if engine:
                    engine.close()

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _on_progress(self, reviews: list, done: int, total: int) -> None:
        self.reviews = reviews
        self.status.setText(f"Grading {done} of {total}")
        self._paint_scores()

    def _on_done(self, stopped: bool) -> None:
        self.review_btn.setText("Review")
        self.status.setText("Stopped." if stopped else "Review finished.")
        self._paint_scores()

    def _on_error(self, message: str) -> None:
        self.review_btn.setText("Review")
        self.status.setText(message)
        QMessageBox.critical(self, "Ply", message)

    def export_pgn(self) -> None:
        game = self.game
        if not game or not self.reviews:
            QMessageBox.information(self, "Ply", "Review a game before exporting.")
            return
        path, _selected = QFileDialog.getSaveFileName(self, "Export PGN", "", "PGN (*.pgn)")
        if not path:
            return
        if not path.endswith(".pgn"):
            path += ".pgn"
        Path(path).write_text(annotate(game, self.reviews))
        self.status.setText(f"Wrote {Path(path).name}")

    def closeEvent(self, event) -> None:
        self.stop_flag.set()
        event.accept()


def main() -> None:
    graphical = os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or os.environ.get("QT_QPA_PLATFORM")
    if not graphical:
        print("Ply needs a graphical session.", file=sys.stderr)
        raise SystemExit(1)
    app = QApplication(sys.argv)
    app.setApplicationName("Ply")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    window = App()
    window.show()
    raise SystemExit(app.exec())


if __name__ == "__main__":
    main()
