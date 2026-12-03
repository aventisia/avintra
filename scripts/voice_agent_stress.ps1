<#
.SYNOPSIS
Runs the voice-agent stress test from PowerShell.

.DESCRIPTION
PowerShell entry point for voice_agent_stress.py. It resolves paths, validates
inputs, and forwards arguments to the Python runner. Python handles session
execution, LiveKit media, conversation validation, and report generation.

Example config (local-logs/voice-stress/voice-stress.json, gitignored):
{
  "base_url": "https://uat-avintra.aventisia.com",
  "agents": [{"agent_id": "<flowVersionId>", "name": "Support"}],
  "users": [{"email":"...","password":"..."}],
  "concurrency": 2,
  "ramp_up_seconds": 10,
  "test_duration_seconds": 60,
  "call_duration_seconds": 30,
  "conversation_turns": 2,
  "message_selection": "sequential",
  "conversation_messages": [{"text":"Hello","audio_file":"./audio/hello.wav"}],
  "audio_dir": "./audio"
}

Run:
  .\scripts\voice_agent_stress.ps1 -Config "C:\...\voice-stress.json"
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$Config,

    [ValidateRange(1, 2147483647)]
    [int]$Iterations,

    [ValidateRange(1, 2147483647)]
    [int]$Concurrency,

    [ValidateRange(1, 2147483647)]
    [int]$MaxConcurrency,

    [ValidateRange(0, [double]::MaxValue)]
    [double]$RampUpSeconds,

    [ValidateRange(1, [double]::MaxValue)]
    [double]$TestDurationSeconds,

    [ValidateRange(1, [double]::MaxValue)]
    [double]$CallDurationSeconds,

    [ValidateRange(1, 2147483647)]
    [int]$ConversationTurns,

    [ValidateSet("sequential", "random")]
    [string]$MessageSelection,

    [ValidateNotNullOrEmpty()]
    [string]$BaseUrl,

    [ValidateNotNullOrEmpty()]
    [string]$ReportDir,

    [ValidateNotNullOrEmpty()]
    [string]$PythonPath,

    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$startingDirectory = (Get-Location).Path

function Resolve-InputPath([string]$PathValue) {
    if ([System.IO.Path]::IsPathRooted($PathValue)) {
        return [System.IO.Path]::GetFullPath($PathValue)
    }
    return [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($startingDirectory, $PathValue))
}

$configPath = Resolve-InputPath $Config
if (-not (Test-Path -LiteralPath $configPath -PathType Leaf)) {
    throw "Config file was not found: $configPath"
}

if ($PSBoundParameters.ContainsKey("PythonPath")) {
    $pythonExecutable = Resolve-InputPath $PythonPath
} else {
    $pythonExecutable = Join-Path $repoRoot "apis/llmpipeline/venv/Scripts/python.exe"
}

if (-not (Test-Path -LiteralPath $pythonExecutable -PathType Leaf)) {
    throw "Python executable was not found: $pythonExecutable"
}

$pythonScript = Join-Path $PSScriptRoot "voice_agent_stress.py"
$pythonArguments = @($pythonScript, "--config", $configPath)

if ($PSBoundParameters.ContainsKey("Iterations")) { $pythonArguments += @("--iterations", $Iterations) }
if ($PSBoundParameters.ContainsKey("Concurrency")) { $pythonArguments += @("--concurrency", $Concurrency) }
if ($PSBoundParameters.ContainsKey("MaxConcurrency")) { $pythonArguments += @("--max-concurrency", $MaxConcurrency) }
if ($PSBoundParameters.ContainsKey("RampUpSeconds")) { $pythonArguments += @("--ramp-up-seconds", $RampUpSeconds) }
if ($PSBoundParameters.ContainsKey("TestDurationSeconds")) { $pythonArguments += @("--test-duration-seconds", $TestDurationSeconds) }
if ($PSBoundParameters.ContainsKey("CallDurationSeconds")) { $pythonArguments += @("--call-duration-seconds", $CallDurationSeconds) }
if ($PSBoundParameters.ContainsKey("ConversationTurns")) { $pythonArguments += @("--conversation-turns", $ConversationTurns) }
if ($PSBoundParameters.ContainsKey("MessageSelection")) { $pythonArguments += @("--message-selection", $MessageSelection) }
if ($PSBoundParameters.ContainsKey("BaseUrl")) { $pythonArguments += @("--base-url", $BaseUrl) }
if ($PSBoundParameters.ContainsKey("ReportDir")) { $pythonArguments += @("--report-dir", $ReportDir) }
if ($DryRun) { $pythonArguments += "--dry-run" }

Push-Location $repoRoot
try {
    & $pythonExecutable @pythonArguments
    $exitCode = $LASTEXITCODE
} finally {
    Pop-Location
}

exit $exitCode
