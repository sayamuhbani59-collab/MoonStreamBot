"""Entry-Point fuer PyInstaller - delegiert an bot.main."""
from bot.main import main

if __name__ == "__main__":
    import sys
    sys.exit(main())
