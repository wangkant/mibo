"""Running a command that was read and allowed: on Windows here, on macOS and Linux in posixrun.py.

Each command gets its own profile-less PowerShell (a warm `Spare` per token), no app keys, a time limit, capped output
and confine.py's limits, else it is not run; nothing one command leaves reaches the next. The preamble's Remove-Item
moves to the Recycle Bin, so a delete by command can be taken back. One held to its folders (`work`) runs behind the wall
of winwall.py, where nothing goes to the bin."""
from __future__ import annotations

import base64
import contextlib
import ctypes
import errno
import html
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import typing
from collections.abc import Callable, Sequence
from pathlib import Path

from mibo import guards as guardrails
from mibo.shell import confine, guards, posixrun, scratch, wall
from mibo.shell.acts import Reading
from mibo.shell.jobs import Job
from mibo.shell.output import HIDDEN as HIDDEN  # re-export: floors read run.HIDDEN
from mibo.shell.output import TIME_LIMIT_S, Kept, clipped, hide_secret_names

if typing.TYPE_CHECKING:
    from mibo.shell import netproxy


def _windows() -> str:
    """Windows' own folder, as the computer names it."""
    return os.environ.get("SYSTEMROOT") or r"C:\Windows"


POWERSHELL = os.path.join(_windows(), r"System32\WindowsPowerShell\v1.0\powershell.exe")
# How long a PowerShell just started may take before its first answer (a command's own first line, the parser's
# first parse): it loads PowerShell and compiles its types first, and on a busy computer that alone has taken
# more than read.READ_TIMEOUT_S. Not part of a command's own time (TIME_LIMIT_S), which is counted from the
# command's first line, as subprocess.run counts its timeout once the child is started (CPython, subprocess.py:
# Popen, then communicate(input, timeout=timeout)). [own choice: 90, the cap the parser's start already had]
START_TIMEOUT_S = 90
# The only variables a command's PowerShell gets from this process.
ENV_KEPT = ("SystemRoot", "windir", "SystemDrive", "ComSpec", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE",
            "HOMEPATH", "USERNAME", "USERDOMAIN", "COMPUTERNAME", "APPDATA", "LOCALAPPDATA", "PUBLIC", "ProgramData",
            "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "CommonProgramFiles", "CommonProgramFiles(x86)",
            "CommonProgramW6432", "OS", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OneDrive",
            # Where a computer keeps PowerShell's index of modules, without which each command that needs one makes it anew.
            "PSModuleAnalysisCachePath")
_ENV_KEPT_UPPER = {name.upper() for name in ENV_KEPT}
# After dsh's pwsh-local (MIT, see NOTICE): Windows PowerShell writes the OEM code page unless told. Programs
# it starts still write that code page and are read in it; what PowerShell prints goes out through a UTF-8
# writer of its own, and file cmdlets read and write UTF-8, not the ANSI code page.
PREAMBLE = ("$__out = [System.IO.StreamWriter]::new([Console]::OpenStandardOutput(), "
            "[System.Text.UTF8Encoding]::new($false)); $__out.AutoFlush = $true; "
            "$__err = [System.IO.StreamWriter]::new([Console]::OpenStandardError(), "
            "[System.Text.UTF8Encoding]::new($false)); $__err.AutoFlush = $true; "
            "$OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
            "$ProgressPreference = 'SilentlyContinue'; "
            "[System.Threading.Thread]::CurrentThread.CurrentUICulture = 'en-US'; "
            "$PSDefaultParameterValues = @{'Format-Table:AutoSize' = $true; "
            + "; ".join(f"'{c}:Encoding' = 'UTF8'" for c in ("Get-Content", "Set-Content", "Add-Content", "Out-File",
                                                               "Select-String", "Import-Csv", "Export-Csv"))
            + "}; "
            # Modules load only from Windows' own folders, never from one a command could have written to, PowerShell's own
            # first (parse.ps1).
            "$env:PSModulePath = \"$PSHOME\\Modules;$env:ProgramFiles\\WindowsPowerShell\\Modules\"\n")
# The command runs inside this, so a table is as wide as its text and not cut at a console's width, each error
# is one line apart from the output, and the exit code is a program's own or the command's `exit`. A refusal
# ends with its ErrorCategory, which no display language changes as it does the message ("拒绝访问。" on Chinese
# Windows), for guards.refused_line. A program's own stderr comes as records too (NativeCommandError for its first
# line, NativeCommandErrorMessage after): it is output as a terminal shows it, each line marked with this run's own
# mark so the reader keeps it for refused_line as well; only PowerShell's own errors are errors.
WRAP = ("& {{\n{command}\n}} 2>&1 | ForEach-Object {{ if ($_ -is [System.Management.Automation.ErrorRecord]) {{ "
        "if ($_.FullyQualifiedErrorId -like 'NativeCommandError*') {{ '{native}' + $_.Exception.Message }} else {{ "
        "$__err.WriteLine(($(if ($_.InvocationInfo.MyCommand.Name) {{ $_.InvocationInfo.MyCommand.Name + ': ' }})"
        " + $_.Exception.Message + $(if ($_.CategoryInfo.Category -eq 'PermissionDenied') {{ ' (PermissionDenied)' }}))"
        " -replace '\\s*\\r?\\n\\s*', ' ') }} }} else {{ $_ }} }} "
        "| Out-String -Width 2048 -Stream | ForEach-Object {{ $__out.WriteLine($_.TrimEnd()) }}\n"
        "if ($LASTEXITCODE) {{ exit $LASTEXITCODE }}\n")
