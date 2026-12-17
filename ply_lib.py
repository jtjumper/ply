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


def _comment(klass: str, san: str, best: str | None, before: float, after: float) -> str:
    swing = f"{format_eval(before)} to {format_eval(after)}"
    alt = best if best and best != san else None
    if klass == "brilliant":
        return f"{san} gives material away and still holds. The eval stays honest ({swing})."
    if klass == "great":
        return f"{san} is the move that matters. The alternatives fall off."
    if klass == "best":
        return f"{san} matches the engine."
    if klass == "excellent":
        return f"{san} keeps nearly all of the evaluation." + (f" {alt} was the top choice." if alt else "")
    if klass == "good":
        return f"{san} is sound." + (f" {alt} was a shade cleaner." if alt else "")
    if klass == "inaccuracy":
        return f"{san} lets a little go." + (f" {alt} was more precise ({swing})." if alt else f" ({swing}).")
    if klass == "mistake":
        return f"{san} is a real slip." + (f" {alt} was the move ({swing})." if alt else f" ({swing}).")
    if klass == "blunder":
        return f"{san} drops the position ({swing})." + (f" {alt} was required." if alt else "")
    if klass == "miss":
        return f"{san} walks past {alt}." if alt else f"{san} walks past the critical move."
    if klass == "book":
        return f"{san} is theory."
    return f"{san} is the only legal move."


def classify_move(move: ParsedMove, before_cp: float, after_cp: float, before: Analysis | None, book: bool) -> ReviewMove:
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
    pv = pv_san(move.before, before.lines[0].pv) if before and before.lines else ""
    return ReviewMove(
        klass=klass,
        accuracy=move_accuracy(scored),
        loss=scored,
        eval_before=before_cp,
        eval_after=after_cp,
        best_uci=best_uci,
        best_san=best_san,
        pv_san=pv,
        comment=_comment(klass, move.san, best_san, before_cp, after_cp),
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
    assert reviews[6].klass in {"best", "great", "forced", "brilliant"}
    print(f"ok {identity.name} grades={[item.klass for item in reviews]}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("usage: python ply_lib.py /path/to/uci-engine", file=sys.stderr)
        raise SystemExit(2)
    self_test(sys.argv[1])
