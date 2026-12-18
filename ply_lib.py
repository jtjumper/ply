"""Chess game review against any UCI engine. Pure Python."""

from __future__ import annotations

import io
import math
import queue
import subprocess
import threading
import time
from dataclasses import dataclass, field

import chess
import chess.pgn

BOOK_LINES = (
    "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7 f1e1 b7b5 a4b3 d7d6",
    "e2e4 e7e5 g1f3 b8c6 f1b5 g8f6 e1g1 f6e4 d2d4 e4d6 b5c6 d6c6",
    "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5c6",
    "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d4 e5d4 c3d4 c5b4",
    "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 d2d3 f8e7",
    "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 b2b4",
    "e2e4 e7e5 g1f3 d7d6 d2d4 c8g4 d4e5 g4f3 d1f3 d6e5",
    "e2e4 e7e5 g1f3 g8f6 f3e5 d7d6 e5f3 f6e4 d2d4 d7d5",
    "e2e4 e7e5 g1f3 b8c6 b1c3 g8f6 f1b5",
    "e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6",
    "e2e4 c7c5 g1f3 b8c6 d2d4 c5d4 f3d4 g8f6 b1c3 e7e5",
    "e2e4 c7c5 g1f3 e7e6 d2d4 c5d4 f3d4 a7a6",
    "e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 g7g6",
    "e2e4 c7c5 b1c3 b8c6 g2g3 g7g6 f1g2",
    "e2e4 e7e6 d2d4 d7d5 b1c3 g8f6 c1g5",
    "e2e4 e7e6 d2d4 d7d5 e4d5 e6d5 b1d2",
    "e2e4 c7c6 d2d4 d7d5 b1c3 d5e4 c3e4",
    "e2e4 c7c6 d2d4 d7d5 e4d5 c6d5 c2c4 g8f6",
    "e2e4 d7d5 e4d5 d8d5 b1c3 d5a5 d2d4 g8f6",
    "e2e4 d7d6 d2d4 g8f6 b1c3 g7g6",
    "e2e4 g8f6 e4e5 f6d5 d2d4 d7d6",
    "e2e4 g7g6 d2d4 f8g7 b1c3",
    "d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 c1g5 f8e7 e2e3",
    "d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 g1f3 f8e7 c1g5",
    "d2d4 d7d5 c2c4 c7c6 g1f3 g8f6 b1c3 e7e6",
    "d2d4 d7d5 c2c4 c7c6 g1f3 g8f6 b1c3 d5c4",
    "d2d4 g8f6 c2c4 e7e6 b1c3 f8b4 e2e3",
    "d2d4 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4 d7d6",
    "d2d4 g8f6 c2c4 g7g6 g1f3 f8g7 g2g3 e1g1",
    "d2d4 d7d5 g1f3 g8f6 c1f4 e7e6 e2e3",
    "d2d4 d7d5 g1f3 g8f6 e2e3 c7c5",
    "d2d4 g8f6 g1f3 e7e6 c2c4",
    "d2d4 f7f5 g1f3 g8f6 g2g3 e7e6 f1g2",
    "g1f3 d7d5 g2g3 g8f6 f1g2 e7e6 e1g1",
    "g1f3 g8f6 g2g3 g7g6 f1g2 f8g7 e1g1",
    "c2c4 e7e5 b1c3 g8f6 g1f3 b8c6",
    "c2c4 c7c5 g1f3 b8c6 b1c3 g8f6",
    "c2c4 g8f6 b1c3 e7e5 g1f3",
    "e2e4 e7e5 f2f4 e5f4 g1f3",
    "d2d4 d7d5 c1f4 g8f6 e2e3",
)

_BOOK: set[str] = set()
for _line in BOOK_LINES:
    _seq = ""
    for _mv in _line.split():
        _seq = f"{_seq} {_mv}".strip()
        _BOOK.add(_seq)