# Remove-Item as the Recycle Bin: a function comes before the cmdlet, and the aliases rm, del, ri and rd reach it
# too. Each item goes to the bin as files.recycle sends it, after Electron's MoveItemToTrashWithError and
# DeleteFileProgressSink (shell/common/platform_util_win.cc, MIT, see NOTICE): IFileOperation with Electron's flags
# less FOFX_SHOWELEVATIONPROMPT (Mibo never elevates and shows no window), silent and without an error dialog
# (FileSystem.DeleteFile would show one on screen for a file in use), a sink whose PreDeleteItem stops an item whose
# volume has no bin before anything of it is gone, and whose PostDeleteItem tells an item in the bin from one deleted
# for good. An item larger than its bin holds, which Windows deletes for good past the sink, is not handed over (Room,
# as files.bin_room and files._larger). It runs on PowerShell's own thread, a single-threaded apartment as
# IFileOperation needs (Windows PowerShell's default since 3.0). A link is removed as itself; each path moved is
# written to $__bin for the turn's list of changes (checkpoint.py), each one the bin cannot take (no bin on its
# volume, or larger than the bin holds) and left as it was to $__nobin; one not moved because it is in use or out of
# the command's reach is an error and no more. The types are compiled while the PowerShell waits, so a delete does
# not wait for them.
BIN = r"""Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32;
namespace Mibo {
// IFileOperationProgressSink and IFileOperation as shobjidl_core.h orders them; only the slots used are spelled out.
[ComImport, Guid("04b0f1a7-9490-44bc-96e1-4296a31252e2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IFileOperationProgressSink {
  [PreserveSig] int StartOperations(); [PreserveSig] int FinishOperations(int hr);
  [PreserveSig] int PreRenameItem(uint flags, IntPtr item, IntPtr name);
  [PreserveSig] int PostRenameItem(uint flags, IntPtr item, IntPtr name, int hr, IntPtr created);
  [PreserveSig] int PreMoveItem(uint flags, IntPtr item, IntPtr folder, IntPtr name);
  [PreserveSig] int PostMoveItem(uint flags, IntPtr item, IntPtr folder, IntPtr name, int hr, IntPtr created);
  [PreserveSig] int PreCopyItem(uint flags, IntPtr item, IntPtr folder, IntPtr name);
  [PreserveSig] int PostCopyItem(uint flags, IntPtr item, IntPtr folder, IntPtr name, int hr, IntPtr created);
  [PreserveSig] int PreDeleteItem(uint flags, IntPtr item);
  [PreserveSig] int PostDeleteItem(uint flags, IntPtr item, int hr, IntPtr created);
  [PreserveSig] int PreNewItem(uint flags, IntPtr folder, IntPtr name);
  [PreserveSig] int PostNewItem(uint flags, IntPtr folder, IntPtr name, IntPtr template, uint attributes, int hr,
    IntPtr item);
  [PreserveSig] int UpdateProgress(uint total, uint done); [PreserveSig] int ResetTimer();
  [PreserveSig] int PauseTimer(); [PreserveSig] int ResumeTimer();
}
[ComImport, Guid("947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IFileOperation {
  void Advise(); void Unadvise(); [PreserveSig] int SetOperationFlags(uint flags); void SetProgressMessage();
  void SetProgressDialog(); void SetProperties(); void SetOwnerWindow(); void ApplyPropertiesToItem();
  void ApplyPropertiesToItems(); void RenameItem(); void RenameItems(); void MoveItem(); void MoveItems();
  void CopyItem(); void CopyItems(); [PreserveSig] int DeleteItem(IntPtr item, IFileOperationProgressSink sink);
  void DeleteItems(); void NewItem(); [PreserveSig] int PerformOperations();
  [PreserveSig] int GetAnyOperationsAborted(out int aborted);
}
public class Sink : IFileOperationProgressSink {
  public bool Placed, Refused;
  // TSF_DELETE_RECYCLE_IF_POSSIBLE is missing for an item whose volume has no bin: E_ABORT cancels its delete.
  public int PreDeleteItem(uint flags, IntPtr item) {
    if ((flags & 0x80) != 0) { return 0; }
    Refused = true; return unchecked((int)0x80004004); }
  // `created` is the item in the Recycle Bin, null when it was deleted for good.
  public int PostDeleteItem(uint flags, IntPtr item, int hr, IntPtr created) {
    Placed = hr >= 0 && created != IntPtr.Zero; return 0; }
  public int StartOperations() { return 0; } public int FinishOperations(int hr) { return 0; }
  public int PreRenameItem(uint flags, IntPtr item, IntPtr name) { return 0; }
  public int PostRenameItem(uint flags, IntPtr item, IntPtr name, int hr, IntPtr created) { return 0; }
  public int PreMoveItem(uint flags, IntPtr item, IntPtr folder, IntPtr name) { return 0; }
  public int PostMoveItem(uint flags, IntPtr item, IntPtr folder, IntPtr name, int hr, IntPtr created) { return 0; }
  public int PreCopyItem(uint flags, IntPtr item, IntPtr folder, IntPtr name) { return 0; }
  public int PostCopyItem(uint flags, IntPtr item, IntPtr folder, IntPtr name, int hr, IntPtr created) { return 0; }
  public int PreNewItem(uint flags, IntPtr folder, IntPtr name) { return 0; }
  public int PostNewItem(uint flags, IntPtr folder, IntPtr name, IntPtr template, uint attributes, int hr,
    IntPtr item) { return 0; }
  public int UpdateProgress(uint total, uint done) { return 0; } public int ResetTimer() { return 0; }
  public int PauseTimer() { return 0; } public int ResumeTimer() { return 0; }
}
// How many bytes the Recycle Bin of a path's volume holds, 0 where Windows deletes for good, read as files.bin_room
// reads it; and whether an item is larger than that, as files._larger measures it.
public static class Room {
  [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
  static extern bool GetVolumePathNameW(string path, StringBuilder root, int size);
  [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern uint GetDriveTypeW(string root);
  [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
  static extern bool GetVolumeNameForVolumeMountPointW(string root, StringBuilder name, int size);
  [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
  static extern bool GetDiskFreeSpaceExW(string root, out ulong free, out ulong total, out ulong totalFree);
  public static long Of(string path) {
    foreach (RegistryKey hive in new RegistryKey[] { Registry.CurrentUser, Registry.LocalMachine }) {
      using (RegistryKey key = hive.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer")) {
        if (key != null && 1.Equals(key.GetValue("NoRecycleFiles"))) { return 0; }
      }
    }
    var root = new StringBuilder(path.Length + 2);
    if (!GetVolumePathNameW(path, root, root.Capacity) || GetDriveTypeW(root.ToString()) != 3) { return 0; }
    var name = new StringBuilder(64);
    if (!GetVolumeNameForVolumeMountPointW(root.ToString(), name, 64)) { return 0; }
    string volume = name.ToString();
    int open = volume.IndexOf('{');
    object nuke = null, max = null;
    using (RegistryKey key = Registry.CurrentUser.OpenSubKey(
        @"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume\" +
        volume.Substring(open, volume.IndexOf('}') - open + 1))) {
      if (key != null) { nuke = key.GetValue("NukeOnDelete"); max = key.GetValue("MaxCapacity"); }
    }
    if (nuke is int && (int)nuke != 0) { return 0; }
    ulong free, total, totalFree;
    if (!GetDiskFreeSpaceExW(root.ToString(), out free, out total, out totalFree)) { return 0; }
    const long MiB = 1024 * 1024;
    double first = 40.0 * 1024 * MiB;
    long room = max is int ? (long)(int)max * MiB
      : (long)((0.10 * Math.Min(total, first) + 0.05 * Math.Max(total - first, 0)) / MiB) * MiB;
    // The policy "Maximum allowed Recycle Bin size", a percentage of the volume, comes before the person's own.
    foreach (RegistryKey hive in new RegistryKey[] { Registry.CurrentUser, Registry.LocalMachine }) {
      using (RegistryKey key = hive.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer")) {
        object percent = key == null ? null : key.GetValue("RecycleBinSize");
        if (percent is int) { room = Math.Min(room, (long)(total / 100 * (ulong)(int)percent)); }
      }
    }
    return room;
  }
  public static bool Larger(string path, long limit) {
    var top = new FileInfo(path);
    if ((top.Attributes & FileAttributes.Directory) == 0) { return top.Length > limit; }
    if ((top.Attributes & FileAttributes.ReparsePoint) != 0) { return false; }
    long size = 0;
    var todo = new Stack<DirectoryInfo>();
    todo.Push(new DirectoryInfo(path));
    while (todo.Count > 0) {
      foreach (FileSystemInfo entry in todo.Pop().EnumerateFileSystemInfos()) {
        if ((entry.Attributes & FileAttributes.Directory) == 0) {
          size += ((FileInfo)entry).Length;
          if (size > limit) { return true; }
        } else if ((entry.Attributes & FileAttributes.ReparsePoint) == 0) { todo.Push((DirectoryInfo)entry); }
      }
    }
    return false;
  }
}
public static class Bin {
  [DllImport("ntdll.dll")] static extern sbyte RtlSetProcessPlaceholderCompatibilityMode(sbyte mode);
  // A cloud folder's files (OneDrive's placeholders) show to powershell.exe as reparse points, which is what a link
  // is told by. Set to PHCM_DISGUISE_PLACEHOLDER they show as the plain files and folders they are to most
  // programs, the app's own process among them, so what the app read is what the command sees.
  public static void Plain() { RtlSetProcessPlaceholderCompatibilityMode(1); }
  [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
  static extern int SHCreateItemFromParsingName(string path, IntPtr bc, ref Guid riid, out IntPtr item);
  // FOF_NO_UI | FOFX_ADDUNDORECORD | FOF_NOERRORUI | FOF_SILENT | FOFX_RECYCLEONDELETE, as files.RECYCLE_FLAGS.
  const uint Flags = 0x0614 | 0x20000000 | 0x0400 | 0x0004 | 0x00080000;
  // 0: in the Recycle Bin. 1: the bin cannot take it (its volume has none, or it is larger than the bin holds) and
  // it is left as it was. 2: not moved for another reason (in use, no access, a size that cannot be read).
  public static int Recycle(string path) {
    // Windows deletes an item larger than the bin holds for good, past the sink's reach: it is not handed over
    // (files.recycle).
    try { long room = Room.Of(path); if (room == 0 || Room.Larger(path, room)) { return 1; } }
    catch (Exception) { return 2; }
    var op = (IFileOperation)Activator.CreateInstance(
      Type.GetTypeFromCLSID(new Guid("3ad05575-8857-4850-9277-11b85bdb8e09")));  // CLSID_FileOperation
    try {
      var iid = new Guid("43826d1e-e718-42ee-bc55-a1e261c37bfe");  // IID_IShellItem
      IntPtr item;
      if (SHCreateItemFromParsingName(path, IntPtr.Zero, ref iid, out item) < 0) { return 2; }
      try {
        var sink = new Sink(); int aborted;
        bool moved = op.SetOperationFlags(Flags) >= 0 && op.DeleteItem(item, sink) >= 0
          && op.PerformOperations() >= 0 && op.GetAnyOperationsAborted(out aborted) >= 0 && aborted == 0
          && sink.Placed;
        return moved ? 0 : sink.Refused ? 1 : 2;
      } finally { Marshal.Release(item); }
    } finally { Marshal.ReleaseComObject(op); }
  }
}
}
'@
[Mibo.Bin]::Plain()
# Deletes one item for good, for `destroy` and the scratch folder: a folder's items first, then the folder, by .NET's
# plain deletes. A link or junction is removed as itself and never entered (.NET Framework's own recursive
# Directory.Delete fails on a junction with "Access to the path is denied"); a read-only file or folder has the
# attribute cleared first.
function __Gone([string]$p) {
  $a = [IO.File]::GetAttributes($p)
  $folder = [bool]($a -band [IO.FileAttributes]::Directory)
  if ($folder -and -not ($a -band [IO.FileAttributes]::ReparsePoint)) {
    foreach ($inside in [IO.Directory]::GetFileSystemEntries($p)) { __Gone $inside }
  }
  if ($a -band [IO.FileAttributes]::ReadOnly) {
    [IO.File]::SetAttributes($p, $a -band -bnot [IO.FileAttributes]::ReadOnly)
  }
  if ($folder) { [IO.Directory]::Delete($p) } else { [IO.File]::Delete($p) }
}
function Remove-Item {
  [CmdletBinding()]
  param([Parameter(Position = 0, ValueFromPipeline = $true)][string[]]$Path,
        [Parameter(ValueFromPipelineByPropertyName = $true)][Alias('PSPath', 'LP')][string[]]$LiteralPath,
        [string]$Filter, [string[]]$Include, [string[]]$Exclude, [switch]$Recurse, [switch]$Force,
        # Nobody is there to answer it: taken, as Expand-Archive hands it on, and asked by the app before anything runs.
        [switch]$Confirm)
  process {
    $more = @{ Force = $Force }
    foreach ($key in 'Filter', 'Include', 'Exclude') { if ($PSBoundParameters[$key]) { $more[$key] = $PSBoundParameters[$key] } }
    # Items named as they are (from a listing down the pipeline): -Include, -Exclude and -Filter pick among them by
    # name, as the cmdlet does.
    $items = if ($LiteralPath) {
      Get-Item -LiteralPath $LiteralPath -Force | Where-Object {
        $n = $_.Name
        (-not $Include -or @($Include | Where-Object { $n -like $_ }).Count) -and
        (-not $Exclude -or -not @($Exclude | Where-Object { $n -like $_ }).Count) -and
        (-not $Filter -or $n -like $Filter)
      }
    } else { Get-Item -Path $Path @more }
    foreach ($item in $items) {
      $full = $item.FullName
      # A link or junction is removed as itself. Only those: any other reparse point (a cloud file that still shows
      # as one) is a file like any other and goes to the bin.
      if ($item.LinkType -in 'SymbolicLink', 'Junction') {
        if ($item.PSIsContainer) { [IO.Directory]::Delete($full) } else { [IO.File]::Delete($full) }
        continue
      }
      if ($item.PSIsContainer -and -not $Recurse -and @(Get-ChildItem -LiteralPath $full -Force).Count) {
        Write-Error "$full has items in it and -Recurse was not given"
        continue
      }
      if ($item.PSIsContainer -and ($Include -or $Exclude -or $Filter) -and @(Get-ChildItem -LiteralPath $full -Force).Count) {
        Write-Error "$full is a folder with items in it, and -Include, -Exclude or -Filter pick among names: it was left. Name what to remove in it."
        continue
      }
      # Gone with a folder this same call already moved.
      if (-not (Test-Path -LiteralPath $full)) { continue }
      # Inside the chat's scratch folder, where a command of the scratch tier runs (scratch.py), it is deleted for good:
      # the Recycle Bin is out of that command's reach.
      if ($__scratch -and $full.StartsWith($__scratch + '\', [StringComparison]::OrdinalIgnoreCase)) {
        __Gone $full
        continue
      }
      $went = [Mibo.Bin]::Recycle($full)
      if ($went -eq 0) { [IO.File]::AppendAllText($__bin, $full + "`n") }
      elseif (-not (Test-Path -LiteralPath $full)) {
        Write-Error "Windows deleted $full for good instead of moving it to the Recycle Bin"
      }
      elseif ($went -eq 1) {
        [IO.File]::AppendAllText($__nobin, $full + "`n")
        Write-Error "The Recycle Bin cannot take $full (its drive has none, or it is larger than the bin holds), so nothing of it was deleted"
      }
      else { Write-Error "Windows could not move $full to the Recycle Bin (in use, or no access), so nothing of it was deleted" }
    }
  }
}
"""
# Deletes each of $__gone for good, for `destroy`, by the preamble's __Gone (BIN).
DESTROY = "foreach ($p in $__gone) { try { __Gone $p } catch { Write-Error $_ } }"
# How long a delete for good may take: a folder larger than its Recycle Bin holds many files.
DESTROY_LIMIT_S = 600
# What the PowerShell's command line itself holds: it takes the rest of its start (PREAMBLE, BIN and WAIT) as one
# line of its input, in UTF-8 and base64, and runs it in the top scope. The whole is longer than a command line may
# be (32,767 characters, CreateProcess).
BOOT = ("$__boot = [Console]::In.ReadLine()\nif (-not $__boot) { exit }\n"
        ". ([ScriptBlock]::Create([System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($__boot))))\n")
