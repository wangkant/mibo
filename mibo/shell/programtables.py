"""What both readers of commands know of the programs both systems have: the tables programs.py sorts them by. A word that is
in none of them is taken for one that changes something."""
from __future__ import annotations

import re

# git's own options that take the next word.
GIT_VALUED = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env")
# Its commands that send something out, and those that reach another computer to change the files of the folder.
GIT_SENDS = {"push", "send-email", "send-pack", "request-pull", "svn", "p4", "daemon", "http-backend", "instaweb"}
GIT_BRINGS = {"pull", "checkout", "switch", "restore", "submodule", "rebase", "merge", "lfs", "subtree"}



def git_command(words: list[str]) -> tuple[list[str], list[str]]:
    """(git's own options, its command with what follows)."""
    at = 0
    while at < len(words) and words[at].startswith("-"):
        at += 2 if words[at] in GIT_VALUED else 1
    return words[:at], words[at:]


# How an interpreter's short options are read, bundled or not (perl -ne, python -Bc): those that give it code, a file loaded
# before its script, the module it runs, a value, and those that take only the rest of their own word.
CODE_LETTERS = {
    "python": {"code": "c", "module": "m", "value": "WX"}, "ipython": {"code": "c", "module": "m"},
    "perl": {"code": "eE", "value": "I", "joined": "mMiFx"}, "ruby": {"code": "e", "load": "r", "value": "ICE", "joined": "iFxKTW"},
    "node": {"code": "ep", "load": "r", "value": "C"}, "nodejs": {"code": "ep", "load": "r", "value": "C"},
    "ts-node": {"code": "ep", "load": "r", "value": "PO"}, "bun": {"code": "ep", "load": "r"}, "deno": {"value": "cL"},
    "php": {"code": "rBRE", "script": "fF", "value": "dczSt"}, "guile": {"code": "c", "load": "l", "value": "L"},
    "lua": {"code": "e", "value": "l"}, "luajit": {"code": "e", "value": "l"}, "julia": {"code": "eE", "load": "L", "value": "ptC"},
    "elixir": {"code": "e", "load": "r", "value": "S"}, "racket": {"code": "e", "load": "fru", "value": "l"},
    "jshell": {}, "sbcl": {}, "tclsh": {}, "wish": {}}
# java's options are words of their own.
JAVA_OPTIONS = {"-jar": "script", **dict.fromkeys(("-cp", "-classpath", "--class-path", "-p", "--module-path"), "load")}
CODE_LONG = ("--eval", "--print", "--command", "--execute", "--exec", "--expr", "-eval")
# Python's modules that run the code they are given on their input.
REPLS = ("code", "asyncio", "IPython", "ptpython", "bpython", "pdb", "runpy")
# deno's and bun's words before a script, and those that run the project's own.
RUN_WORDS = {"run": "", "eval": "code", "test": "project", "task": "project", "bench": "project"}
LOAD_LONG = ("--require", "--import", "--loader", "--experimental-loader", "--preload", "--load")
VALUE_LONG = ("--env-file", "--config", "--cwd", "--conditions", "--check-hash-based-pycs", "--project", "--tsconfig")

# The package managers both systems have.
MANAGERS = ("pip", "pip3", "pipx", "uv", "uvx", "poetry", "pdm", "conda", "mamba", "npm", "pnpm", "yarn", "bun", "npx", "pnpx", "bunx",
            "gem", "bundle", "cargo", "rustup", "go", "dotnet", "composer", "nvm", "luarocks", "cpan", "cpanm", "twine")
# A package manager's options before what it is to do that change nothing of what it does, and those that name the folder.
MANAGER_QUIET = {"-q", "-s", "-v", "-y", "--quiet", "--silent", "--verbose", "--yes", "--no-color", "--json", "--offline",
                 "--no-pager", "--no-cache-dir", "--disable-pip-version-check", "--isolated", "--accept-source-agreements"}