# Longest matching prefix wins. Short prefixes stay below the specific lines.
OPENING_NAMES = (
    ("e2e4 e7e5 g1f3 b8c6 f1b5 a7a6", "Ruy Lopez"),
    ("e2e4 e7e5 g1f3 b8c6 f1b5 g8f6", "Berlin Defense"),
    ("e2e4 e7e5 g1f3 b8c6 f1b5", "Ruy Lopez"),
    ("e2e4 e7e5 g1f3 b8c6 f1c4 f8c5", "Italian Game"),
    ("e2e4 e7e5 g1f3 b8c6 f1c4 g8f6", "Two Knights Defense"),
    ("e2e4 e7e5 g1f3 b8c6 f1c4", "Italian Game"),
    ("e2e4 e7e5 g1f3 b8c6 b1c3", "Four Knights"),
    ("e2e4 e7e5 g1f3 b8c6", "King's Knight Opening"),
    ("e2e4 e7e5 g1f3 g8f6", "Petrov Defense"),
    ("e2e4 e7e5 g1f3 d7d6", "Philidor Defense"),
    ("e2e4 e7e5 f2f4", "King's Gambit"),
    ("e2e4 e7e5", "Open Game"),
    ("e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 g7g6", "Sicilian Dragon"),
    ("e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6", "Sicilian Najdorf"),
    ("e2e4 c7c5 g1f3 b8c6 d2d4 c5d4 f3d4 g8f6 b1c3 e7e5", "Sicilian Sveshnikov"),
    ("e2e4 c7c5 g1f3 e7e6 d2d4", "Sicilian Kan or Taimanov"),
    ("e2e4 c7c5", "Sicilian Defense"),
    ("e2e4 e7e6 d2d4 d7d5", "French Defense"),
    ("e2e4 e7e6", "French Defense"),
    ("e2e4 c7c6 d2d4 d7d5", "Caro-Kann"),
    ("e2e4 c7c6", "Caro-Kann"),
    ("e2e4 d7d5", "Scandinavian Defense"),
    ("e2e4 d7d6", "Pirc Defense"),
    ("e2e4 g8f6", "Alekhine Defense"),
    ("e2e4 g7g6", "Modern Defense"),
    ("e2e4", "King's Pawn"),
    ("d2d4 d7d5 c2c4 e7e6", "Queen's Gambit Declined"),
    ("d2d4 d7d5 c2c4 c7c6 g1f3 g8f6 b1c3 d5c4", "Slav Defense"),
    ("d2d4 d7d5 c2c4 c7c6", "Slav Defense"),
    ("d2d4 d7d5 c2c4", "Queen's Gambit"),
    ("d2d4 g8f6 c2c4 e7e6 b1c3 f8b4", "Nimzo-Indian"),
    ("d2d4 g8f6 c2c4 e7e6", "Indian Defense"),
    ("d2d4 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4", "King's Indian"),
    ("d2d4 g8f6 c2c4 g7g6", "King's Indian or Grünfeld"),
    ("d2d4 g8f6 c2c4", "Indian Defense"),
    ("d2d4 d7d5", "Queen's Pawn"),
    ("d2d4 f7f5", "Dutch Defense"),
    ("d2d4", "Queen's Pawn"),
    ("c2c4 e7e5", "English Opening"),
    ("c2c4 c7c5", "English, Symmetrical"),
    ("c2c4 g8f6", "English Opening"),
    ("c2c4", "English Opening"),
    ("g1f3 d7d5", "Réti"),
    ("g1f3 g8f6", "Réti or King's Indian Attack"),
    ("g1f3", "Réti"),
)

VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}

MARKS = {
    "brilliant": "!!",
    "great": "!",
    "best": "",
    "excellent": "",
    "good": "",
    "inaccuracy": "?!",
    "mistake": "?",
    "blunder": "??",
    "miss": "?!",
    "book": "",
    "forced": "",
}

LABELS = {
    "brilliant": "Brilliant",
    "great": "Great",
    "best": "Best",
    "excellent": "Excellent",
    "good": "Good",
    "inaccuracy": "Inaccuracy",
    "mistake": "Mistake",
    "blunder": "Blunder",
    "miss": "Miss",
    "book": "Book",
    "forced": "Forced",
}

KEY = {"brilliant", "great", "inaccuracy", "mistake", "blunder", "miss"}

OPTION_ORDER = ["UCI_LimitStrength", "UCI_Elo", "Skill Level", "Hash", "Threads", "MultiPV"]
PRIMARY_OPTIONS = set(OPTION_ORDER) | {"Contempt", "Move Overhead", "Slow Mover"}


def in_book(uci_moves: list[str]) -> bool:
    return " ".join(uci_moves) in _BOOK


def opening_name(uci_moves: list[str]) -> str | None:
    seq = " ".join(uci_moves)
    found = None
    found_len = -1
    for prefix, name in OPENING_NAMES:
        if seq == prefix or seq.startswith(prefix + " "):
            if len(prefix) > found_len:
                found = name
                found_len = len(prefix)
    return found


def game_phase(fen: str, ply: int) -> str:
    """Opening is the first 8 moves. Endgame is when the pieces left are worth a queen or less."""
    board = chess.Board(fen)
    value = 0
    for color in (chess.WHITE, chess.BLACK):
        for piece_type, worth in ((chess.KNIGHT, 3), (chess.BISHOP, 3), (chess.ROOK, 5), (chess.QUEEN, 9)):
            value += worth * len(board.pieces(piece_type, color))
    if value <= 13:
        return "endgame"
    if ply < 16:
        return "opening"
    return "middlegame"


def standard_start(fen: str) -> bool:
    return fen.startswith("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR")


def win_percent_white(cp_white: float) -> float:
    if cp_white >= 9000:
        return 100.0
    if cp_white <= -9000:
        return 0.0
    cp = max(-1000.0, min(1000.0, cp_white))
    return 100.0 / (1.0 + math.exp(-0.00368208 * cp))


def player_win(cp_white: float, color: str) -> float:
    white = win_percent_white(cp_white)
    return white if color == "w" else 100.0 - white


def move_accuracy(win_loss: float) -> float:
    if win_loss <= 0:
        return 100.0
    accuracy = 103.1668100711649 * math.exp(-0.04354407682458761 * win_loss) - 3.166924740191411
    return max(0.0, min(100.0, accuracy))