# What the waiting PowerShell does with a command: one line, the command's script in UTF-8 and base64, run in the
# top scope as -EncodedCommand runs a script. No line (the app went away) ends it.
WAIT = ("$__line = [Console]::In.ReadLine()\nif (-not $__line) { exit }\n"
        ". ([ScriptBlock]::Create([System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($__line))))\n")
# Error records as Windows PowerShell writes them to a redirected stderr (CLIXML).
CLIXML_SAID = re.compile(r'<S S="(Error|warning)">(.*?)</S>', re.DOTALL)
def environment() -> dict:
    """The environment a command gets: the listed variables and a PATH of system folders and the person's own."""
    env = {k: v for k, v in os.environ.items() if k.upper() in _ENV_KEPT_UPPER}
    root = _windows()
    path = [os.path.join(root, "System32"), root, os.path.join(root, r"System32\Wbem"),
            os.path.join(root, r"System32\WindowsPowerShell\v1.0"), os.path.join(root, r"System32\OpenSSH")]
    apps = os.path.join(env.get("LOCALAPPDATA", ""), r"Microsoft\WindowsApps")
    # The person's own program folders (git, ffmpeg, 7-Zip), as their terminal finds them; not this app's Python.
    own = os.path.normcase(os.path.realpath(sys.prefix))
    theirs = [p for p in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(p) and os.path.isdir(p)
              and not os.path.normcase(os.path.realpath(p)).startswith(own)]
    env["PATH"] = ";".join(dict.fromkeys(path + ([apps] if env.get("LOCALAPPDATA") else []) + theirs))
    env["NO_COLOR"] = "1"
    # Python writes each line as it prints it, not when its buffer fills, so the page sees it run.
    env["PYTHONUNBUFFERED"] = "1"
    return env