MANAGER_FOLDER = {"--prefix", "--cwd", "--dir", "-C", "--project", "--directory", "--working-dir", "--manifest-path"}
# What only tells, by the word in the place of a command, or by two; and by the options of those that have no such word.
MANAGER_TELLS = {
    "list", "ls", "ll", "la", "freeze", "show", "info", "inspect", "check", "policy", "outdated", "doctor", "why", "deps", "leaves",
    "audit", "query", "uses", "desc", "licenses", "contents", "which", "dependency", "diagnose", "validate", "status", "tree",
    "explain", "depends", "rdepends", "root", "prefix", "current", "metadata", "about", "features", "doc", "installed", "version",
    "--info", "--list-sdks", "--list-runtimes", "--prefix", "--cellar", "--caskroom", "--repository", "pkgid", "locate-project"}
MANAGER_TELLS_PAIRS = {
    *((what, word) for what in ("env", "tool", "python", "repo", "source", "sources", "bucket", "toolchain", "target", "component",
                                "cache", "services", "remote", "workspace", "workspaces", "global", "pin", "feature", "nuget",
                                "workload", "package", "reference")
      for word in ("list", "ls", "info", "dir", "status", "known", "path")), ("sources", "-l"), ("sources", "--list")}
# The managers told what to do by an option, with those that only tell.
MANAGER_TELLS_SHORT = {
    "dpkg": re.compile(r"-(?:l|L|s|S|p|I|c)$|--(?:list|listfiles|status|search|print-avail|info|contents|get-selections)$"),
    "rpm": re.compile(r"-q\w*$|--query$|-V\w*$"), "pacman": re.compile(r"-Q\w*$|-S[si]+$|-F\w*$|--query$"),
    "softwareupdate": re.compile(r"-l$|--list$"), "nix-env": re.compile(r"-q\w*$|--query$"),
    **dict.fromkeys(("xbps-install", "emerge", "installer", "msiexec", "appinstaller"), re.compile(r"--(?:version|help)$"))}
MANAGER_SEARCHES = {"search", "view", "find", "versions", "index", "ping", "whoami", "stars"}
# Those whose installs, updates and removals write into the project they work in.
PROJECTS = {"npm", "pnpm", "yarn", "bun", "cargo", "poetry", "pdm", "uv", "composer", "bundle", "dotnet", "go"}
# What builds, tests or starts the project there: its own code runs (cargo's "check" compiles it).
_PROJECT = ("run", "build", "test", "bench", "check", "watch", "exec")
MANAGER_BUILDS = {
    "cargo": (*_PROJECT, "b", "c", "r", "t", "clippy", "doc", "rustc", "miri"), "go": (*_PROJECT, "vet", "generate", "tool"),
    "dotnet": (*_PROJECT, "publish", "pack", "msbuild", "clean"), **dict.fromkeys(("poetry", "pdm", "uv"), ("run", "build", "test")),
    "gem": ("build",), "conda": ("run",), "mamba": ("run",), "bundle": ("exec",), "composer": ("run", "run-script", "exec", "test"),
    "rustup": ("run",), "nvm": ("run", "exec"), "npm": ("rebuild",), "pnpm": ("rebuild",), "flatpak": ("run",), "snap": ("run",),
    "nix": ("build",)}
# What changes what a registry holds for everyone, under the person's name, by one word or two; and of these the words that
# only look there with "ls" or "list" after them.
_REGISTRY = ("publish", "unpublish", "deprecate", "undeprecate", "dist-tag", "owner", "access")
# Signing in there, and what hangs on the account: its keys, its hooks, its groups. npm's own words; elsewhere most of them may
# be a script's name.
_ACCOUNT = ("login", "adduser", "add-user", "logout", "token", "hook", "star", "unstar", "profile", "org", "team")
MANAGER_SENDS = {"npm": _REGISTRY + _ACCOUNT, "pnpm": _REGISTRY + _ACCOUNT[:4], **dict.fromkeys(("yarn", "bun"), _REGISTRY),
                 **dict.fromkeys(("poetry", "pdm", "uv"), ("publish",)),
                 "cargo": ("publish", "yank", "owner"), "gem": ("push", "yank", "owner"), "luarocks": ("upload",),
                 "twine": ("upload", "register")}
