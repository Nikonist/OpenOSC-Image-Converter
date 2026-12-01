# OpenOSC Image Converter v1.0 By Nikonist

Converts any image to a **PNG accepted by the OpenOSC screenshot viewer** on Zoyi ZT-703S / ZT-706S.

Why this converter? Simply to be able to load electronics reminders like formulas, resistors color code, capacitors values code... but any image can be displayed on the device when needed.
Some examples of reminders are included in this project.

## UI

- **Select Folder…** — choose a folder; images appear in the left list  
- **Click** an image — device preview (320×240) on the right  
- **Convert to PNG** — save a firmware-compatible PNG  


Copy the result to:

```text
/openosc/SCREENSHOTS/
```

Then open it under **Settings → Files & USB → Screenshots**.

## Behaviour

| Input | Result |
|--------|--------|
| Already 320×240 | Converted to device RGB PNG |
| Smaller | Centred on a 320×240 black canvas |
| Larger | Scaled to fit (aspect ratio kept), centred |

## Run from source

```bash
pip install -r requirements.txt
python image_converter.py
```

CLI:

```bash
python image_converter.py photo.jpg
python image_converter.py photo.jpg out.png
```

## Build Windows EXE

Double-click `build_windows.bat` or:

```bat
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --onefile --windowed --name "OpenOSC Image Converter" image_converter.py
```

EXE: `dist\OpenOSC Image Converter.exe`
