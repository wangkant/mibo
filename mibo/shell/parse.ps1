# Reads PowerShell commands for Mibo with PowerShell's own parser and parameter binder. It is started as one command line,
# which Windows keeps under 32,768 characters, so read.Parser leaves out the comments and the indentation.
# One request a line on stdin: {"b64": <UTF-8 command, base64>, "cwd": <folder>, "env": <the command's environment,
# when it is not the one this parser has>}; one JSON answer a line.
# It only parses, binds and looks commands up; it never runs what it reads.
function Set-Own {
  # Looking a name up can import the module that has it and run its code: only Windows' own module folders. PowerShell's own
  # comes first: with no cache of them, every module before the one looked for is read, for half a minute where there are many.
  $env:PSModulePath = "$PSHOME\Modules;$env:ProgramFiles\WindowsPowerShell\Modules"
}
Set-Own
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
$utf8 = New-Object System.Text.UTF8Encoding $false
[Console]::OutputEncoding = $utf8
[Console]::InputEncoding = $utf8
$Binder = [System.Management.Automation.Language.StaticParameterBinder]
# Where it was started: gone back to after each request, so no folder of the person's is held open.
$Start = (Get-Location).Path
# Variables whose value is the same here as in the command's own PowerShell.
$Known = @('HOME', 'PWD', 'PSHOME', 'PROFILE', 'true', 'false', 'null')

function Test-Simple($name) {
  return ($Known -contains $name) -or $name -like 'env:*'
}

function Get-El($e) {
  if ($null -eq $e) { return $null }
  $type = $e.GetType().Name
  if ($type -eq 'StringConstantExpressionAst') { return @{ k = 's'; v = $e.Value } }
  if ($type -eq 'ExpandableStringExpressionAst') {
    $simple = $true
    foreach ($n in $e.NestedExpressions) {
      if (-not ($n.GetType().Name -eq 'VariableExpressionAst' -and (Test-Simple $n.VariablePath.UserPath))) { $simple = $false }
    }
    # `uses`: the variables written in, as they are before the command runs; the sorter knows which of them the
    # command itself changes (shell/paths.py).
    if ($simple) { return @{ k = 's'; v = $ExecutionContext.InvokeCommand.ExpandString($e.Value); x = 1; uses = @($e.NestedExpressions | ForEach-Object { $_.VariablePath.UserPath }) } }
    return @{ k = 'o'; t = $e.Extent.Text; e = (Get-Pieces $e) }
  }
  if ($type -eq 'ConstantExpressionAst') { return @{ k = 'n'; v = "$($e.Value)" } }
  if ($type -eq 'VariableExpressionAst') {
    $name = $e.VariablePath.UserPath
    if (Test-Simple $name) {
      $value = if ($name -like 'env:*') { [Environment]::GetEnvironmentVariable($name.Substring(4)) } else { Get-Variable -Name $name -ValueOnly -ErrorAction SilentlyContinue }
      return @{ k = 's'; v = "$value"; x = 1; var = $name }
    }
    return @{ k = 'v'; v = $name; sp = [bool]$e.Splatted }
  }
  if ($type -eq 'ArrayLiteralAst') { return @{ k = 'a'; items = @($e.Elements | ForEach-Object { Get-El $_ }) } }
  if ($type -eq 'CommandParameterAst') { return @{ k = 'p'; v = $e.ParameterName; given = (Get-El $e.Argument) } }
  if ($type -eq 'ParenExpressionAst' -and ($bare = Get-Only $e.Pipeline)) { return Get-El $bare }
  $told = Get-Told $e
  if ($told) { return $told }
  return @{ k = 'o'; t = $e.Extent.Text; type = $type; e = (Get-Made $e) }
}

function Get-Kind($e) { if ($e) { return $e.GetType().Name -replace 'Ast$' } }

# The one expression a statement is.
function Get-Only($e) {
  if ((Get-Kind $e) -eq 'Pipeline' -and $e.PipelineElements.Count -eq 1) { $e = $e.PipelineElements[0] }
  if ((Get-Kind $e) -eq 'CommandExpression') { return $e.Expression }
}

# What a variable is given: one expression, or what the pipeline that starts at `line` hands on.
function Get-Right($e) {
  if ($only = Get-Only $e) { return Get-El $only }
  return @{ k = 'o'; t = $e.Extent.Text; line = $e.Extent.StartOffset; e = (Get-Made $e) }
}

