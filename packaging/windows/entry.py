"""The program of the installer's build: `mibo` as the command line has
it, and the `python -m module ...` and `python script.py ...` lines the app starts a part of its own with
(the screen snip, panels/compose.py), since here the program is also the Python."""
import os
import platform
import runpy
import socket
import sys


def _name_windows() -> None:
    """What platform.uname() answers, kept where it keeps its answer. keyring asks it on import, and Python 3.12 and
    later ask Windows' WMI service for it, up to half a second in which nothing of the app shows."""
    version = sys.getwindowsversion()[:3]
    platform._uname_cache = platform.uname_result(
        "Windows", socket.gethostname(), "11" if version >= (10, 0, 22000) else "10",
        ".".join(map(str, version)), os.environ.get("PROCESSOR_ARCHITECTURE", ""))


def main() -> int:
    if sys.platform == "win32":
        _name_windows()
    args = sys.argv[1:]
    if args[:1] == ["-m"] and len(args) > 1:
        sys.argv = args[1:]
        runpy.run_module(args[1], run_name="__main__", alter_sys=True)
        return 0
    if args[:1] and args[0].endswith(".py"):
        # A script in the workshop that starts another (shell/workshop.py), as `python other.py` does.
        sys.argv = args
        sys.path.insert(0, os.path.dirname(os.path.abspath(args[0])))
        runpy.run_path(args[0], run_name="__main__")
        return 0
    from mibo import cli  # noqa: PLC0415 start

    # Opened from its icon or Finder with no command: the app. Asked its version or its help, it answers that.
    if not any(word in cli.COMMANDS for word in args) and not {"--version", "--help", "-h"} & set(args):
        args = ["start", *args]
    return cli.main(args)


if __name__ == "__main__":
    raise SystemExit(main())