def to_white_cp(stm_cp: float, stm: str) -> float:
    return stm_cp if stm == "w" else -stm_cp


def format_eval(cp: float) -> str:
    mag = abs(cp)
    if mag >= 9000:
        mate = max(1, round((100000 - mag) / 10))
        return f"+M{mate}" if cp > 0 else f"-M{mate}"
    if mag < 5:
        return "0.0"
    pawns = mag / 100
    return f"{'+' if cp > 0 else '-'}{pawns:.1f}"


def rating_estimate(accuracy: float) -> int:
    anchors = (
        (40, 400),
        (50, 650),
        (60, 850),
        (70, 1100),
        (78, 1300),
        (84, 1500),
        (88, 1650),
        (92, 1850),
        (95, 2050),
        (97, 2250),
        (99, 2450),
        (100, 2650),
    )
    if accuracy <= anchors[0][0]:
        return anchors[0][1]
    for i in range(1, len(anchors)):
        a0, r0 = anchors[i - 1]
        a1, r1 = anchors[i]
        if accuracy <= a1:
            t = (accuracy - a0) / (a1 - a0)
            return round(r0 + t * (r1 - r0))
    return 2650


@dataclass
class ParsedMove:
    san: str
    uci: str
    color: str
    from_sq: str
    to_sq: str
    piece: str
    captured: str | None
    before: str
    after: str
    legal: int
    sacrifice: bool


@dataclass
class GameData:
    headers: dict[str, str]
    moves: list[ParsedMove]
    start_fen: str
    result: str
    source: chess.pgn.Game


@dataclass
class PvLine:
    multipv: int
    cp: float
    mate: int | None
    pv: list[str]


@dataclass
class Analysis:
    bestmove: str | None
    lines: list[PvLine] = field(default_factory=list)


@dataclass
class UciOption:
    name: str
    type: str
    default: str
    min: int | None = None
    max: int | None = None
    var: list[str] = field(default_factory=list)


@dataclass
class Identity:
    name: str
    author: str
    options: list[UciOption]


@dataclass
class ReviewMove:
    klass: str
    accuracy: float
    loss: float
    eval_before: float
    eval_after: float
    best_uci: str | None
    best_san: str | None
    pv_san: str
    pv_uci: list[str]
    coach: str
    comment: str


def is_sacrifice(board: chess.Board, move: chess.Move) -> bool:
    piece = board.piece_at(move.from_square)
    if piece is None or piece.piece_type in (chess.PAWN, chess.KING):
        return False
    mover = VALUES[piece.piece_type]
    victim = board.piece_at(move.to_square)
    if victim is not None:
        captured = VALUES[victim.piece_type]
    elif board.is_en_passant(move):
        captured = 1
    else:
        captured = 0
    if captured >= mover:
        return False
    after = board.copy(stack=False)
    after.push(move)
    enemy = not piece.color
    attackers = after.attackers(enemy, move.to_square)
    defenders = after.attackers(piece.color, move.to_square)
    for square in attackers:
        attacker = after.piece_at(square)
        if attacker is None:
            continue
        if attacker.piece_type == chess.KING:
            if not defenders:
                return True
            continue
        if VALUES[attacker.piece_type] < mover:
            return True
    return False


def parse_game(game: chess.pgn.Game) -> GameData:
    board = game.board()
    start = board.fen()
    moves: list[ParsedMove] = []
    for move in game.mainline_moves():
        piece = board.piece_at(move.from_square)
        victim = board.piece_at(move.to_square)
        san = board.san(move)
        before = board.fen()
        legal = board.legal_moves.count()
        sac = is_sacrifice(board, move)
        color = "w" if board.turn == chess.WHITE else "b"
        board.push(move)
        moves.append(
            ParsedMove(
                san=san,
                uci=move.uci(),
                color=color,
                from_sq=chess.square_name(move.from_square),
                to_sq=chess.square_name(move.to_square),
                piece=piece.symbol().lower() if piece else "p",
                captured=victim.symbol().lower() if victim else None,
                before=before,
                after=board.fen(),
                legal=legal,
                sacrifice=sac,
            )
        )
    headers = {key: game.headers.get(key, "") for key in ("Event", "White", "Black", "Result", "Opening")}
    return GameData(
        headers=headers,
        moves=moves,
        start_fen=start,
        result=game.headers.get("Result", "*"),
        source=game,
    )


def load_pgn(text: str) -> list[GameData]:
    handle = io.StringIO(text)
    games: list[GameData] = []
    while len(games) < 40:
        game = chess.pgn.read_game(handle)
        if game is None:
            break
        if game.errors:
            continue
        games.append(parse_game(game))
    return games