MANAGER_SENDS_PAIRS = {("dotnet", "nuget", "push"), ("dotnet", "nuget", "delete"),
                       *(("yarn", "npm", word) for word in (*_REGISTRY, "login", "logout"))}
REGISTRY_LISTS = {"dist-tag", "owner", "access", "token", "hook", "profile", "org", "team"}
# What npm runs of a package.json as it publishes, beside the script of that name.
PUBLISH_RUNS = {"prepublishOnly", "prepack", "prepare", "postpack"}
# What fetches a package and runs its program at once, the tool alone or with the word after it.
PACKAGE_RUNS = {*((tool, "") for tool in ("npx", "pnpx", "bunx", "uvx")), ("npm", "exec"), ("npm", "x"), ("pnpm", "exec"),
                ("pnpm", "dlx"), ("yarn", "dlx"), ("yarn", "exec"), ("bun", "x"), ("pipx", "run"), ("gem", "exec"),
                *(("nix", word) for word in ("run", "shell", "develop"))}
NPM_LIKE = ("npm", "pnpm", "yarn", "bun")
# yarn's, pnpm's and bun's words that are not a package.json script's name.
NOT_SCRIPTS = {"add", "install", "i", "ci", "remove", "rm", "upgrade", "up", "update", "create", "global", "link", "unlink",
               "init", "publish", "config", "c", "set", "info", "list", "ls", "why", "outdated", "audit", "cache", "login",
               "logout", "version", "help", "import", "pack", "patch", "plugin", "dedupe", "store", "setup", "env", "view", "search"}
NOT_SCRIPTS_OF = {"pnpm": {"deploy", "fetch", "prune", "rebuild", "licenses", "self-update", "approve-builds"},
                  "bun": {"pm", "build", "repl", "x"}, "deno": {"uninstall", "check", "compile", "doc", "fmt", "lint", "lsp", "upgrade", "vendor"}}
# Its options by which a run of a script starts a program of theirs.
NPM_OPTIONS_CODE = re.compile(r"--(?:script-shell|node-options|shell-emulator|init-module|git|globalconfig|userconfig)(?:=|$)")
# A manager's settings that run a program in its later runs.
CONFIG_CODE = re.compile(
    r"^(?:script-shell|scriptshell|shell|shell-emulator|node-options|nodeoptions|node-gyp|git|editor|viewer|browser|init-module|"
    r"init\.module|userconfig|globalconfig|yarnpath|yarn-path|plugins|pnpmfile|global-pnpmfile|.*tokenhelper|goflags|cc|cxx|"
    r"gotoolchain|goroot|pkg_config|cgo_\w+|build\.rustc\w*|target\..*\.(?:runner|linker)|alias\..+)$", re.I)

# What runs containers and virtual machines.
CONTAINERS = ("docker", "podman", "nerdctl", "kubectl", "lima", "colima", "vagrant", "docker-compose", "podman-compose")
# nvidia-smi's options that only ask.
NVIDIA_TELLS = ("-q", "--query", "-L", "-l", "--list-gpus", "-i", "--id", "-d", "--display", "-h", "--help", "--format", "-x",
                "--xml-format", "--loop", "-lms", "--loop-ms", "--version", *(
                    f"--query-{what}" for what in ("gpu", "compute-apps", "accounted-apps", "retired-pages", "remapped-rows",
                                                   "supported-clocks")),
                *(f"--help-query-{what}" for what in ("gpu", "compute-apps")), "-B", "--list-blacklist-gpus", "--list-excluded-gpus")

# The short options of what reaches an address that take a value, so that the value is not taken for one: off Windows, and on it.
NET_VALUES = {"ping": "cisWtlIwQ", "ping6": "cisWtlIw", "traceroute": "mqfwpszgiN", "mtr": "cisa",
              "dig": "bfpqtcky", "nc": "pswqiTxX", "ncat": "pswix", "netcat": "pswqi", "whois": "hp", "host": "tWcR"}
