# Ply

Desktop chess game review. Open a PGN, pick any UCI engine, and grade the moves. After a review, each move has a coach note (threats, targets, theory, and whether it is a key moment). **Line** steps through the engine continuation. **Retry** lets you play a different move and have the engine answer. Scores are split into opening, middlegame, and endgame. **Traps** loads famous opening traps onto the board.

The window is Python and Qt (PySide6). It does not use a browser.

## Run the AppImage

Download `Ply-x86_64.AppImage` from the [releases](https://github.com/jtjumper/ply/releases).

```sh
chmod +x Ply-x86_64.AppImage
./Ply-x86_64.AppImage
```

On openSUSE without FUSE:

```sh
./Ply-x86_64.AppImage --appimage-extract-and-run
```

## Windows

Unzip `Ply-windows-x86_64.zip` from the same [releases](https://github.com/jtjumper/ply/releases) page and run `ply.exe`. It is a 64-bit build and needs AVX2.

Stockfish 18 is included. **Add engine** points at any other UCI program, such as `/usr/bin/stockfish` or a Lc0 build. **UCI options** reads that engine's settings (Hash, Threads, Elo, and so on).

Arrow keys step through the game. F flips the board.

## Source

Python 3.10 or newer, PySide6, and `python-chess`.

```sh
pip install -r requirements.txt
python ply_app.py
```

`sh build-appimage.sh` produces `Ply-x86_64.AppImage` on x86_64 Linux. Stockfish 18 is GPLv3. The piece drawings are Colin M.L. Burnett's Staunton set, CC BY-SA 3.0.