# A place Windows or PowerShell tells by a name written out: a folder of theirs or the system's, a profile, a variable.
function Get-Told($e) {
  $on = $e.Expression; $name = "$($e.Member.Value)"
  if ((Get-Kind $e) -eq 'MemberExpression' -and "$($on.VariablePath.UserPath)" -eq 'PROFILE' -and $name -match '^(Current|All)Users?\w*Hosts?$') {
    return @{ k = 's'; v = "$($PROFILE.$name)"; x = 1; uses = @('PROFILE') }
  }
  if ("$($on.TypeName.FullName)" -notmatch '^(System\.)?Environment$' -or @($e.Arguments).Count -ne 1) { return }
  $given = $e.Arguments[0]
  $said = if ((Get-Kind $given) -like '*ConstantExpression') { "$($given.Value)" } elseif ("$($given.Expression.TypeName.FullName)" -match 'Environment\+SpecialFolder$') { "$($given.Member.Value)" }
  if (-not $said) { return }
  if ($name -eq 'GetEnvironmentVariable') { return @{ k = 's'; v = "$([Environment]::GetEnvironmentVariable($said))"; x = 1; var = "env:$said" } }
  $folder = $said -as [Environment+SpecialFolder]
  if ($name -eq 'GetFolderPath' -and $null -ne $folder -and ($place = [Environment]::GetFolderPath($folder))) { return @{ k = 's'; v = $place } }
}

# What a string between double quotes, or a bare word, is written of: its text and what stands in it, in turn.
function Get-Pieces($e) {
  $text = $e.Extent.Text
  $at = @{ DoubleQuoted = 1; BareWord = 0 }["$($e.StringConstantType)"]
  if ($null -eq $at -or $text.Contains('`') -or $text.Trim('"').Contains('""')) { return }
  $end = $text.Length - $at; $kids = @()
  foreach ($n in $e.NestedExpressions) {
    $from = $n.Extent.StartOffset - $e.Extent.StartOffset
    $kids += @{ k = 's'; v = $text.Substring($at, $from - $at) }, (Get-El $n)
    $at = $from + $n.Extent.Text.Length
  }
  return @{ op = 'String'; args = @($kids) + @{ k = 's'; v = $text.Substring($at, $end - $at) } }
}

# What an expression worked out as it runs is made of, for the sorter to tell where it leads (shell/paths.py).
function Get-Made($e) {
  $kind = Get-Kind $e
  $m = @{ op = $kind }
  if ($kind -like '*MemberExpression') {
    $m.name = "$($e.Member.Value)"; $m.type = "$($e.Expression.TypeName.FullName)"
    if (-not $m.type) { $m.on = Get-El $e.Expression }
    $m.args = @($e.Arguments | Where-Object { $_ } | ForEach-Object { Get-El $_ })
  } elseif ($kind -eq 'BinaryExpression') { $m.name = "$($e.Operator)"; $m.args = @((Get-El $e.Left), (Get-El $e.Right))
  } elseif ($kind -in 'ConvertExpression', 'UnaryExpression') { $m.args = @(Get-El $e.Child)
  } elseif ($kind -eq 'IndexExpression') { $m.args = @((Get-El $e.Target), (Get-El $e.Index))
  } elseif ($kind -eq 'CommandExpression') { $m.args = @(Get-El $e.Expression)
  } elseif ($kind -in 'SubExpression', 'ArrayExpression') { if ($e.SubExpression.Statements.Count -eq 1) { return Get-Made $e.SubExpression.Statements[0] }
  } elseif ($kind -eq 'ParenExpression') { return Get-Made $e.Pipeline
  } elseif ($kind -eq 'Pipeline') { if ($e.PipelineElements.Count -eq 1) { return Get-Made $e.PipelineElements[0] }
  } elseif ($kind -eq 'Command') {
    $m.name = "$((Get-Resolved $e.GetCommandName()).n)"; $m.bound = @{}
    try {
      $b = $Binder::BindCommand($e, $true)
      foreach ($key in $b.BoundParameters.Keys) { $m.bound[$key] = Get-El $b.BoundParameters[$key].Value }
      if ($b.BindingExceptions.Count) { $m.name = '' }
    } catch { $m.name = '' }
  }
  return $m
}