NET_VALUES_WINDOWS = {"ping": "nlivrsjkwSc", "tracert": "hjwS", "pathping": "hipqwg", "nc": "pswqiTxX", "ncat": "pswix"}
# curl's and wget's options.
CURL_VALUES = ("-o", "-d", "-H", "-X", "-u", "-A", "-e", "-b", "-c", "-T", "-F", "-K", "-w", "-m", "-r", "-x", "-D",
               "-E", "-U", "-y", "-Y", "-z", "-C", "-Q", "-t", "-P")
WGET_VALUES = ("-O", "-o", "-a", "-P", "-i", "-t", "-T", "-w", "-U", "-e", "-l", "-A", "-R", "-D", "-I", "-X", "-B",
               "-Q")
FETCH_LONG = {"--output", "--data", "--data-binary", "--data-raw", "--data-urlencode", "--data-ascii", "--header",
              "--request", "--user", "--user-agent", "--referer", "--cookie", "--cookie-jar", "--upload-file",
              "--form", "--form-string", "--config", "--max-time", "--connect-timeout", "--retry", "--proxy",
              "--resolve", "--cacert", "--cert", "--key", "--dump-header", "--trace", "--trace-ascii",
              "--output-dir", "--json", "--variable", "--url", "--directory-prefix", "--post-data", "--post-file",
              "--method", "--body-data", "--body-file", "--input-file", "--output-document", "--output-file",
              "--append-output", "--level", "--tries", "--timeout", "--save-cookies", "--load-cookies", "--password",
              "--http-user", "--http-password", "--certificate", "--private-key", "--execute", "--accept",
              "--reject", "--limit-rate", "--wait", "--dir", "--out"}
FETCH_OUT = {"-o", "--output", "--output-document", "-c", "--cookie-jar", "-D", "--dump-header", "--trace",
             "--trace-ascii", "--save-cookies", "--output-file", "--append-output", "-a", "--out"}
FETCH_IN = {"-T", "--upload-file", "--post-file", "--body-file", "--config", "-K", "--cert", "-E", "--key",
            "--load-cookies", "-i", "--input-file", "--certificate", "--private-key", "--cacert"}
FETCH_SENDS = {"-d", "--data", "--data-binary", "--data-raw", "--data-urlencode", "--data-ascii", "-F", "--form",
               "--form-string", "--post-data", "--post-file", "--body-data", "--body-file", "--json", "-T",
               "--upload-file", "-H", "--header", "-u", "--user", "-b", "--cookie", "-e", "--referer", "-A",
               "--user-agent", "--password", "--http-user", "--http-password", "-U"}

# Programs that hold keys and sign-ins, whatever they are asked.
KEY_TOOLS = ("security", "secret-tool", "kwallet-query", "kwalletcli", "gnome-keyring-daemon", "pass", "gopass", "ssh-add",
             "ssh-keygen", "ssh-agent", "ssh-keyscan", "keyctl", "gpg", "gpg2", "gpg-agent", "op", "bw", "lpass", "keepassxc-cli",
             "dumpkeys")

# Environment variables that make a program run the code they name: a module to load first, an editor, a pager, a command;
# or have it read its settings elsewhere.
ENV_CODE = (r"NODE_OPTIONS|NODE_PATH|PYTHON(?:PATH|STARTUP|HOME|INSPECT|USERBASE)|PERL5OPT|PERL5LIB|PERLLIB|RUBYOPT|RUBYLIB|"
            r"GIT_(?!(?:AUTHOR|COMMITTER)_\w+$|TERMINAL_PROMPT$|LFS_SKIP_SMUDGE$|TRACE\w*$|PROGRESS\w*$)\w+|SSH_ASKPASS|EDITOR|VISUAL|"
            r"PAGER|MANPAGER|LESSOPEN|LESSCLOSE|BROWSER|XDG_CONFIG_HOME|JAVA_TOOL_OPTIONS|_JAVA_OPTIONS|JDK_JAVA_OPTIONS|CLASSPATH|"
            r"DOTNET_STARTUP_HOOKS|DOTNET_ADDITIONAL_DEPS|COR_PROFILER\w*|COR_ENABLE_PROFILING|CORECLR_PROFILER\w*|"
            r"CORECLR_ENABLE_PROFILING|(?:npm_config|NPM_CONFIG|PIP|GEM|BUNDLE)_\w+")
