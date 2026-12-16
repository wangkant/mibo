"""Running a command that was read and allowed.

Every command runs in a Windows PowerShell of its own with no profile, not
elevated, in a granted folder, with an environment rebuilt from a short list
(none of the app's keys and tokens), a time limit, and its whole process tree
in a job object that is ended on stop or time out. Output is capped. Windows'
own limits hold it too, by the tier its reading gave it and whether it was
read as using the network (confine.py): a restricted token that cannot reach
the app's home or the places guards.py closes, low integrity for a command
that only reads, and a job it cannot leave; the guards are checked before it
starts, and what WMI starts for it outside the job is ended while it runs. A
command whose limits cannot be set up is not run.

That PowerShell is started ahead and waits with the preamble loaded (`Spare`),
one for each token a command runs under (`Spare.KINDS`), as terminals and agents keep a warm
shell: the command is piped in when it comes and another one is started to
wait for the next. A command so begins at once instead of after PowerShell's
own start, and since each still has its own process, nothing one command
leaves (variables, location, environment, loaded types) reaches the next, and
what it started ends with it unless it opened a program.

Remove-Item, by any of its aliases, is a function of the preamble's that moves
what it is given to the Recycle Bin and says each path it moved, so a delete
by command can be taken back as one by delete_files can.
"""
from __future__ import annotations

import base64
import collections
import contextlib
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
from pathlib import Path

from mibo import guards as guardrails
from mibo.shell import confine, guards, scratch
from mibo.shell.grants import SECRET_NAMES, SECRET_STARTS, SECRET_SUFFIXES


def _windows() -> str:
    """Windows' own folder, as the computer names it."""
    return os.environ.get("SYSTEMROOT") or r"C:\Windows"


POWERSHELL = os.path.join(_windows(), r"System32\WindowsPowerShell\v1.0\powershell.exe")
# Seconds a command may run, unless the tool asks for less.
TIME_LIMIT_S = 60
# The full set's longest (guards/local.py holds each set's).
TIME_MAX_S = 300
# How long a PowerShell just started may take before its first answer (a command's own first line, the parser's
# first parse): it loads PowerShell and compiles its types first, and on a busy computer that alone has taken
# more than read.READ_TIMEOUT_S. Not part of a command's own time (TIME_LIMIT_S), which is counted from the
# command's first line, as subprocess.run counts its timeout once the child is started (CPython, subprocess.py:
# Popen, then communicate(input, timeout=timeout)). [own choice: 90, the cap the parser's start already had]
START_TIMEOUT_S = 90
# Characters of output kept: the head and the tail of what is longer, cut between lines; of error text.
OUTPUT_HEAD = 9000
OUTPUT_TAIL = 3000
ERRORS_KEPT = 2500
# The only variables a command's PowerShell gets from this process.
ENV_KEPT = ("SystemRoot", "windir", "SystemDrive", "ComSpec", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE",
            "HOMEPATH", "USERNAME", "USERDOMAIN", "COMPUTERNAME", "APPDATA", "LOCALAPPDATA", "PUBLIC", "ProgramData",
            "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "CommonProgramFiles", "CommonProgramFiles(x86)",
            "CommonProgramW6432", "OS", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OneDrive")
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
            # Modules load only from Windows' own folders, never from one a command could have written to.
            "$env:PSModulePath = \"$env:ProgramFiles\\WindowsPowerShell\\Modules;$PSHOME\\Modules\"\n")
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
        [string]$Filter, [string[]]$Include, [string[]]$Exclude, [switch]$Recurse, [switch]$Force)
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
CLIXML_ERROR = re.compile(r'<S S="(?:Error|warning)">(.*?)</S>', re.DOTALL)
# A path or a file name whose last part is a key file's, as grants.Places.blocked tells one. In a command's output it
# becomes HIDDEN, so no route names a file list_files hides. A name that is also a plain word (credentials, cookies,
# login data) counts only as a path's last part, or alone at the end of a listing's row, so prose keeps it.
_PART = r"[^\s\\/\"'<>|*?]"
_END = r"(?=$|[\s\"'<>|,;:)\]])"
_WORDS = "(?:" + "|".join(re.escape(n) for n in SECRET_NAMES if not re.search(r"[._]", n)) + ")"
_KEY = (rf"(?:{'|'.join(re.escape(n) for n in SECRET_NAMES if re.search(r'[._]', n))}"
        rf"|(?:{'|'.join(map(re.escape, SECRET_STARTS))}){_PART}*|{_PART}*(?:{'|'.join(map(re.escape, SECRET_SUFFIXES))}))")
SECRET_PATH = re.compile(rf"(?<![^\s\"'(\[<>|=,;])(?:{_PART}*[\\/])*{_KEY}{_END}|(?:{_PART}*[\\/])+{_WORDS}{_END}"
                         rf"|(?:^|(?<=\d))(?P<lead>[ \t]*){_WORDS}[ \t]*$", re.IGNORECASE | re.MULTILINE)