# The pipeline whose items $_ is, where something stands in a block one of its later stages runs for each.
function Get-Over($n) {
  for ($up = $n.Parent; $up; $up = $up.Parent) {
    $by = $up.Parent
    if ((Get-Kind $up) -eq 'ScriptBlockExpression' -and (Get-Kind $by.Parent) -eq 'Pipeline' -and $by.Parent.PipelineElements.IndexOf($by) -gt 0) { return $by.Parent.Extent.StartOffset }
  }
}

function Get-Resolved($name) {
  if (-not $name) { return $null }
  try { $ci = $ExecutionContext.InvokeCommand.GetCommand($name, 'All') } catch { $ci = $null }
  $hops = 0
  while ($ci -and "$($ci.CommandType)" -eq 'Alias' -and $hops -lt 8) { $ci = $ci.ResolvedCommand; $hops++ }
  if (-not $ci) { return $null }
  $path = ''
  if ("$($ci.CommandType)" -in @('Application', 'ExternalScript')) { $path = $ci.Path }
  return @{ ct = "$($ci.CommandType)"; n = $ci.Name; m = "$($ci.ModuleName)"; path = $path }
}

function Read-Source($src, $cwd) {
  $tokens = $null; $errors = $null
  $ast = [System.Management.Automation.Language.Parser]::ParseInput($src, [ref]$tokens, [ref]$errors)
  $nodes = New-Object System.Collections.ArrayList
  $vars = @{}
  if ($cwd -and (Test-Path -LiteralPath $cwd)) { Set-Location -LiteralPath $cwd }
  foreach ($n in $ast.FindAll({ $true }, $true)) {
    $type = $n.GetType().Name
    $off = $n.Extent.StartOffset
    if ($type -eq 'CommandAst') {
      $name = $n.GetCommandName()
      $bound = @{}
      $unbound = @()
      try {
        $b = $Binder::BindCommand($n, $true)
        foreach ($key in $b.BoundParameters.Keys) {
          $bp = $b.BoundParameters[$key]
          $bound[$key] = @{ el = (Get-El $bp.Value); cv = "$($bp.ConstantValue)" }
        }
        $unbound = @($b.BindingExceptions.Keys)
      } catch { $unbound = @('?') }
      $redirs = @($n.Redirections | Where-Object { $_.GetType().Name -eq 'FileRedirectionAst' } | ForEach-Object {
        @{ append = [bool]$_.Append; file = (Get-El $_.Location) } })
      $pipe = $n.Parent
      $index = if ($pipe.GetType().Name -eq 'PipelineAst') { $pipe.PipelineElements.IndexOf($n) } else { 0 }
      $inside = $false
      $up = $n.Parent
      while ($up) { if ($up.GetType().Name -eq 'ScriptBlockExpressionAst') { $inside = $true; break }; $up = $up.Parent }
      [void]$nodes.Add(@{ type = 'cmd'; off = $off; name = $name; op = "$($n.InvocationOperator)";
        first = (Get-El $n.CommandElements[0]); res = (Get-Resolved $name); bound = $bound; unbound = $unbound;
        args = @($n.CommandElements | Select-Object -Skip 1 | ForEach-Object { Get-El $_ });
        redirs = $redirs; pipe = $pipe.Extent.StartOffset; index = $index; inblock = $inside; over = "$(Get-Over $n)"; text = $n.Extent.Text })
    } elseif ($type -eq 'CommandExpressionAst') {
      $redirs = @($n.Redirections | Where-Object { $_.GetType().Name -eq 'FileRedirectionAst' } | ForEach-Object {
        @{ append = [bool]$_.Append; file = (Get-El $_.Location) } })
      # What it hands down a pipeline, to a program that may read it as code.
      if ($redirs.Count -or $n.Parent.PipelineElements.Count -gt 1) { [void]$nodes.Add(@{ type = 'expr'; off = $off; redirs = $redirs; over = "$(Get-Over $n)"; pipe = $n.Parent.Extent.StartOffset; el = (Get-El $n.Expression) }) }
    } elseif ($type -eq 'InvokeMemberExpressionAst') {
      $member = if ($n.Member.GetType().Name -eq 'StringConstantExpressionAst') { $n.Member.Value } else { '' }
      $on = if ($n.Expression.GetType().Name -eq 'TypeExpressionAst') { $n.Expression.TypeName.FullName } else { '' }
      # What it is called on: the kind of expression, and the member, variable or type that made it.
      $recv = $n.Expression
      while ((Get-Kind $recv) -eq 'ParenExpression' -and ($bare = Get-Only $recv.Pipeline)) { $recv = $bare }
      $rname = ''
      if ($recv.GetType().Name -in @('MemberExpressionAst', 'InvokeMemberExpressionAst') -and $recv.Member.GetType().Name -eq 'StringConstantExpressionAst') { $rname = $recv.Member.Value }
      elseif ($recv.GetType().Name -eq 'VariableExpressionAst') { $rname = $recv.VariablePath.UserPath }
      elseif ($recv.GetType().Name -eq 'ConvertExpressionAst') { $rname = $recv.Type.TypeName.FullName }
      [void]$nodes.Add(@{ type = 'method'; off = $off; member = $member; static = [bool]$n.Static; on = $on; text = $n.Extent.Text;
        recv = $recv.GetType().Name; rname = $rname; args = @($n.Arguments | Select-Object -First 4 | ForEach-Object { Get-El $_ }); nargs = @($n.Arguments).Count })
    } elseif ($type -in @('TypeExpressionAst', 'TypeConstraintAst')) {
      [void]$nodes.Add(@{ type = 'type'; off = $off; name = $n.TypeName.FullName })
    } elseif ($type -eq 'AssignmentStatementAst') {
      $left = $n.Left
      while ($left.GetType().Name -in @('ConvertExpressionAst', 'AttributedExpressionAst')) { $left = $left.Child }
      $lname = if ($left.GetType().Name -eq 'VariableExpressionAst') { $left.VariablePath.UserPath } else { '' }
      [void]$nodes.Add(@{ type = 'assign'; off = $off; var = $lname; left = $n.Left.Extent.Text; op = "$($n.Operator)"; right = (Get-Right $n.Right); ltype = $left.GetType().Name })
    } elseif ($type -eq 'UnaryExpressionAst' -and "$($n.TokenKind)" -match 'PlusPlus|MinusMinus') {
      [void]$nodes.Add(@{ type = 'count'; off = $off; var = "$($n.Child.VariablePath.UserPath)" })
    } elseif ($type -eq 'VariableExpressionAst') {
      $vars[$n.VariablePath.UserPath] = 1
    } elseif ($type -eq 'FunctionDefinitionAst') {
      [void]$nodes.Add(@{ type = 'func'; off = $off; name = $n.Name })
    } elseif ($type -in @('UsingStatementAst', 'DynamicKeywordStatementAst', 'TypeDefinitionAst', 'DataStatementAst', 'TrapStatementAst')) {
      [void]$nodes.Add(@{ type = 'other'; off = $off; what = $type; text = $n.Extent.Text })
    } elseif ($type -eq 'ForEachStatementAst') {
      [void]$nodes.Add(@{ type = 'foreach'; off = $off; var = $n.Variable.VariablePath.UserPath; right = (Get-Right $n.Condition) })
    }
  }
  return @{ errors = @($errors | ForEach-Object { $_.Message }); nodes = $nodes; vars = @($vars.Keys) }
}

while ($true) {
  $line = [Console]::In.ReadLine()
  if ($null -eq $line) { break }
  try {
    $req = $line | ConvertFrom-Json
    if ($req.env) {
      # Windows gives every process its own Program Files variables, whatever it was started with.
      foreach ($p in $req.env.PSObject.Properties) {
        if ($p.Name -notmatch '^(Common)?Program(Files|W6432)') { [Environment]::SetEnvironmentVariable($p.Name, $p.Value) }
      }
      Set-Own
      $own = if ($env:HOMEDRIVE -and $env:HOMEPATH) { "$env:HOMEDRIVE$env:HOMEPATH" } else { $env:USERPROFILE }
      Set-Variable -Name HOME -Value $own -Force -Scope Global
    }
    $src = $utf8.GetString([Convert]::FromBase64String($req.b64))
    $out = Read-Source $src $req.cwd
  } catch {
    $out = @{ fatal = "$_" }
  }
  Set-Location -LiteralPath $Start
  [Console]::Out.WriteLine(($out | ConvertTo-Json -Depth 60 -Compress))
  [Console]::Out.Flush()
}