def elevated() -> bool:
    """This app itself runs as administrator, which a child would inherit."""
    if sys.platform != "win32":
        return False
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def _waiting_powershell() -> str:
    encoded = base64.b64encode(BOOT.encode("utf-16-le")).decode("ascii")
    return subprocess.list2cmdline([POWERSHELL, "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded])


def _booting(process: confine.Process, job: confine.Job) -> tuple[confine.Process, confine.Job]:
    """A PowerShell just started (`_waiting_powershell`), given the rest of its start."""
    def boot() -> None:
        # The pipe holds less than the line, so the write ends only once the PowerShell reads: off this thread,
        # and done before a command's own line is written (`_ran` waits for it).
        with contextlib.suppress(OSError):
            process.stdin.write(base64.b64encode((PREAMBLE + BIN + WAIT).encode("utf-8")) + b"\n")
            process.stdin.flush()

    process.boot = threading.Thread(target=boot, daemon=True)
    process.boot.start()
    return process, job


class Spare:
    """The PowerShells waiting for the next command, one under each token a command may run under (`KINDS`), each in
    its job from its first instruction. The two most commands use wait from the start; the others are started
    when first needed and then kept waiting too."""

    # (tier, read as using the network, through the network filter) of each token: confine.sids gives what it carries.
    KINDS: typing.ClassVar[dict] = {"read": ("read", False, False), "scratch": ("scratch", False, False),
                                    "change": ("change", False, False), "online": ("change", True, False),
                                    "install": ("install", True, False), "program": ("program", True, False),
                                    "online-proxied": ("change", True, True), "install-proxied": ("install", True, True)}

    def __init__(self):
        self.lock = threading.Lock()
        self.waiting: dict[str, tuple[confine.Process, confine.Job]] = {}

    @staticmethod
    def kind(tier: str, online: bool, proxied: bool = False) -> str:
        if tier in ("read", "scratch", "program"):
            return tier
        if tier == "install" or online:
            return ("install" if tier == "install" else "online") + ("-proxied" if proxied else "")
        return "change"

    @classmethod
    def _start(cls, kind: str) -> tuple[confine.Process, confine.Job]:
        tier, online, proxied = cls.KINDS[kind]
        env = scratch.offline(environment()) if tier == "scratch" else environment()
        try:
            # It waits in Windows' own folder, so it holds no granted folder open.
            return _booting(*confine.start(_waiting_powershell(), _windows(), env, tier, online=online, proxied=proxied))
        except confine.Unconfined:
            raise
        except OSError as e:
            raise confine.Unconfined(e.errno, str(e)) from e

    def warm(self, kinds: tuple = ("read", "change")) -> None:
        """One is waiting under each of `kinds` (the two usual tokens) from now on, started if none is; one that
        cannot be started is tried again when a command needs it."""
        with self.lock:
            for kind in kinds:
                if kind not in self.waiting or self.waiting[kind][0].poll() is not None:
                    with contextlib.suppress(confine.Unconfined):
                        self.waiting[kind] = self._start(kind)

    def take(self, tier: str, online: bool = False, proxied: bool = False) -> tuple[confine.Process, confine.Job]:
        """The one waiting under the token of `tier` and `online`, or a new one when none is. The one to wait in
        its place is started by `run` once this one runs its command (`warm`): started here, the two would load
        PowerShell at the same time and the command would wait for both. Unconfined when none can be."""
        kind = self.kind(tier, online, proxied)
        with self.lock:
            taken = self.waiting.pop(kind, None)
        if taken is not None and taken[0].poll() is not None:
            taken[0].clean()
            taken[1].close()
            taken = None
        return taken or self._start(kind)

    def close(self) -> None:
        """Ends the ones waiting: the app is closing."""
        with self.lock:
            for process, job in self.waiting.values():
                job.end()
                job.close()
                process.wait()
                process.clean()
            self.waiting.clear()


SPARE = Spare()


def _line(raw: bytes) -> str:
    """One line of output: UTF-8 from PowerShell's own writer, else the console code page it wrote itself in."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("oem" if sys.platform == "win32" else "latin-1", errors="replace")


def _quoted(text: str) -> str:
    """`text` as a single-quoted PowerShell string: each character PowerShell reads as a single quote is doubled, as
    its own CodeGeneration.EscapeSingleQuotedStringContent does (a folder's name may hold a curly one)."""
    return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", text) + "'"


def errors_of(raw: bytes, warnings: bool = True) -> str:
    """The error text in what Windows PowerShell wrote to stderr (CLIXML), and with `warnings` theirs, as plain lines."""
    text = "\n".join(_line(line) for line in raw.splitlines())
    own, _, xml = text.partition("#< CLIXML")
    plain = own + "".join(html.unescape(re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m.group(1), 16)), part))
                          for kind, part in CLIXML_SAID.findall(xml) if warnings or kind == "Error")
    return clipped("\n".join(line.rstrip() for line in plain.replace("\r\n", "\n").split("\n") if line.strip()))