def parse_option(line: str) -> UciOption | None:
    marker = " type "
    at = line.find(marker)
    if at < 0 or not line.startswith("option name "):
        return None
    name = line[len("option name ") : at].strip()
    tokens = line[at + len(marker) :].split()
    if not tokens:
        return None
    kind = tokens[0]
    if kind not in {"check", "spin", "combo", "button", "string"}:
        return None

    def after(key: str) -> str | None:
        if key in tokens:
            index = tokens.index(key)
            if index + 1 < len(tokens):
                return tokens[index + 1]
        return None

    var = [tokens[i + 1] for i in range(len(tokens) - 1) if tokens[i] == "var"]
    return UciOption(
        name=name,
        type=kind,
        default=after("default") or ("false" if kind == "check" else ""),
        min=int(after("min")) if after("min") and after("min").lstrip("-").isdigit() else None,
        max=int(after("max")) if after("max") and after("max").lstrip("-").isdigit() else None,
        var=var,
    )


def parse_identity(lines: list[str]) -> Identity:
    name = "UCI engine"
    author = ""
    options: list[UciOption] = []
    for raw in lines:
        line = raw.strip()
        if line.startswith("id name "):
            name = line[8:].strip() or name
        elif line.startswith("id author "):
            author = line[10:].strip()
        elif line.startswith("option name "):
            option = parse_option(line)
            if option and option.type != "button":
                options.append(option)
    return Identity(name=name, author=author, options=options)


def parse_analysis(lines: list[str]) -> Analysis:
    by_mp: dict[int, PvLine] = {}
    bestmove = None
    for raw in lines:
        line = raw.strip()
        if line.startswith("bestmove"):
            parts = line.split()
            token = parts[1] if len(parts) > 1 else ""
            bestmove = None if token in {"", "(none)"} else token.lower()
            continue
        if not line.startswith("info ") or " score " not in line or " pv " not in line:
            continue
        multipv = 1
        if " multipv " in f" {line} ":
            bits = line.split()
            if "multipv" in bits:
                multipv = int(bits[bits.index("multipv") + 1])
        mate = None
        cp = 0.0
        bits = line.split()
        if "score" in bits:
            kind = bits[bits.index("score") + 1]
            value = int(bits[bits.index("score") + 2])
            if kind == "mate":
                mate = value
                sign = 1 if mate >= 0 else -1
                cp = sign * (100000 - min(99, abs(mate)) * 10)
            elif kind == "cp":
                cp = float(value)
            else:
                continue
        pv = line.split(" pv ", 1)[1].split()
        pv = [token.lower() for token in pv if token]
        by_mp[multipv] = PvLine(multipv=multipv, cp=cp, mate=mate, pv=pv)
    ordered = [by_mp[key] for key in sorted(by_mp)]
    if bestmove is None and ordered and ordered[0].pv:
        bestmove = ordered[0].pv[0]
    return Analysis(bestmove=bestmove, lines=ordered)


class EngineError(RuntimeError):
    pass


class Stopped(Exception):
    pass


