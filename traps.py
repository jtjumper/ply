"""Famous opening traps. Every line is a legal game ending on the point."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Trap:
    name: str
    opening: str
    winner: str
    pgn: str
    idea: str


def _pgn(event: str, result: str, moves: str) -> str:
    return f'[Event "{event}"]\n[White "White"]\n[Black "Black"]\n[Result "{result}"]\n\n{moves} {result}\n'


TRAPS: tuple[Trap, ...] = (
    Trap(
        name="Fool's Mate",
        opening="Fool's Mate",
        winner="Black",
        pgn=_pgn("Fool's Mate", "0-1", "1. f3 e5 2. g4 Qh4#"),
        idea="f3 and g4 open the diagonal from e1 to h4. The queen mates at once. It is the shortest game there is.",
    ),
    Trap(
        name="Scholar's Mate",
        opening="Scholar's Mate",
        winner="White",
        pgn=_pgn("Scholar's Mate", "1-0", "1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7#"),
        idea="The queen on h5 and the bishop on c4 both look at f7. Nf6 attacks the queen and does not defend f7. Qxf7 is mate.",
    ),
    Trap(
        name="Legal's Mate",
        opening="Philidor Defense",
        winner="White",
        pgn=_pgn("Legal's Mate", "1-0", "1. e4 e5 2. Nf3 d6 3. Bc4 Bg4 4. Nc3 g6 5. Nxe5 Bxd1 6. Bxf7+ Ke7 7. Nd5#"),
        idea="The bishop on g4 pins the knight on f3 to the queen, not to the king. Nxe5 gives the queen away. Taking it lets the bishop and the knights mate on d5.",
    ),
    Trap(
        name="Caro-Kann smother",
        opening="Caro-Kann",
        winner="White",
        pgn=_pgn("Caro-Kann smother", "1-0", "1. e4 c6 2. d4 d5 3. Nc3 dxe4 4. Nxe4 Nd7 5. Qe2 Ngf6 6. Nd6#"),
        idea="Qe2 looks quiet. Ngf6 does not see Nd6. The knight mates, the queen protects it, and Black's own pieces take the escape squares.",
    ),
    Trap(
        name="Fried Liver",
        opening="Two Knights",
        winner="White",
        pgn=_pgn("Fried Liver", "*", "1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5 d5 5. exd5 Nxd5 6. Nxf7 Kxf7"),
        idea="Ng5 hits f7. After the pawns trade, Nxf7 pulls the king onto f7. It is not mate. The king in the center is the point of the attack.",
    ),
    Trap(
        name="Magnus Smith",
        opening="Sicilian, Dragon",
        winner="White",
        pgn=_pgn("Magnus Smith Trap", "*", "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 Nc6 6. Bc4 g6 7. Nxc6 bxc6 8. e5 dxe5 9. Bxf7+ Kxf7 10. Qxd8"),
        idea="g6 and then dxe5 open a path for the queen. Bxf7+ takes the king off the queen, and Qxd8 wins it.",
    ),
    Trap(
        name="Blackburne Shilling",
        opening="Italian Game",
        winner="Black",
        pgn=_pgn("Blackburne Shilling", "0-1", "1. e4 e5 2. Nf3 Nc6 3. Bc4 Nd4 4. Nxe5 Qg5 5. Nxf7 Qxg2 6. Rf1 Qxe4+ 7. Be2 Nf3#"),
        idea="Nd4 leaves the e5 pawn hanging on purpose. After the knight takes, Qg5 hits g2. Nxf7 loses: the queen takes on g2, checks on e4, and the knight mates on f3.",
    ),
    Trap(
        name="Stafford Gambit",
        opening="Petrov Defense",
        winner="Black",
        pgn=_pgn("Stafford Gambit", "0-1", "1. e4 e5 2. Nf3 Nf6 3. Nxe5 Nc6 4. Nxc6 dxc6 5. d3 Bc5 6. Bg5 Nxe4 7. Bxd8 Bxf2+ 8. Ke2 Bg4#"),
        idea="White takes on e5 and then on c6. Bc5 and Nxe4 set the queen as bait. Bg5 wins the queen, and Bxf2+ Ke2 Bg4 is mate anyway.",
    ),
    Trap(
        name="Fishing Pole",
        opening="Ruy Lopez",
        winner="Black",
        pgn=_pgn("Fishing Pole", "*", "1. e4 e5 2. Nf3 Nc6 3. Bb5 Nf6 4. O-O Ng4 5. h3 h5 6. hxg4 hxg4 7. Nh2 Qh4"),
        idea="Ng4 invites h3 and hxg4, which opens the h-file. Qh4 attacks the knight on h2. It is an attack, not a forced mate: a slow move such as d3 allows Qxh2#.",
    ),
    Trap(
        name="Elephant Trap",
        opening="Queen's Gambit Declined",
        winner="Black",
        pgn=_pgn("Elephant Trap", "*", "1. d4 d5 2. c4 e6 3. Nc3 Nf6 4. Bg5 Nbd7 5. cxd5 exd5 6. Nxd5 Nxd5 7. Bxd8 Bb4+ 8. Qd2 Bxd2+ 9. Kxd2 Kxd8"),
        idea="The knight on f6 looks pinned to the queen. It is not. Nxd5 grabs a pawn, the bishop takes the queen, and Bb4+ brings the queen back. Black is left a piece ahead.",
    ),
    Trap(
        name="Noah's Ark",
        opening="Ruy Lopez",
        winner="Black",
        pgn=_pgn("Noah's Ark", "*", "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 d6 5. d4 b5 6. Bb3 Nxd4 7. Nxd4 exd4 8. Qxd4 c5 9. Qd5 Be6 10. Qc6+ Bd7 11. Qd5 c4"),
        idea="The bishop on b3 is caught behind a6, b5, and c5. c4 attacks it. Ba4 loses to b5, and Bxc4 loses to bxc4.",
    ),
    Trap(
        name="Lasker Trap",
        opening="Albin Countergambit",
        winner="Black",
        pgn=_pgn("Lasker Trap", "*", "1. d4 d5 2. c4 e5 3. dxe5 d4 4. e3 Bb4+ 5. Bd2 dxe3 6. Bxb4 exf2+ 7. Ke2 fxg1=N+ 8. Rxg1 Bg4+"),
        idea="e3 tries to get rid of the d4 pawn and loses. The pawn promotes to a knight with check. If the rook takes, Bg4+ follows, and Bxd1 wins the queen after Ke1, Ke3, or Kf2.",
    ),
    Trap(
        name="Kieninger Trap",
        opening="Budapest Gambit",
        winner="Black",
        pgn=_pgn("Kieninger Trap", "0-1", "1. d4 Nf6 2. c4 e5 3. dxe5 Ng4 4. Bf4 Nc6 5. Nf3 Bb4+ 6. Nbd2 Qe7 7. a3 Ngxe5 8. axb4 Nd3#"),
        idea="a3 attacks the bishop, and Ngxe5 sets the mate. axb4 walks into Nd3. The queen on e7 pins the pawn on e2, so the king has no square.",
    ),
    Trap(
        name="Englund Gambit",
        opening="Englund Gambit",
        winner="Black",
        pgn=_pgn("Englund Gambit", "0-1", "1. d4 e5 2. dxe5 Nc6 3. Nf3 Qe7 4. Bf4 Qb4+ 5. Bd2 Qxb2 6. Bc3 Bb4 7. Qd2 Bxc3 8. Qxc3 Qc1#"),
        idea="The queen checks on b4 and takes on b2. Bc3 is the mistake. Bb4 removes the bishop, and Qc1 is mate.",
    ),
    Trap(
        name="Tarrasch Trap",
        opening="Queen's Gambit Declined",
        winner="Black",
        pgn=_pgn("Tarrasch Trap", "*", "1. d4 d5 2. c4 e6 3. Nc3 Nf6 4. Bg5 Be7 5. e3 O-O 6. Nf3 Nbd7 7. Rc1 c6 8. Bd3 dxc4 9. Bxc4 Nd5 10. Bxe7 Qxe7 11. O-O Nxc3 12. Rxc3 e5 13. dxe5 Nxe5 14. Nxe5 Qxe5"),
        idea="The trades on e5 look equal. Qxe5 attacks the rook on c3 along the rank. The rook has to move, or it is lost.",
    ),
)