HIDDEN = "[hidden: key file]"


def hide_secret_names(text: str) -> str:
    """`text` with every key file's name or path as HIDDEN."""
    return SECRET_PATH.sub(lambda m: (m.group("lead") or "") + HIDDEN, text)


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
    import ctypes  # noqa: PLC0415 platform
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


class Spare:
    """The PowerShells waiting for the next command, one under each token a command may run under (`KINDS`), each in
    its job from its first instruction. The two most commands use wait from the start; the others are started
    when first needed and then kept waiting too."""

    # (tier, read as using the network) of each token: confine.sids gives what it carries.
    KINDS: typing.ClassVar[dict] = {"read": ("read", False), "scratch": ("scratch", False), "change": ("change", False),
                                    "online": ("change", True), "install": ("install", True),
                                    "program": ("program", True)}

    def __init__(self):
        self.lock = threading.Lock()
        self.waiting: dict[str, tuple[confine.Process, confine.Job]] = {}

    @staticmethod
    def kind(tier: str, online: bool) -> str:
        if tier in ("read", "scratch", "install", "program"):
            return tier
        return "online" if online else "change"

    @classmethod
    def _start(cls, kind: str) -> tuple[confine.Process, confine.Job]:
        encoded = base64.b64encode(BOOT.encode("utf-16-le")).decode("ascii")
        tier, online = cls.KINDS[kind]
        # It waits in Windows' own folder, so it holds no granted folder open.
        env = scratch.offline(environment()) if tier == "scratch" else environment()
        try:
            process, job = confine.start(subprocess.list2cmdline(
                [POWERSHELL, "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]),
                _windows(), env, tier, online=online)
        except confine.Unconfined:
            raise
        except OSError as e:
            raise confine.Unconfined(e.errno, str(e)) from e

        def boot() -> None:
            # The pipe holds less than the line, so the write ends only once the PowerShell reads: off this thread,
            # and done before a command's own line is written (`run` waits for it).
            with contextlib.suppress(OSError):
                process.stdin.write(base64.b64encode((PREAMBLE + BIN + WAIT).encode("utf-8")) + b"\n")
                process.stdin.flush()

        process.boot = threading.Thread(target=boot, daemon=True)
        process.boot.start()
        return process, job

    def warm(self, kinds: tuple = ("read", "change")) -> None:
        """One is waiting under each of `kinds` (the two usual tokens) from now on, started if none is; one that
        cannot be started is tried again when a command needs it."""
        with self.lock:
            for kind in kinds:
                if kind not in self.waiting or self.waiting[kind][0].poll() is not None:
                    with contextlib.suppress(confine.Unconfined):
                        self.waiting[kind] = self._start(kind)

    def take(self, tier: str, online: bool = False) -> tuple[confine.Process, confine.Job]:
        """The one waiting under the token of `tier` and `online`, or a new one when none is. The one to wait in
        its place is started by `run` once this one runs its command (`warm`): started here, the two would load
        PowerShell at the same time and the command would wait for both. Unconfined when none can be."""
        kind = self.kind(tier, online)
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


class _Kept:
    """Output kept to a bound as it comes: the first lines, a rolling tail, and a count of the lines between."""

    def __init__(self):
        self.head: list[str] = []
        self.tail: collections.deque = collections.deque()
        self.head_chars = self.tail_chars = self.dropped = 0
        self.last = ""

    def add(self, line: str) -> None:
        line = line[:4000]
        if line.strip():
            self.last = line.strip()
        if self.head_chars + len(line) < OUTPUT_HEAD and not self.tail:
            self.head.append(line)
            self.head_chars += len(line) + 1
            return
        self.tail.append(line)
        self.tail_chars += len(line) + 1
        while self.tail_chars > OUTPUT_TAIL and len(self.tail) > 1:
            self.tail_chars -= len(self.tail.popleft()) + 1
            self.dropped += 1

    def text(self) -> str:
        cut = [f"[... {self.dropped} lines left out ...]"] if self.dropped else []
        return "\n".join(self.head + cut + list(self.tail)).strip("\n")


# The lines of a running command the page can still ask for (the code view's live output), and of each line the
# characters [own choice].
LIVE_LINES = 400
LIVE_CHARS = 1000


class Live:
    """A running command's output for the page, as it comes: the last LIVE_LINES lines, each numbered from 1 by its
    place in all the command printed, read from another thread while the command writes."""

    def __init__(self):
        self.lines: collections.deque = collections.deque(maxlen=LIVE_LINES)
        self.count = 0
        self.lock = threading.Lock()

    def add(self, line: str) -> None:
        with self.lock:
            self.lines.append(line[:LIVE_CHARS])
            self.count += 1

    def since(self, after: int) -> tuple[int, list[str]]:
        """(the number of the last line printed, the kept lines numbered above `after`)."""
        with self.lock:
            fresh = min(max(self.count - after, 0), len(self.lines))
            return self.count, list(self.lines)[len(self.lines) - fresh:]


def _quoted(text: str) -> str:
    """`text` as a single-quoted PowerShell string: each character PowerShell reads as a single quote is doubled, as
    its own CodeGeneration.EscapeSingleQuotedStringContent does (a folder's name may hold a curly one)."""
    return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", text) + "'"


def errors_of(raw: bytes) -> str:
    """The error and warning text in what Windows PowerShell wrote to stderr (CLIXML), as plain lines."""
    text = "\n".join(_line(line) for line in raw.splitlines())
    own, _, xml = text.partition("#< CLIXML")
    plain = own + "".join(html.unescape(re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m.group(1), 16)), part))
                          for part in CLIXML_ERROR.findall(xml))
    return _clipped("\n".join(line.rstrip() for line in plain.replace("\r\n", "\n").split("\n") if line.strip()))