class UciEngine:
    def __init__(self, path: str):
        try:
            self.proc = subprocess.Popen(
                [path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            raise EngineError(f"Could not start {path}: {exc}") from exc
        self.path = path
        self._q: queue.Queue[str | None] = queue.Queue()
        self._lock = threading.Lock()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self._q.put(line.rstrip("\n"))
        self._q.put(None)

    def send(self, command: str) -> None:
        if self.proc.poll() is not None or self.proc.stdin is None:
            raise EngineError("The engine is not running.")
        with self._lock:
            self.proc.stdin.write(command + "\n")
            self.proc.stdin.flush()

    def collect(self, predicate, timeout: float) -> list[str]:
        lines: list[str] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                line = self._q.get(timeout=0.15)
            except queue.Empty:
                if self.proc.poll() is not None:
                    raise EngineError("The engine quit.")
                continue
            if line is None:
                raise EngineError("The engine closed its output.")
            lines.append(line)
            if predicate(line):
                return lines
        raise EngineError("The engine did not answer in time.")

    def handshake(self) -> Identity:
        self.send("uci")
        return parse_identity(self.collect(lambda line: line.startswith("uciok"), 30))

    def configure(self, options: dict[str, str]) -> None:
        chosen = dict(options)
        try:
            lines = int(float(chosen.get("MultiPV", "1")))
        except ValueError:
            lines = 1
        if lines < 2:
            chosen["MultiPV"] = "2"
        keys = sorted(chosen, key=lambda name: OPTION_ORDER.index(name) if name in OPTION_ORDER else 50)
        for name in keys:
            value = chosen[name].strip()
            if value:
                self.send(f"setoption name {name} value {value}")
        self.send("isready")
        self.collect(lambda line: line.startswith("readyok"), 30)

    def analyze(self, fen: str, depth: int, stop: threading.Event | None = None) -> Analysis:
        self.send(f"position fen {fen}")
        self.send(f"go depth {depth}")
        lines: list[str] = []
        asked_stop = False
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if stop is not None and stop.is_set() and not asked_stop:
                self.send("stop")
                asked_stop = True
            try:
                line = self._q.get(timeout=0.15)
            except queue.Empty:
                if self.proc.poll() is not None:
                    raise EngineError("The engine quit.")
                continue
            if line is None:
                raise EngineError("The engine closed its output.")
            lines.append(line)
            if line.startswith("bestmove"):
                if asked_stop:
                    raise Stopped()
                return parse_analysis(lines)
        raise EngineError("The engine search timed out.")

    def close(self) -> None:
        try:
            self.send("quit")
        except EngineError:
            pass
        try:
            self.proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def play_san(fen: str, uci: str) -> str | None:
    board = chess.Board(fen)
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        return None
    if move not in board.legal_moves:
        return None
    return board.san(move)


def pv_san(fen: str, pv: list[str]) -> str:
    board = chess.Board(fen)
    sans: list[str] = []
    for uci in pv[:8]:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in board.legal_moves:
            break
        sans.append(board.san(move))
        board.push(move)
    return " ".join(sans)


def terminal_white_cp(fen: str) -> float | None:
    board = chess.Board(fen)
    if not board.is_game_over():
        return None
    if board.is_checkmate():
        return -100000.0 if board.turn == chess.WHITE else 100000.0
    return 0.0


def _piece_name(piece_type: chess.PieceType) -> str:
    return {
        chess.PAWN: "pawn",
        chess.KNIGHT: "knight",
        chess.BISHOP: "bishop",
        chess.ROOK: "rook",
        chess.QUEEN: "queen",
        chess.KING: "king",
    }[piece_type]


def _bare(san: str) -> str:
    return san.replace("+", "").replace("#", "").replace("!", "").replace("?", "")


def _mate_distance(cp: float) -> int | None:
    mag = abs(cp)
    if mag >= 100000:
        return 0
    if mag >= 9000:
        return max(1, round((100000 - mag) / 10))
    return None


def _loose(board: chess.Board, color: chess.Color) -> list[str]:
    """Pieces of `color` that are attacked and either undefended or underpriced."""
    enemy = not color
    found: list[tuple[int, str]] = []
    for square, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type == chess.KING:
            continue
        attackers = board.attackers(enemy, square)
        if not attackers:
            continue
        defenders = board.attackers(color, square)
        cheapest = min(VALUES[board.piece_at(origin).piece_type] for origin in attackers)
        if defenders and cheapest >= VALUES[piece.piece_type]:
            continue
        found.append((VALUES[piece.piece_type], f"{_piece_name(piece.piece_type)} on {chess.square_name(square)}"))
    found.sort(key=lambda item: item[0], reverse=True)
    names: list[str] = []
    for _, label in found:
        if label not in names:
            names.append(label)
    return names[:2]


def _join_pieces(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    return f"{items[0]} and the {items[1]}"


def _played_event(board: chess.Board, move: chess.Move) -> str:
    """What the move does, as a verb phrase with no SAN."""
    if board.is_castling(move):
        return "castles"
    victim = board.piece_at(move.to_square)
    en_passant = board.is_en_passant(move)
    after = board.copy(stack=False)
    after.push(move)
    bits: list[str] = []
    if victim is not None or en_passant:
        taken = "pawn" if en_passant or victim is None or victim.piece_type == chess.PAWN else _piece_name(victim.piece_type)
        bits.append(f"takes the {taken} on {chess.square_name(move.to_square)}")
    if move.promotion:
        bits.append(f"promotes to a {_piece_name(move.promotion)}")
    if after.is_checkmate():
        bits.append("mates")
    elif after.is_check():
        bits.append("gives check")
    if not bits:
        return ""
    if len(bits) == 1:
        return bits[0]
    return f"{bits[0]} and {bits[1]}"


def _best_detail(fen: str, best_uci: str) -> str:
    board = chess.Board(fen)
    try:
        move = chess.Move.from_uci(best_uci)
    except ValueError:
        return ""
    if move not in board.legal_moves:
        return ""
    piece = board.piece_at(move.from_square)
    if piece is None:
        return ""
    name = _piece_name(piece.piece_type)
    origin = chess.square_name(move.from_square)
    victim = board.piece_at(move.to_square)
    en_passant = board.is_en_passant(move)
    castle = board.is_castling(move)
    sacrifice = is_sacrifice(board, move)
    was_loose = any(origin in label for label in _loose(board, piece.color))
    board.push(move)
    if board.is_checkmate():
        if victim is not None:
            return f"It takes the {_piece_name(victim.piece_type)} on {chess.square_name(move.to_square)} and mates."
        return "It is checkmate."
    if castle:
        return "It gets the king off the center."
    if victim is not None or en_passant:
        taken = "pawn" if en_passant or victim is None or victim.piece_type == chess.PAWN else _piece_name(victim.piece_type)
        check = " with check" if board.is_check() else ""
        verb = "gives up the piece but takes" if sacrifice else "takes"
        return f"It {verb} the {taken} on {chess.square_name(move.to_square)}{check}."
    if move.promotion:
        check = " with check" if board.is_check() else ""
        return f"The pawn promotes to a {_piece_name(move.promotion)}{check}."
    if board.is_check():
        return f"The {name} checks from {chess.square_name(move.to_square)}."
    if was_loose:
        return f"The {name} steps off {origin}, where it was loose."
    threats: list[tuple[int, chess.PieceType, chess.Square]] = []
    for square in board.attacks(move.to_square):
        target = board.piece_at(square)
        if target is None or target.color == piece.color or target.piece_type == chess.KING:
            continue
        if VALUES[target.piece_type] > VALUES[piece.piece_type]:
            threats.append((VALUES[target.piece_type], target.piece_type, square))
    if threats:
        _, kind, square = max(threats)
        return f"The {name} attacks the {_piece_name(kind)} on {chess.square_name(square)}."
    return ""


def _comment(
    move: ParsedMove,
    klass: str,
    before_cp: float,
    after_cp: float,
    best_uci: str | None,
    best_san: str | None,
    pv: str,
    win_before: float,
    win_after: float,
) -> str:
    board = chess.Board(move.before)
    played = chess.Move.from_uci(move.uci)
    after = chess.Board(move.after)
    color = chess.WHITE if move.color == "w" else chess.BLACK
    event = _played_event(board, played)
    player_before = before_cp if move.color == "w" else -before_cp
    player_after = after_cp if move.color == "w" else -after_cp
    mate_after = _mate_distance(after_cp)
    mate_against = mate_after is not None and player_after < 0 and not after.is_checkmate()
    before_loose = _loose(board, color)
    after_loose = _loose(after, color)
    new_loose = [label for label in after_loose if label not in before_loose]
    still_loose = [label for label in after_loose if label in before_loose]

    san = move.san
    if after.is_checkmate():
        head = f"{san} is checkmate."
    elif mate_against:
        span = "mate in 1" if mate_after == 1 else f"mate in {mate_after}"
        head = f"{san} {event}, but it allows {span}." if event else f"{san} allows {span}."
    elif klass == "forced":
        if board.is_check():
            head = f"{san} is the only legal answer to the check."
        else:
            head = f"{san} is the only legal move."
        if event and "check" in event:
            head = f"{san} is the only legal move, and it {event}."
    elif klass == "brilliant":
        head = f"{san} {event}. Giving the material up is still best." if event else f"{san} gives up material, and it is still the best move."
    elif klass == "great":
        head = f"{san} {event}. Other tries give the advantage back." if event else f"{san} is the move that holds the advantage. Other tries give it back."
    elif klass == "best":
        head = f"{san} {event}. The engine's first choice." if event else f"{san} is the engine's first choice."
    elif klass == "book":
        head = f"{san} is book, and it {event}." if event else f"{san} is book."
    elif klass == "excellent":
        head = f"{san} {event}. Almost nothing is lost." if event else f"{san} is nearly the best move."
    elif klass == "good":
        head = f"{san} {event}." if event else f"{san} is playable."
        head += " A cleaner move was on the board." if event else " It is a little short of the top move."
    elif klass == "miss":
        missed = best_san or "the critical move"
        head = f"{san} {event}, and misses {missed}." if event else f"{san} misses {missed}."
    elif klass == "inaccuracy":
        head = f"{san} {event}, and that is a little imprecise." if event else f"{san} is a little imprecise."
    elif klass == "mistake":
        head = f"{san} {event}, and that is a mistake." if event else f"{san} is a mistake."
    else:
        head = f"{san} {event}, and that is a blunder." if event else f"{san} is a blunder."

    if klass in {"inaccuracy", "mistake", "blunder", "miss"} and not mate_against and not after.is_checkmate():
        if new_loose:
            head += f" It leaves the {_join_pieces(new_loose)} loose."
        elif still_loose and (player_before - player_after) >= 80:
            verb = "is" if len(still_loose) == 1 else "are"
            head += f" The {_join_pieces(still_loose)} {verb} still loose."

    who = "White" if move.color == "w" else "Black"
    if after.is_checkmate():
        numbers = f"{who} finishes the game. It was already {format_eval(player_before)}."
    else:
        numbers = (
            f"{who}'s chances go from {win_before:.0f}% to {win_after:.0f}% "
            f"({format_eval(player_before)} → {format_eval(player_after)})."
        )

    same = bool(best_san) and _bare(best_san) == _bare(san)
    alternative = ""
    if best_san and not same:
        if klass in {"inaccuracy", "mistake", "blunder", "miss"}:
            alternative = f"Better was {best_san}."
        elif klass == "book":
            alternative = f"The engine prefers {best_san} at this depth."
        else:
            alternative = f"The engine's first choice was {best_san}."
        if best_uci:
            detail = _best_detail(move.before, best_uci)
            if detail:
                alternative += " " + detail
        shown = " ".join(pv.split()[:6]) if pv else ""
        if shown and _bare(shown.split()[0]) == _bare(best_san) and shown != best_san:
            alternative += f" Line: {shown}."
    elif pv and klass in {"best", "great", "brilliant", "book", "excellent"}:
        shown = " ".join(pv.split()[:6])
        if shown and _bare(shown.split()[0]) == _bare(san) and len(shown.split()) > 1:
            alternative = f"Line: {shown}."

    return "\n\n".join(part for part in (head, numbers, alternative) if part)


def _attacked_enemies(board: chess.Board, square: chess.Square) -> list[str]:
    piece = board.piece_at(square)
    if piece is None:
        return []
    found: list[tuple[int, str]] = []
    for target_square in board.attacks(square):
        target = board.piece_at(target_square)
        if target is None or target.color == piece.color:
            continue
        found.append((VALUES[target.piece_type], f"{_piece_name(target.piece_type)} on {chess.square_name(target_square)}"))
    found.sort(reverse=True)
    names: list[str] = []
    for _, label in found:
        if label not in names:
            names.append(label)
    return names[:3]


def coach_text(
    move: ParsedMove,
    klass: str,
    loss: float,
    before_cp: float,
    after_cp: float,
    best_uci: str | None,
    best_san: str | None,
    book: bool,
    opening: str | None,
    ply: int,
) -> str:
    after = chess.Board(move.after)
    played = chess.Move.from_uci(move.uci)
    color = chess.WHITE if move.color == "w" else chess.BLACK
    player_after = after_cp if move.color == "w" else -after_cp
    mate_after = _mate_distance(after_cp)

    if after.is_checkmate():
        threats = "Checkmate. There is no reply."
    elif mate_after and player_after < 0:
        span = "Mate in 1" if mate_after == 1 else f"Mate in {mate_after}"
        threats = f"{span} is on the board for the opponent."
    else:
        bits: list[str] = []
        if after.is_check():
            bits.append("The king is in check.")
        loose = _loose(after, color)
        if loose:
            verb = "is" if len(loose) == 1 else "are"
            bits.append(f"The {_join_pieces(loose)} {verb} loose.")
        threats = " ".join(bits) if bits else "No check, and nothing of value is hanging."

    hits = _attacked_enemies(after, played.to_square)
    piece = after.piece_at(played.to_square)
    piece_name = _piece_name(piece.piece_type) if piece else "piece"
    if hits:
        targets = f"The {piece_name} on {chess.square_name(played.to_square)} attacks the {_join_pieces(hits)}."
    else:
        targets = f"The {piece_name} does not attack an enemy piece from {chess.square_name(played.to_square)}."
    if best_uci and best_san and _bare(best_san) != _bare(move.san):
        trial = chess.Board(move.before)
        try:
            best = chess.Move.from_uci(best_uci)
        except ValueError:
            best = None
        if best and best in trial.legal_moves:
            trial.push(best)
            landed = trial.piece_at(best.to_square)
            best_hits = _attacked_enemies(trial, best.to_square) if landed else []
            if best_hits:
                targets += f" {best_san} would attack the {_join_pieces(best_hits)}."
            elif trial.is_check():
                targets += f" {best_san} would give check."

    if book and opening:
        theory = f"{opening}. This move is still in the main lines Ply knows."
    elif book:
        theory = "This move is still in the main lines Ply knows."
    elif opening and ply < 24:
        theory = f"Left the {opening}. It is no longer in those main lines."
    elif ply < 16:
        theory = "Out of the opening book."
    else:
        theory = "Past the opening. The name of the line no longer decides the move."

    if klass in {"brilliant", "great", "mistake", "blunder", "miss"} or loss >= 10:
        moment = f"Yes. {LABELS[klass]}. The win chance moves {loss:.0f} points."
    else:
        moment = "No. The evaluation stays in the same shape."

    return "\n\n".join(
        (
            f"Threats: {threats}",
            f"Targets: {targets}",
            f"Theory: {theory}",
            f"Key moment: {moment}",
        )
    )


def is_key_moment(review: ReviewMove) -> bool:
    return review.klass in {"brilliant", "great", "mistake", "blunder", "miss"} or review.loss >= 10


def stage_accuracy(moves: list[ParsedMove], reviews: list[ReviewMove], color: str) -> dict[str, tuple[float, int] | None]:
    buckets: dict[str, list[float]] = {"opening": [], "middlegame": [], "endgame": []}
    for index, (move, review) in enumerate(zip(moves, reviews)):
        if move.color != color:
            continue
        buckets[game_phase(move.before, index)].append(review.accuracy)
    return {name: ((sum(values) / len(values), len(values)) if values else None) for name, values in buckets.items()}


def classify_move(
    move: ParsedMove,
    before_cp: float,
    after_cp: float,
    before: Analysis | None,
    book: bool,
    opening: str | None = None,
    ply: int = 0,
) -> ReviewMove:
    win_before = player_win(before_cp, move.color)
    win_after = player_win(after_cp, move.color)
    loss = max(0.0, win_before - win_after)
    best_uci = before.bestmove if before else None
    played_best = bool(best_uci) and move.uci.lower() == best_uci.lower()
    second = None
    if before:
        second = next((line for line in before.lines if line.multipv == 2), None)
    second_win = player_win(to_white_cp(second.cp, move.color), move.color) if second else None
    gap = 0.0 if second_win is None else win_before - second_win
    mate = chess.Board(move.after).is_checkmate()
    if move.legal <= 1:
        klass = "forced"
    elif played_best and move.sacrifice and (mate or win_after >= 35) and win_before >= 15:
        klass = "brilliant"
    elif book:
        klass = "book"
    elif played_best and gap >= 10 and win_before < 97:
        klass = "great"
    elif played_best:
        klass = "best"
    elif loss < 2:
        klass = "excellent"
    elif loss < 5:
        klass = "good"
    elif loss < 10:
        klass = "inaccuracy"
    elif loss < 20:
        klass = "mistake"
    else:
        klass = "blunder"
    special = False
    if best_uci:
        trial = chess.Board(move.before)
        try:
            candidate = chess.Move.from_uci(best_uci)
        except ValueError:
            candidate = None
        if candidate and candidate in trial.legal_moves and is_sacrifice(trial, candidate) and win_before >= 20:
            special = True
        special = special or gap >= 10
    if klass in {"inaccuracy", "mistake"} and best_uci and special:
        klass = "miss"
    scored = 0.0 if played_best or klass in {"forced", "book"} else loss
    best_san = play_san(move.before, best_uci) if best_uci else None
    pv_moves = before.lines[0].pv[:8] if before and before.lines else []
    pv = pv_san(move.before, pv_moves)
    return ReviewMove(
        klass=klass,
        accuracy=move_accuracy(scored),
        loss=scored,
        eval_before=before_cp,
        eval_after=after_cp,
        best_uci=best_uci,
        best_san=best_san,
        pv_san=pv,
        pv_uci=list(pv_moves),
        coach=coach_text(move, klass, loss, before_cp, after_cp, best_uci, best_san, book, opening, ply),
        comment=_comment(move, klass, before_cp, after_cp, best_uci, best_san, pv, win_before, win_after),
    )


def review_game(game: GameData, engine: UciEngine, depth: int, on_progress, stop: threading.Event | None = None) -> list[ReviewMove]:
    positions: list[tuple[str, str]] = [(move.before, move.color) for move in game.moves]
    final = game.moves[-1].after if game.moves else game.start_fen
    final_board = chess.Board(final)
    positions.append((final, "w" if final_board.turn == chess.WHITE else "b"))
    evals: list[tuple[float, Analysis | None]] = []
    cache: dict[str, tuple[float, Analysis | None]] = {}
    reviews: list[ReviewMove] = []
    seq: list[str] = []
    from_start = standard_start(game.start_fen)
    for index, (fen, stm) in enumerate(positions):
        if stop is not None and stop.is_set():
            raise Stopped()
        cached = cache.get(fen)
        if cached is None:
            terminal = terminal_white_cp(fen)
            if terminal is not None:
                cached = (terminal, None)
            else:
                analysis = engine.analyze(fen, depth, stop)
                stm_cp = analysis.lines[0].cp if analysis.lines else 0.0
                cached = (to_white_cp(stm_cp, stm), analysis)
            cache[fen] = cached
        evals.append(cached)
        if index > 0:
            move = game.moves[index - 1]
            seq.append(move.uci)
            reviews.append(
                classify_move(
                    move,
                    evals[index - 1][0],
                    evals[index][0],
                    evals[index - 1][1],
                    from_start and in_book(seq),
                    opening_name(seq) if from_start else None,
                    index - 1,
                )
            )
        on_progress(reviews, index + 1, len(positions))
    return reviews


def side_accuracy(moves: list[ParsedMove], reviews: list[ReviewMove], color: str) -> float | None:
    values = [review.accuracy for move, review in zip(moves, reviews) if move.color == color]
    if not values:
        return None
    return sum(values) / len(values)


def annotate(game: GameData, reviews: list[ReviewMove]) -> str:
    node = game.source
    index = 0
    while node.variations and index < len(reviews):
        node = node.variation(0)
        review = reviews[index]
        mark = MARKS[review.klass]
        prefix = f"{mark} " if mark else ""
        node.comment = prefix + review.comment
        index += 1
    exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
    return game.source.accept(exporter)


SCHOLAR = """[Event "Scholar's mate"]
[White "White"]
[Black "Black"]
[Result "1-0"]

1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0
"""


def self_test(engine_path: str) -> None:
    games = load_pgn(SCHOLAR)
    assert len(games) == 1 and len(games[0].moves) == 7
    engine = UciEngine(engine_path)
    try:
        identity = engine.handshake()
        assert identity.name
        engine.configure({})
        reviews = review_game(games[0], engine, 8, lambda *_: None)
    finally:
        engine.close()
    assert len(reviews) == 7
    # 3... Nf6 walks into mate.
    assert reviews[5].klass == "blunder", reviews[5]
    assert "mate" in reviews[5].comment.lower(), reviews[5].comment
    assert "Better was" in reviews[5].comment, reviews[5].comment
    assert "Mate in 1" in reviews[5].coach, reviews[5].coach
    assert "Open Game" in reviews[5].coach, reviews[5].coach
    assert "Key moment" in reviews[5].coach
    black = stage_accuracy(games[0].moves, reviews, "b")
    assert black["opening"] is not None and black["opening"][0] < 80
    assert black["endgame"] is None
    assert reviews[6].klass in {"best", "great", "forced", "brilliant"}
    print(reviews[5].comment)
    print("---")
    print(reviews[6].comment)
    print(f"ok {identity.name} grades={[item.klass for item in reviews]}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("usage: python ply_lib.py /path/to/uci-engine", file=sys.stderr)
        raise SystemExit(2)
    self_test(sys.argv[1])