def run(command: str, cwd: str, *, tier: str, online: bool = False, home: Path | None = None,
        limit_s: float = TIME_LIMIT_S, stop: threading.Event | None = None, progress: dict | None = None,
        scratch_folder: str = "", read_: Reading | None = None, closed: Sequence[str] = (), work: Sequence[str] = (),
        shut: Sequence[str] = (), job: Job | None = None, network: bool = False,
        lease: netproxy.Lease | None = None) -> dict:
    """Runs `command` in `cwd` under `tier`'s and `online`'s limits: {"code", "out", "err", "native", "clipped",
    "timed_out", "unready", "stopped", "seconds", "recycled", "unbinned"}. `limit_s` and `seconds` count from the
    script's first line, start-up capped apart (START_TIMEOUT_S); `stop`, from another thread, ends the whole tree.
    Remove-Item deletes for good in `scratch_folder` (scratch tier). confine.Unconfined, nothing run, if limits fail. With
    a `job`, one still running at `limit_s` moves to the background (jobs.py) and this returns once it ends.
    Off Windows posixrun.py runs it by its reading `read_`, which may not open `closed` when the system holds it. `work`: the
    folders alone it may change, but for the places `shut` in them, on a system that holds a command so (wall.holds_work);
    `network`: with the network open (macOS and Linux, wall.holds_online); `lease`: through the network filter, a command
    online or an install (netproxy.py), its variables given and on Windows its token held to the proxy (confine.PROXIED_SID)."""
    if sys.platform != "win32":
        return posixrun.run(command, cwd, read_, limit_s=limit_s, stop=stop, progress=progress, closed=closed, work=work,
                            shut=shut, job=job, network=network, lease=lease)
    if home is not None:
        guards.keeper(home).ready()
    more = {"limit_s": limit_s, "stop": stop, "progress": progress, "background": job}
    if work:
        return _held(command, cwd, read_, closed, work, shut, **more)
    proxied = lease is not None and SPARE.kind(tier, online, True).endswith("-proxied")
    kind = SPARE.kind(tier, online, proxied)
    return _ran(*SPARE.take(tier, online, proxied), command, cwd, bins=confine.low_folder() if tier in confine.LOW_TIERS else None,
                scratch_folder=scratch_folder if tier == "scratch" else "", warm=lambda: SPARE.warm((kind,)),
                lease=lease if proxied else None, **more)


