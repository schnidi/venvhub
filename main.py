import multiprocessing
import os
import sys

multiprocessing.freeze_support()

current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

if "--worker" not in sys.argv:
    from core.errors.watchdog import run_watchdog
    run_watchdog()
    sys.exit(0)
else:
    sys.argv.remove("--worker")
    from core.errors.crash_logger import CrashLogger
    CrashLogger.setup()

    import app_main
    app_main.main()