def _clipped(plain: str) -> str:
    return plain if len(plain) <= ERRORS_KEPT else plain[:ERRORS_KEPT] + f"\n[... {len(plain) - ERRORS_KEPT} characters left out ...]"


def run(command: str, cwd: str, *, tier: str, online: bool = False, home: Path | None = None,
        limit_s: float = TIME_LIMIT_S, stop: threading.Event | None = None, progress: dict | None = None,
        scratch_folder: str = "") -> dict:
    """Runs `command` in `cwd` under the limits of `tier` (confine.TIERS, as acts.tier read it) and of `online` (read
    as using the network), with the app's `home` and the guarded places (guards.py) denied to it: {"code", "out",
    "err", "native", "clipped", "timed_out", "unready", "stopped", "seconds", "recycled", "unbinned"}. `limit_s` and
    `seconds` are the command's own time, from the first line of its script: the time its PowerShell takes to be
    ready is not in them and has its own cap (START_TIMEOUT_S), past which nothing of the command has run and
    `unready` says so. `stop` set from another thread ends the whole tree at once, ready or not; `progress` gets
    the last line printed as it runs, and its `live` (Live) each line; `native` holds what a program wrote to its stderr, which is in `out` too; `recycled` lists what Remove-Item moved to the Recycle Bin, `unbinned` what
    it was given that Windows would not move there and left as it was. A command of the scratch tier is given its
    `scratch_folder`, where its Remove-Item deletes for good. confine.Unconfined, with nothing run, when the limits
    cannot be set."""
    if home is not None:
        guards.keeper(home).ready()
    process, job = SPARE.take(tier, online)
    logs = []
    for prefix in ("mibo-bin-", "mibo-nobin-"):
        # Where a command at low integrity may write them too.
        handle, log = tempfile.mkstemp(prefix=prefix, suffix=".txt",
                                       dir=confine.low_folder() if tier in confine.LOW_TIERS else None)
        os.close(handle)
        logs.append(log)
    bin_log, nobin_log = logs
    quoted = _quoted(cwd)
    # The script's first line is a mark of this run's own, which the reader takes out: the command's time starts
    # there. Then it moves into `cwd`, and runs nothing anywhere else when that is gone.
    mark = "mibo-begun-" + secrets.token_hex(8)
    native_mark = "mibo-native-" + secrets.token_hex(8)
    script = (f"$__out.WriteLine('{mark}')\n$__bin = {_quoted(bin_log)}\n$__nobin = {_quoted(nobin_log)}\n"
              f"$__scratch = {_quoted(scratch_folder.rstrip(chr(92)) if tier == 'scratch' else '')}\n"
              f"try {{ Set-Location -LiteralPath {quoted} -ErrorAction Stop }} catch {{ $__err.WriteLine($_); exit 1 }}\n"
              f"[Environment]::CurrentDirectory = {quoted}\n" + WRAP.format(command=command, native=native_mark))
    taken = time.monotonic()
    kind = SPARE.kind(tier, online)
    kept = _Kept()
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
                SPARE.warm((kind,))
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
    timed_out = unready = stopped = False
    swept = taken
    while process.poll() is None:
        now = time.monotonic()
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
        SPARE.warm((kind,))
    process.clean()
    # A pipe still held by a program it opened is left to that program.
    for stream, drained in ((process.stdout, reader), (process.stderr, err_reader)):
        if not drained.is_alive():
            stream.close()
    recycled, unbinned = ([line for line in Path(log).read_text(encoding="utf-8").splitlines() if line] for log in logs)
    for log in logs:
        os.unlink(log)
    return {"code": process.returncode, "out": kept.text(), "err": hide(errors_of(b"".join(err))),
            "native": _clipped("\n".join(line for line in native if line.strip())),
            "clipped": bool(kept.dropped), "timed_out": timed_out, "unready": unready,
            "stopped": stopped or any(unhanded), "seconds": round(max(ended - began[0], 0.0), 1) if began else 0.0,
            "recycled": recycled, "unbinned": unbinned}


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