# The commands behind the wall now.
_HELD: list[confine.Job] = []


def close() -> None:
    """Ends the command behind the wall and what waits for the next, and lets the wall go: the app is closing."""
    from mibo.shell import winwall  # noqa: PLC0415 cycle
    for job in _HELD:
        job.end()
        until = time.monotonic() + posixrun.REST_S
        while job.handle and job.running() and time.monotonic() < until:
            time.sleep(0.01)
    SPARE.close()
    winwall.close()


def _held(command: str, cwd: str, read_: Reading, closed: Sequence[str], work: Sequence[str], shut: Sequence[str],
          **more) -> dict:
    """A command behind the wall, by a PowerShell of its own: `_ran`'s dictionary, with "shut", "limit" and "unsaid" as
    posixrun.run gives them. It is told that there is no network, which the wall says by silence, and gets the person's git settings
    from a file it can read."""
    from mibo.shell import winwall  # noqa: PLC0415 cycle
    before = wall.standing(work, shut)
    with posixrun.folder() as own:
        if not own:
            raise confine.Unconfined(errno.ENOSPC, os.strerror(errno.ENOSPC))
        env = {**scratch.offline(environment()), "NO_PROXY": "localhost,127.0.0.1,::1",
               "GIT_CONFIG_GLOBAL": posixrun.git_settings(own), "XDG_CONFIG_HOME": os.path.join(own, "config")}
        process, job = _booting(*winwall.start(_waiting_powershell(), _windows(), env, work, closed))
        _HELD.append(job)
        try:
            done = _ran(process, job, command, cwd, **more)
        finally:
            _HELD.remove(job)
    return {**done, "held": True, "shut": wall.changed(before, wall.standing(work, shut)),
            "limit": posixrun.LIMIT if _refused(done) else "",
            # A connection is not refused there but waits, as slow work does.
            "unsaid": done["timed_out"] or posixrun.unsaid(done, read_)}


