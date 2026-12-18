#!/bin/sh
# Build Ply-x86_64.AppImage from this directory.
set -eu
cd "$(dirname "$0")"
python3 -m pip install --user python-chess 'PySide6-Essentials==6.8.2.1' pyinstaller
if [ ! -x ./stockfish ]; then
  curl -fsSL -o /tmp/sf18.tar "https://github.com/official-stockfish/Stockfish/releases/download/sf_18/stockfish-ubuntu-x86-64-avx2.tar"
  tar -xOf /tmp/sf18.tar stockfish/stockfish-ubuntu-x86-64-avx2 > ./stockfish
  chmod +x ./stockfish
fi
python3 -m PyInstaller --noconfirm --clean --name ply --onedir \
  --add-binary "stockfish:." \
  --hidden-import ply_lib \
  --hidden-import pieces \
  --hidden-import traps \
  --hidden-import PySide6.QtSvg \
  --collect-all PySide6 \
  --collect-all shiboken6 \
  ply_app.py
APP=Ply.AppDir
rm -rf "$APP"
mkdir -p "$APP/usr"
cp -a dist/ply "$APP/usr/ply"
# The engine sits beside the executable so the app can find it.
if [ ! -x "$APP/usr/ply/stockfish" ] && [ -x "$APP/usr/ply/_internal/stockfish" ]; then
  cp "$APP/usr/ply/_internal/stockfish" "$APP/usr/ply/stockfish"
fi
cat > "$APP/ply.desktop" << 'EOF'
[Desktop Entry]
Type=Application
Name=Ply
Comment=Review a PGN with any UCI engine
Exec=ply
Icon=ply
Categories=Game;
Terminal=false
EOF
python3 - << 'PY'
from PIL import Image, ImageDraw
img = Image.new("RGB", (256, 256), "#1c1712")
d = ImageDraw.Draw(img)
d.rounded_rectangle((28, 28, 228, 228), radius=28, fill="#b58863")
d.rectangle((48, 48, 118, 118), fill="#f0d9b5")
d.rectangle((138, 48, 208, 118), fill="#1c1712")
d.rectangle((48, 138, 118, 208), fill="#1c1712")
d.rectangle((138, 138, 208, 208), fill="#f0d9b5")
img.save("Ply.AppDir/ply.png")
PY
cat > "$APP/AppRun" << 'EOF'
#!/bin/sh
HERE=$(dirname "$(readlink -f "$0")")
exec "$HERE/usr/ply/ply" "$@"
EOF
chmod +x "$APP/AppRun"
if [ ! -x /tmp/appimagetool.AppImage ]; then
  curl -fsSL -o /tmp/appimagetool.AppImage -L "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
  chmod +x /tmp/appimagetool.AppImage
fi
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 /tmp/appimagetool.AppImage "$APP" Ply-x86_64.AppImage
echo "built $(pwd)/Ply-x86_64.AppImage"
