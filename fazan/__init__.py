import sys

if sys.platform == "win32":  # the file locks that pace the requests do not exist there
    sys.exit("Fazan does not run on Windows itself: install and run it in WSL")