# What programs print of what the wall refused, beside posixrun.REFUSED: PowerShell's own mark of it, Python's words for a
# name or an address not reached, Git Bash's when it cannot start, and git's of a program it could not.
REFUSED = re.compile(r"PermissionDenied|is denied|to the Recycle Bin|getaddrinfo failed|\bWinError 1(?:0013|006[0-5]|1001)\b|"
                     r"\b(?:ECONNREFUSED|ETIMEDOUT)\b|remote name could not be resolved|Unable to connect|ProxyError|"
                     r"Win32 error 5\b|cannot (?:spawn|exec)|external filter", re.IGNORECASE)


def _refused(done: dict) -> bool:
    """The wall refused a command something it needed: by its words, those of Windows in its own language among them, or by
    an end Windows gave it (an NTSTATUS). What one that went well printed is what it found, but for its errors."""
    said = "\n".join([done["err"], done["native"], done["out"] if done["code"] else ""])
    return bool(REFUSED.search(said) or posixrun.REFUSED.search(said) or ctypes.FormatError(5).strip() in said
                or (done["code"] or 0) >= 0xC0000000)


def _leased(lease: netproxy.Lease) -> str:
    """The lines that point a command at the network filter. Windows' variables have one name whatever its case, and an
    empty value takes one away, which $env: refuses. Windows PowerShell's Invoke-WebRequest and WebClient read no variable,
    only .NET's default proxy, and sign in when the filter asks (netproxy._refusal); .NET goes around a proxy for loopback."""
    return ("".join(f"[Environment]::SetEnvironmentVariable({_quoted(name)}, {_quoted(value)})\n"
                    for name, value in {k.upper(): v for k, v in lease.env().items()}.items())
            + f"$__proxy = New-Object System.Net.WebProxy({_quoted(f'http://127.0.0.1:{lease.port}')}, $false)\n"
            + f"$__proxy.Credentials = New-Object System.Net.NetworkCredential({_quoted(lease.user)}, {_quoted(lease.token)})\n"
            + "[System.Net.WebRequest]::DefaultWebProxy = $__proxy\n")


def _ran(process: confine.Process, job: confine.Job, command: str, cwd: str, *, limit_s: float, stop: threading.Event | None,
         progress: dict | None, bins: str | None = None, scratch_folder: str = "", warm: Callable[[], None] = lambda: None,
         background: Job | None = None, lease: netproxy.Lease | None = None) -> dict:
    """`command` run by a PowerShell that waits for it: `run`'s dictionary. `bins`: the folder the lists of what went to
    the Recycle Bin are kept in; `warm`: called once the PowerShell runs it; `background`: the job it becomes at
    `limit_s`; `lease`: the network filter's, whose variables are set for this command alone and whose proxy its own web
    cmdlets use."""
    logs = []
    for prefix in ("mibo-bin-", "mibo-nobin-"):
        # Where a command at low integrity may write them too.
        handle, log = tempfile.mkstemp(prefix=prefix, suffix=".txt", dir=bins)
        os.close(handle)
        logs.append(log)
    bin_log, nobin_log = logs
    quoted = _quoted(cwd)
    # The script's first line is a mark of this run's own, which the reader takes out: the command's time starts
    # there. Then it moves into `cwd`, and runs nothing anywhere else when that is gone.
    mark = "mibo-begun-" + secrets.token_hex(8)
    native_mark = "mibo-native-" + secrets.token_hex(8)
    script = (f"$__out.WriteLine('{mark}')\n$__bin = {_quoted(bin_log)}\n$__nobin = {_quoted(nobin_log)}\n"
              f"$__scratch = {_quoted(scratch_folder.rstrip(chr(92)))}\n"
              f"try {{ Set-Location -LiteralPath {quoted} -ErrorAction Stop }} catch {{ $__err.WriteLine($_); exit 1 }}\n"
              f"[Environment]::CurrentDirectory = {quoted}\n"
              + (_leased(lease) if lease else "") + WRAP.format(command=command, native=native_mark))
    taken = time.monotonic()
    kept = Kept()
    # Read here: the threads below do not carry the set under way (guardrails.now). The lean set prints key files' names.
    hide = hide_secret_names if guardrails.older("shell").key_names() else str
    err: list[bytes] = []
    native: list[str] = []
    began: list[float] = []
    unhanded: list[bool] = []

    def hand() -> None:
        # One line, then stdin is closed: what the command reads from stdin ends there, as it did with no stdin.
        # Off this thread: a PowerShell still loading reads the line only once it is ready, and the loop below
        # must see a stop or the cap meanwhile. The pipe is gone when the loop has ended it first.
        process.boot.join()
        # A stop set before the command is handed over: the process gets an empty line and runs nothing.
        unhanded.append(stop is not None and stop.is_set())
        with contextlib.suppress(OSError):
            process.stdin.write((b"" if unhanded[0] else base64.b64encode(script.encode("utf-8"))) + b"\n")
        with contextlib.suppress(OSError):
            process.stdin.close()

    def drain() -> None:
        for raw in iter(process.stdout.readline, b""):
            line = _line(raw.rstrip(b"\r\n"))
            if not began and line == mark:
                began.append(time.monotonic())
                # The next PowerShell is made ready now, while this one runs, and not beside its start.
                warm()
                continue
            mine = line.startswith(native_mark)
            line = hide(line[len(native_mark):] if mine else line)
            if mine and sum(map(len, native)) < 200_000:
                native.append(line)
            kept.add(line)
            if progress is not None:
                progress["last"] = kept.last
                if "live" in progress:
                    progress["live"].add(line)

    def drain_err() -> None:
        for chunk in iter(lambda: process.stderr.read(4096), b""):
            if sum(map(len, err)) < 200_000:
                err.append(chunk)

    hander = threading.Thread(target=hand, daemon=True)
    hander.start()
    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    err_reader = threading.Thread(target=drain_err, daemon=True)
    err_reader.start()
    timed_out = unready = stopped = moved = False
    swept = taken
    while process.poll() is None:
        now = time.monotonic()
        if began and now - began[0] > limit_s and background is not None and not moved:
            limit_s, moved = background.move(), True
        if began and now - began[0] > limit_s:
            timed_out = True
        elif not began and now - taken > START_TIMEOUT_S:
            unready = True
        elif stop is not None and stop.is_set():
            stopped = True
        else:
            time.sleep(0.1)
            # What WMI started for it outside its job is ended as it is seen.
            if time.monotonic() - swept > 1:
                confine.strays()
                swept = time.monotonic()
            continue
        job.end()
        break
    process.wait()
    ended = time.monotonic()
    confine.strays()
    hander.join(5)
    reader.join(5)
    err_reader.join(5)
    job.close()
    # One that never ran its command (given up at the cap, stopped first, or gone on its own) left none waiting.
    if not began:
        warm()
    process.clean()
    # A pipe still held by a program it opened is left to that program.
    for stream, drained in ((process.stdout, reader), (process.stderr, err_reader)):
        if not drained.is_alive():
            stream.close()
    recycled, unbinned = ([line for line in Path(log).read_text(encoding="utf-8").splitlines() if line] for log in logs)
    for log in logs:
        os.unlink(log)
    said = b"".join(err)
    return {"code": process.returncode, "out": kept.text(), "err": hide(errors_of(said)), "failed": bool(errors_of(said, warnings=False)),
            "native": clipped("\n".join(line for line in native if line.strip())),
            "clipped": bool(kept.dropped), "timed_out": timed_out, "unready": unready,
            "stopped": stopped or any(unhanded), "seconds": round(max(ended - began[0], 0.0), 1) if began else 0.0,
            "recycled": recycled, "unbinned": unbinned, "moved": moved}


