"""Ply: a desktop chess game review. Tk, no browser."""

from __future__ import annotations

import json
import os
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import chess

from ply_lib import (
    KEY,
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
    load_pgn,
    rating_estimate,
    review_game,
    side_accuracy,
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

GLYPH = {
    "K": "♔",
    "Q": "♕",
    "R": "♖",
    "B": "♗",
    "N": "♘",
    "P": "♙",
    "k": "♚",
    "q": "♛",
    "r": "♜",
    "b": "♝",
    "n": "♞",
    "p": "♟",
}

CONFIG = Path.home() / ".config" / "ply" / "config.json"
DEPTHS = (8, 10, 12, 14, 16, 18, 20)


def bundled_stockfish() -> Path | None:
    roots = [Path(sys.executable).resolve().parent] if getattr(sys, "frozen", False) else [Path(__file__).resolve().parent]
    if getattr(sys, "frozen", False):
        roots.append(Path(sys.executable).resolve().parent / "_internal")
    for root in roots:
        path = root / "stockfish"
        if path.is_file() and os.access(path, os.X_OK):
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


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Ply")
        self.geometry("1180x760")
        self.minsize(880, 640)
        self.configure(bg=INK)
        self.config_data = load_config()
        self.games: list[GameData] = []
        self.game_index = 0
        self.cursor = -1
        self.reviews: list[ReviewMove] | None = None
        self.flip = False
        self.show_best = tk.BooleanVar(value=True)
        self.stop_flag = threading.Event()
        self.worker: threading.Thread | None = None
        self._build()
        self.bind("<Left>", lambda _e: self.go(self.cursor - 1))
        self.bind("<Right>", lambda _e: self.go(self.cursor + 1))
        self.bind("<Home>", lambda _e: self.go(-1))
        self.bind("<End>", lambda _e: self.go(len(self.game.moves) - 1 if self.game else -1))
        self.bind("f", lambda _e: self.toggle_flip())
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    @property
    def game(self) -> GameData | None:
        if not self.games:
            return None
        return self.games[min(self.game_index, len(self.games) - 1)]

    def _build(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=INK, foreground=IVORY, fieldbackground=INK2, bordercolor=LINE)
        style.configure("TFrame", background=INK)
        style.configure("TLabel", background=INK, foreground=IVORY)
        style.configure("TButton", background=PANEL, foreground=IVORY, padding=8, borderwidth=0)
        style.map("TButton", background=[("active", LINE)])
        style.configure("Brass.TButton", background=BRASS, foreground=INK, padding=8)
        style.map("Brass.TButton", background=[("active", "#f0b86a")])
        style.configure("TCombobox", fieldbackground=INK2, background=INK2, foreground=IVORY, arrowcolor=IVORY)
        style.configure("TCheckbutton", background=INK, foreground=IVORY)
        style.configure("Treeview", background=INK2, fieldbackground=INK2, foreground=IVORY, rowheight=26, borderwidth=0)
        style.configure("Treeview.Heading", background=PANEL, foreground=DIM)
        style.map("Treeview", background=[("selected", "#4a3b28")], foreground=[("selected", IVORY)])

        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=12, pady=10)
        ttk.Button(bar, text="Open PGN", command=self.open_pgn).pack(side="left", padx=(0, 8))
        self.engine_box = ttk.Combobox(bar, state="readonly", width=28)
        self.engine_box.pack(side="left")
        self.engine_box.bind("<<ComboboxSelected>>", self._select_engine)
        ttk.Button(bar, text="Add engine", command=self.add_engine).pack(side="left", padx=8)
        ttk.Button(bar, text="Remove", command=self.remove_engine).pack(side="left")
        ttk.Button(bar, text="UCI options", command=self.edit_options).pack(side="left", padx=8)
        self.depth_box = ttk.Combobox(bar, state="readonly", width=6, values=[str(d) for d in DEPTHS])
        self.depth_box.set(str(self.config_data.get("depth", 14)))
        self.depth_box.pack(side="left", padx=(8, 0))
        self.depth_box.bind("<<ComboboxSelected>>", self._save_depth)
        self.review_btn = ttk.Button(bar, text="Review", style="Brass.TButton", command=self.toggle_review)
        self.review_btn.pack(side="left", padx=8)
        ttk.Button(bar, text="Export PGN", command=self.export_pgn).pack(side="left")
        self._refresh_engines()

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        self.eval_bar = tk.Canvas(left, width=22, bg=INK, highlightthickness=0)
        self.eval_bar.pack(side="left", fill="y", padx=(0, 8))
        board_wrap = ttk.Frame(left)
        board_wrap.pack(side="left", fill="both", expand=True)
        self.board = tk.Canvas(board_wrap, bg=INK, highlightthickness=0)
        self.board.pack(fill="both", expand=True)
        self.board.bind("<Configure>", lambda _e: self.draw())
        controls = ttk.Frame(board_wrap)
        controls.pack(fill="x", pady=(8, 0))
        for text, cmd in (
            ("Start", lambda: self.go(-1)),
            ("Back", lambda: self.go(self.cursor - 1)),
            ("Forward", lambda: self.go(self.cursor + 1)),
            ("End", lambda: self.go(len(self.game.moves) - 1 if self.game else -1)),
            ("Flip", self.toggle_flip),
        ):
            ttk.Button(controls, text=text, command=cmd).pack(side="left", padx=(0, 6))
        ttk.Checkbutton(controls, text="Best move", variable=self.show_best, command=self.draw).pack(side="left", padx=8)

        right = ttk.Frame(body, width=360)
        right.pack(side="right", fill="y", padx=(12, 0))
        right.pack_propagate(False)
        self.title_label = ttk.Label(right, text="No game", font=("DejaVu Sans", 16, "bold"))
        self.title_label.pack(anchor="w")
        self.players = ttk.Label(right, text="", foreground=DIM)
        self.players.pack(anchor="w", pady=(2, 8))
        self.white_acc = ttk.Label(right, text="White")
        self.white_acc.pack(anchor="w")
        self.black_acc = ttk.Label(right, text="Black")
        self.black_acc.pack(anchor="w", pady=(0, 8))
        self.comment = tk.Text(
            right, height=5, wrap="word", bg=INK2, fg=IVORY, insertbackground=IVORY,
            relief="flat", padx=8, pady=8, font=("DejaVu Sans", 11),
        )
        self.comment.pack(fill="x")
        self.comment.configure(state="disabled")
        self.graph = tk.Canvas(right, height=88, bg=INK2, highlightthickness=0)
        self.graph.pack(fill="x", pady=8)
        self.graph.bind("<Button-1>", self._graph_click)
        cols = ("mark", "move")
        self.tree = ttk.Treeview(right, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("mark", text="")
        self.tree.heading("move", text="Moves")
        self.tree.column("mark", width=36, stretch=False, anchor="center")
        self.tree.column("move", width=280, stretch=True)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._tree_select)
        self.status = ttk.Label(right, text="Add a UCI engine, then open a PGN.", foreground=DIM)
        self.status.pack(anchor="w", pady=(8, 0))

    def _engine_names(self) -> list[str]:
        return [item["name"] for item in self.config_data["engines"]]

    def _refresh_engines(self) -> None:
        names = self._engine_names()
        self.engine_box["values"] = names
        selected = self.config_data.get("selected", "")
        for item in self.config_data["engines"]:
            if item["path"] == selected:
                self.engine_box.set(item["name"])
                return
        if names:
            self.engine_box.current(0)
            self.config_data["selected"] = self.config_data["engines"][0]["path"]

    def _current_engine(self) -> dict | None:
        name = self.engine_box.get()
        for item in self.config_data["engines"]:
            if item["name"] == name:
                return item
        return None

    def _select_engine(self, _event=None) -> None:
        item = self._current_engine()
        if item:
            self.config_data["selected"] = item["path"]
            save_config(self.config_data)

    def _save_depth(self, _event=None) -> None:
        self.config_data["depth"] = int(self.depth_box.get())
        save_config(self.config_data)

    def add_engine(self) -> None:
        path = filedialog.askopenfilename(title="Choose a UCI engine")
        if not path:
            return
        if not os.access(path, os.X_OK):
            messagebox.showerror("Ply", "That file is not executable.")
            return
        self.status.configure(text="Asking the engine who it is…")
        self.update_idletasks()
        try:
            engine = UciEngine(path)
            try:
                identity = engine.handshake()
            finally:
                engine.close()
        except EngineError as exc:
            messagebox.showerror("Ply", str(exc))
            self.status.configure(text="That program did not answer as a UCI engine.")
            return
        name = identity.name or Path(path).name
        existing = [item["name"] for item in self.config_data["engines"]]
        if name in existing:
            name = f"{name} ({Path(path).name})"
        self.config_data["engines"].append({"name": name, "path": path, "options": {}})
        self.config_data["selected"] = path
        save_config(self.config_data)
        self._refresh_engines()
        self.status.configure(text=f"Added {identity.name}" + (f" · {identity.author}" if identity.author else ""))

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
            messagebox.showinfo("Ply", "Add a UCI engine first.")
            return
        self.status.configure(text="Reading UCI options…")
        self.update_idletasks()
        try:
            engine = UciEngine(item["path"])
            try:
                identity = engine.handshake()
            finally:
                engine.close()
        except EngineError as exc:
            messagebox.showerror("Ply", str(exc))
            return
        options = [opt for opt in identity.options if opt.name in PRIMARY_OPTIONS]
        if not options:
            options = identity.options[:12]
        dialog = tk.Toplevel(self)
        dialog.title(identity.name or item["name"])
        dialog.configure(bg=INK)
        dialog.transient(self)
        vars_: dict[str, tk.Variable] = {}
        saved = item.get("options") or {}
        for opt in options:
            row = ttk.Frame(dialog)
            row.pack(fill="x", padx=12, pady=4)
            ttk.Label(row, text=opt.name, width=22).pack(side="left")
            current = saved.get(opt.name, opt.default)
            if opt.type == "check":
                var = tk.BooleanVar(value=str(current).lower() == "true")
                ttk.Checkbutton(row, variable=var).pack(side="left")
            elif opt.type == "combo" and opt.var:
                var = tk.StringVar(value=str(current))
                ttk.Combobox(row, textvariable=var, values=opt.var, state="readonly", width=18).pack(side="left")
            else:
                var = tk.StringVar(value=str(current))
                ttk.Entry(row, textvariable=var, width=18).pack(side="left")
            vars_[opt.name] = var

        def save() -> None:
            out = {}
            for opt in options:
                var = vars_[opt.name]
                out[opt.name] = "true" if isinstance(var, tk.BooleanVar) and var.get() else "false" if isinstance(var, tk.BooleanVar) else str(var.get())
            item["options"] = out
            save_config(self.config_data)
            dialog.destroy()

        ttk.Button(dialog, text="Save", style="Brass.TButton", command=save).pack(pady=12)
        self.status.configure(text=identity.name)

    def open_pgn(self) -> None:
        path = filedialog.askopenfilename(
            title="Open a PGN",
            filetypes=[("PGN files", "*.pgn"), ("Text", "*.txt"), ("All files", "*")],
        )
        if not path:
            return
        try:
            text = Path(path).read_text(errors="replace")
            games = load_pgn(text)
        except OSError as exc:
            messagebox.showerror("Ply", str(exc))
            return
        if not games:
            messagebox.showerror("Ply", "No games in that file.")
            return
        self.games = games
        self.game_index = 0
        if len(games) > 1:
            picked = self._pick_game(games)
            if picked is None:
                return
            self.game_index = picked
        self.reviews = None
        self.cursor = -1
        self._fill_moves()
        self.draw()
        self._paint_scores()
        self.status.configure(text=Path(path).name)

    def _pick_game(self, games: list[GameData]) -> int | None:
        dialog = tk.Toplevel(self)
        dialog.title("Games in this file")
        dialog.configure(bg=INK)
        dialog.transient(self)
        chosen = tk.IntVar(value=0)
        box = tk.Listbox(dialog, bg=INK2, fg=IVORY, selectbackground=BRASS, selectforeground=INK, height=min(12, len(games)), width=52)
        box.pack(padx=12, pady=12)
        for index, game in enumerate(games):
            white = game.headers.get("White") or "White"
            black = game.headers.get("Black") or "Black"
            box.insert("end", f"{index + 1}. {white} – {black}  {game.result}")
        box.selection_set(0)

        def ok() -> None:
            sel = box.curselection()
            chosen.set(sel[0] if sel else 0)
            dialog.destroy()

        ttk.Button(dialog, text="Open", style="Brass.TButton", command=ok).pack(pady=(0, 12))
        dialog.grab_set()
        self.wait_window(dialog)
        return chosen.get()

    def _fill_moves(self) -> None:
        self.tree.delete(*self.tree.get_children())
        game = self.game
        if not game:
            return
        white = game.headers.get("White") or "White"
        black = game.headers.get("Black") or "Black"
        event = game.headers.get("Event") or "Game"
        self.title_label.configure(text=event)
        self.players.configure(text=f"{white}  {game.result}  {black}")
        for index, move in enumerate(game.moves):
            number = index // 2 + 1
            prefix = f"{number}. " if move.color == "w" else f"{number}... "
            mark = ""
            if self.reviews and index < len(self.reviews):
                mark = MARKS[self.reviews[index].klass]
            self.tree.insert("", "end", iid=str(index), values=(mark, prefix + move.san))

    def _tree_select(self, _event=None) -> None:
        sel = self.tree.selection()
        if sel:
            self.go(int(sel[0]), from_tree=True)

    def go(self, index: int, from_tree: bool = False) -> None:
        game = self.game
        if not game:
            return
        self.cursor = max(-1, min(len(game.moves) - 1, index))
        if not from_tree:
            if self.cursor >= 0 and self.tree.exists(str(self.cursor)):
                self.tree.selection_set(str(self.cursor))
                self.tree.see(str(self.cursor))
            else:
                self.tree.selection_remove(self.tree.selection())
        self.draw()
        self._show_comment()

    def toggle_flip(self) -> None:
        self.flip = not self.flip
        self.draw()

    def _fen(self) -> str:
        game = self.game
        if not game:
            return chess.STARTING_FEN
        if self.cursor < 0:
            return game.start_fen
        return game.moves[self.cursor].after

    def draw(self) -> None:
        canvas = self.board
        canvas.delete("all")
        width = max(canvas.winfo_width(), 64)
        height = max(canvas.winfo_height(), 64)
        size = min(width, height)
        origin_x = (width - size) / 2
        origin_y = (height - size) / 2
        square = size / 8
        board = chess.Board(self._fen())
        last = None
        if self.game and self.cursor >= 0:
            move = self.game.moves[self.cursor]
            last = {chess.parse_square(move.from_sq), chess.parse_square(move.to_sq)}
        king = None
        if board.is_check():
            king = board.king(board.turn)
        font_size = max(12, int(square * 0.62))
        for rank in range(8):
            for file in range(8):
                display_rank = rank if self.flip else 7 - rank
                display_file = 7 - file if self.flip else file
                sq = chess.square(display_file, display_rank)
                x0 = origin_x + file * square
                y0 = origin_y + rank * square
                x1 = x0 + square
                y1 = y0 + square
                light = (display_file + display_rank) % 2 == 1
                color = LIGHT if light else DARK
                if last and sq in last:
                    color = LAST
                if king == sq:
                    color = BLUNDER
                canvas.create_rectangle(x0, y0, x1, y1, fill=color, width=0)
                piece = board.piece_at(sq)
                if piece:
                    canvas.create_text(
                        (x0 + x1) / 2,
                        (y0 + y1) / 2,
                        text=GLYPH[piece.symbol()],
                        font=("DejaVu Sans", font_size),
                        fill=INK if piece.color == chess.BLACK else "#fffaf3",
                    )
                if file == 0:
                    canvas.create_text(x0 + 8, y0 + 10, text=str(display_rank + 1), fill=DARK if light else LIGHT, font=("DejaVu Sans", 9))
                if rank == 7:
                    canvas.create_text(x1 - 8, y1 - 10, text=chess.FILE_NAMES[display_file], fill=DARK if light else LIGHT, font=("DejaVu Sans", 9))
        self._draw_arrow(origin_x, origin_y, square)
        self._draw_eval(board)
        self._draw_graph()

    def _draw_arrow(self, origin_x: float, origin_y: float, square: float) -> None:
        if not self.show_best.get() or not self.reviews or self.cursor < 0 or self.cursor >= len(self.reviews):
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
        self.board.create_line(x0, y0, x1, y1, fill="#3ecf8e", width=4, arrow="last", arrowshape=(14, 16, 6))

    def _draw_eval(self, board: chess.Board) -> None:
        canvas = self.eval_bar
        canvas.delete("all")
        height = max(canvas.winfo_height(), 8)
        width = 22
        white_share = 0.5
        if self.reviews:
            cp = self.reviews[0].eval_before if self.cursor < 0 else self.reviews[min(self.cursor, len(self.reviews) - 1)].eval_after
            if cp >= 9000:
                white_share = 1
            elif cp <= -9000:
                white_share = 0
            else:
                clipped = max(-1000, min(1000, cp))
                white_share = 1 / (1 + pow(2.718281828, -0.00368208 * clipped))
        white_h = height * white_share
        canvas.create_rectangle(0, 0, width, height, fill="#1a120e", width=0)
        canvas.create_rectangle(0, height - white_h, width, height, fill="#f4efe6", width=0)
        label = "0.0"
        if self.reviews:
            cp = self.reviews[0].eval_before if self.cursor < 0 else self.reviews[min(self.cursor, len(self.reviews) - 1)].eval_after
            label = format_eval(cp)
        self.status.configure(text=self.status.cget("text"))
        canvas.create_text(width / 2, 14 if white_share < 0.5 else height - 14, text=label.replace("+", "").replace("-", "")[:4], fill=INK if white_share >= 0.5 else IVORY, font=("DejaVu Sans", 8))
        del board

    def _draw_graph(self) -> None:
        canvas = self.graph
        canvas.delete("all")
        width = max(canvas.winfo_width(), 10)
        height = max(canvas.winfo_height(), 10)
        canvas.create_line(0, height / 2, width, height / 2, fill=LINE)
        if not self.reviews:
            return
        points = [self.reviews[0].eval_before] + [review.eval_after for review in self.reviews]
        step = width / max(1, len(points) - 1)

        def y_of(cp: float) -> float:
            pawns = 6 if cp >= 9000 else -6 if cp <= -9000 else max(-6, min(6, cp / 100))
            return height / 2 - (pawns / 6) * (height / 2 - 6)

        coords: list[float] = []
        for index, cp in enumerate(points):
            coords.extend((index * step, y_of(cp)))
        if len(coords) >= 4:
            canvas.create_line(*coords, fill=BRASS, width=2)
        if self.cursor >= 0:
            canvas.create_oval(self.cursor * step - 3, y_of(points[self.cursor + 1]) - 3, self.cursor * step + 3, y_of(points[self.cursor + 1]) + 3, fill=IVORY, width=0)

    def _graph_click(self, event) -> None:
        if not self.reviews:
            return
        width = max(self.graph.winfo_width(), 1)
        index = round(event.x / width * max(1, len(self.reviews)))
        self.go(index - 1)

    def _show_comment(self) -> None:
        self.comment.configure(state="normal")
        self.comment.delete("1.0", "end")
        if self.reviews and 0 <= self.cursor < len(self.reviews):
            review = self.reviews[self.cursor]
            self.comment.insert("1.0", f"{LABELS[review.klass]}\n{review.comment}")
        self.comment.configure(state="disabled")

    def _paint_scores(self) -> None:
        game = self.game
        if not game or not self.reviews:
            self.white_acc.configure(text="White")
            self.black_acc.configure(text="Black")
            return
        white = side_accuracy(game.moves, self.reviews, "w")
        black = side_accuracy(game.moves, self.reviews, "b")

        def line(name: str, value: float | None, count: int) -> str:
            if value is None:
                return name
            estimate = f"  ·  about {rating_estimate(value)}" if count >= 8 else ""
            return f"{name}  {value:.1f}{estimate}"

        self.white_acc.configure(text=line("White", white, sum(1 for move in game.moves if move.color == "w")))
        self.black_acc.configure(text=line("Black", black, sum(1 for move in game.moves if move.color == "b")))
        self._fill_moves()
        self._show_comment()
        self.draw()

    def toggle_review(self) -> None:
        if self.worker and self.worker.is_alive():
            self.stop_flag.set()
            self.review_btn.configure(text="Stopping…")
            return
        self.start_review()

    def start_review(self) -> None:
        game = self.game
        item = self._current_engine()
        if not game or not game.moves:
            messagebox.showinfo("Ply", "Open a PGN first.")
            return
        if not item:
            messagebox.showinfo("Ply", "Add a UCI engine first. Any engine that speaks UCI will do.")
            return
        depth = int(self.depth_box.get())
        self.stop_flag = threading.Event()
        self.reviews = []
        self.review_btn.configure(text="Stop")
        self.status.configure(text="Starting the engine…")

        def work() -> None:
            engine = None
            try:
                engine = UciEngine(item["path"])
                engine.handshake()
                engine.configure(item.get("options") or {})
                def progress(reviews, done, total):
                    self.after(0, lambda r=list(reviews), d=done, t=total: self._on_progress(r, d, t))
                review_game(game, engine, depth, progress, self.stop_flag)
                self.after(0, lambda: self._on_done(False))
            except Stopped:
                self.after(0, lambda: self._on_done(True))
            except Exception as exc:
                self.after(0, lambda: self._on_error(str(exc)))
            finally:
                if engine:
                    engine.close()

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _on_progress(self, reviews: list[ReviewMove], done: int, total: int) -> None:
        self.reviews = reviews
        self.status.configure(text=f"Grading {done} of {total}")
        self._paint_scores()

    def _on_done(self, stopped: bool) -> None:
        self.review_btn.configure(text="Review")
        self.status.configure(text="Stopped." if stopped else "Review finished.")
        self._paint_scores()

    def _on_error(self, message: str) -> None:
        self.review_btn.configure(text="Review")
        self.status.configure(text=message)
        messagebox.showerror("Ply", message)

    def export_pgn(self) -> None:
        game = self.game
        if not game or not self.reviews:
            messagebox.showinfo("Ply", "Review a game before exporting.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".pgn", filetypes=[("PGN", "*.pgn")])
        if not path:
            return
        Path(path).write_text(annotate(game, self.reviews))
        self.status.configure(text=f"Wrote {Path(path).name}")


def main() -> None:
    if not os.environ.get("DISPLAY"):
        print("Ply needs a graphical session.", file=sys.stderr)
        raise SystemExit(1)
    App().mainloop()


if __name__ == "__main__":
    main()
