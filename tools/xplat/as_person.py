"""Runs a command on a hosted Windows computer as a person who is no administrator, which its own account is.

    python tools/xplat/as_person.py [--signed-in] <program> [<argument> ...]

A new account in Users alone, with a sign-in and a profile of its own; or, with --signed-in, the account that is signed in
with its administrator rights taken off, so that Explorer and what starts programs for that person are there. The command
gets this environment but the profile's own places, and its words and exit code are this program's."""
from __future__ import annotations

import contextlib
import ctypes
import os
import secrets
import subprocess
import sys
import tempfile
import time

NAME = "mibo-person"
# learn.microsoft.com/windows/win32/api/winsafer/nf-winsafer-safercreatelevel
SAFER_SCOPEID_USER, SAFER_LEVELID_NORMALUSER, SAFER_LEVEL_OPEN = 2, 0x20000, 1
MEDIUM = "S-1-16-8192"
STARTF_USESTDHANDLES = 0x100
P, D = ctypes.c_void_p, ctypes.c_uint32


def here(argv: list[str]) -> int:
    """Already that person: the variables a new sign-in would have set, then the command."""
    token, place, size = P(), ctypes.create_unicode_buffer(300), D(300)
    k32, adv, env = (ctypes.WinDLL(name, use_last_error=True) for name in ("kernel32", "advapi32", "userenv"))
    k32.GetCurrentProcess.restype = P
    adv.OpenProcessToken.argtypes, env.GetUserProfileDirectoryW.argtypes = [P, D, P], [P, P, P]
    adv.OpenProcessToken(k32.GetCurrentProcess(), 8, ctypes.byref(token))
    env.GetUserProfileDirectoryW(token, place, ctypes.byref(size))
    profile = place.value
    os.environ.update(USERPROFILE=profile, HOMEPATH=profile[2:], USERNAME=os.path.basename(profile),
                      APPDATA=profile + r"\AppData\Roaming", LOCALAPPDATA=profile + r"\AppData\Local",
                      TEMP=profile + r"\AppData\Local\Temp", TMP=profile + r"\AppData\Local\Temp")
    os.makedirs(os.environ["TEMP"], exist_ok=True)
    print("as", profile, "administrator:", bool(ctypes.windll.shell32.IsUserAnAdmin()), flush=True)
    return subprocess.call(argv)


def signed_in(argv: list[str]) -> int:
    """This account's own token as a program that is not run as administrator has it, at the medium level."""
    from mibo.shell import confine
    k32, adv = confine._api()
    level, token = P(), P()
    confine._ok(adv.SaferCreateLevel(SAFER_SCOPEID_USER, SAFER_LEVELID_NORMALUSER, SAFER_LEVEL_OPEN, ctypes.byref(level), None),
                "SaferCreateLevel")
    confine._ok(adv.SaferComputeTokenFromLevel(level, None, ctypes.byref(token), 0, None), "SaferComputeTokenFromLevel")
    sid = confine._Sid(MEDIUM)
    label = confine.SID_AND_ATTRIBUTES(sid.value, confine.SE_GROUP_INTEGRITY)
    confine._ok(adv.SetTokenInformation(token, confine.TOKEN_INTEGRITY_CLASS, ctypes.byref(label), ctypes.sizeof(label)
                                        + adv.GetLengthSid(sid.value)), "SetTokenInformation")
    startup, info = confine.STARTUPINFOW(), confine.PROCESS_INFORMATION()
    startup.cb, startup.dwFlags = ctypes.sizeof(startup), STARTF_USESTDHANDLES
    startup.hStdInput, startup.hStdOutput, startup.hStdError = (confine._handle(fd) for fd in (0, 1, 2))
    confine._ok(k32.CreateProcessAsUserW(token, None, ctypes.create_unicode_buffer(subprocess.list2cmdline(argv)), None, None,
                                         True, 0, None, None, ctypes.byref(startup), ctypes.byref(info)), "CreateProcessAsUser")
    k32.WaitForSingleObject(info.hProcess, confine.INFINITE)
    code = D()
    k32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    return code.value


def new_account(argv: list[str]) -> int:
    word = secrets.token_urlsafe(24) + "-Aa1"
    folder = tempfile.mkdtemp(dir=os.environ["PUBLIC"])
    subprocess.run(["icacls", folder, "/grant", "*S-1-5-32-545:(OI)(CI)F", "/q"], check=True, capture_output=True)
    script = f"""$ErrorActionPreference = 'Stop'
$word = ConvertTo-SecureString $env:MIBO_PERSON -AsPlainText -Force; $env:MIBO_PERSON = ''
if (Get-LocalUser {NAME} -ErrorAction SilentlyContinue) {{ Set-LocalUser {NAME} -Password $word }}
else {{ New-LocalUser {NAME} -Password $word | Out-Null; Add-LocalGroupMember -SID S-1-5-32-545 -Member {NAME} }}
$its = Start-Process $args[0] -ArgumentList $args[1] -WorkingDirectory (Get-Location).Path -LoadUserProfile -PassThru `
  -Credential ([pscredential]::new('{NAME}', $word)) -RedirectStandardOutput '{folder}\\out' -RedirectStandardError '{folder}\\err'
$its.WaitForExit(); exit $its.ExitCode
"""
    with open(os.path.join(folder, "start.ps1"), "w", encoding="utf-8-sig") as file:
        file.write(script)
    starting = subprocess.Popen(["pwsh", "-NoProfile", "-File", os.path.join(folder, "start.ps1"), argv[0],
                                 subprocess.list2cmdline(argv[1:])], env={**os.environ, "MIBO_PERSON": word})
    shown, ended = 0, False
    while not ended:
        time.sleep(1)
        ended = starting.poll() is not None
        with contextlib.suppress(FileNotFoundError), open(os.path.join(folder, "out"), "rb") as file:
            file.seek(shown)
            said = file.read()
            shown += len(said)
            print(said.decode("utf-8", "replace"), end="", flush=True)
    with open(os.path.join(folder, "err"), encoding="utf-8", errors="replace") as file:
        print(file.read(), flush=True)
    return starting.returncode


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    mine = [sys.executable, os.path.abspath(__file__), "--here"]
    if sys.argv[1] == "--here":
        sys.exit(here(sys.argv[2:]))
    if sys.argv[1] == "--signed-in":
        sys.exit(signed_in(mine + sys.argv[2:]))
    sys.exit(new_account(mine + sys.argv[1:]))