def listing(path: str, most: int = 2000) -> dict:
    """What a delete of `path` removes: {"files": n, "folders": n, "bytes": n, "names": [first few], "links": [...]},
    walking without following links (a link inside is named, not walked)."""
    files = folders = size = 0
    names: list[str] = []
    links: list[str] = []
    if os.path.islink(path) or not os.path.isdir(path):
        return {"files": 1, "folders": 0, "bytes": os.path.getsize(path) if os.path.isfile(path) else 0,
                "names": [os.path.basename(path)], "links": [path] if os.path.islink(path) else []}
    stack = [path]
    while stack and files + folders < most:
        try:
            entries = list(os.scandir(stack.pop()))
        except OSError:
            continue
        for entry in entries:
            if entry.is_symlink() or (entry.is_dir(follow_symlinks=False) and _junction(entry.path)):
                links.append(entry.path)
            elif entry.is_dir(follow_symlinks=False):
                folders += 1
                stack.append(entry.path)
            else:
                files += 1
                with contextlib.suppress(OSError):
                    size += entry.stat(follow_symlinks=False).st_size
                if len(names) < 12:
                    names.append(os.path.relpath(entry.path, os.path.dirname(path)))
    return {"files": files, "folders": folders, "bytes": size, "names": names, "links": links,
            "more": bool(stack)}


def _junction(path: str) -> bool:
    is_junction = getattr(os.path, "isjunction", None)
    if is_junction is not None:
        return is_junction(path)
    try:
        return bool(os.stat(path, follow_symlinks=False).st_file_attributes & 0x400)  # REPARSE_POINT
    except (OSError, AttributeError):
        return False


def destroy(paths: list[str], tier: str, online: bool, home: Path | None, stop: threading.Event | None = None,
            progress: dict | None = None) -> list[str]:
    """Deletes `paths` (full paths) for good under the limits of `tier` and `online`, as a command's own delete would
    run: what the command's token cannot reach stays (guards.py), where the app's own process would have deleted it.
    It runs from Windows' own folder, so it holds open nothing it deletes. `stop` ends it as it ends a command. The
    paths still there."""
    # The names go in as data, never as script text: a name may hold any quote PowerShell reads as one.
    listed = base64.b64encode("\n".join(os.path.abspath(p) for p in paths).encode("utf-8")).decode("ascii")
    with contextlib.suppress(confine.Unconfined):
        run(f"$__gone = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{listed}')) -split \"`n\"\n"
            f"{DESTROY}", _windows(), tier=tier, online=online, home=home, limit_s=DESTROY_LIMIT_S, stop=stop,
            progress=progress)
    return [p for p in paths if os.path.lexists(p)]
