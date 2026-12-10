[CmdletBinding()]
param(
    [ValidateSet('Live', 'Prove', 'BrokenProof', 'Serve')][string]$Mode = 'Live',
    [string]$OpenAIModel = 'gpt-6-luna',
    [string]$CredentialsFile = 'C:\Users\mreca\Desktop\shared\api keys.md',
    [int]$Port = 8771
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = (Get-Command python).Source }

if ($Mode -eq 'Prove') {
    & $python -m englishscript (Join-Path $PSScriptRoot 'bouncer.english') --prove
    exit $LASTEXITCODE
}
if ($Mode -eq 'BrokenProof') {
    & $python -m englishscript (Join-Path $PSScriptRoot 'broken_policy.english') --prove
    exit $LASTEXITCODE
}
if ($Mode -eq 'Serve') {
    & $python (Join-Path $PSScriptRoot 'serve.py') --port $Port --openai-model $OpenAIModel --keys-file $CredentialsFile
    exit $LASTEXITCODE
}

$previousPythonPath = $env:PYTHONPATH
$savedKeys = @{}
try {
    $env:PYTHONPATH = $root
    if ($CredentialsFile -and (Test-Path -LiteralPath $CredentialsFile)) {
        $names = @{
            DF_JEV_API_KEY   = 'TYPESAFE_API_KEY'
            JEV_API_KEY      = 'TYPESAFE_API_KEY'
            TYPESAFE_API_KEY = 'TYPESAFE_API_KEY'
            OPENAI_API_KEY   = 'OPENAI_API_KEY'
        }
        foreach ($line in [IO.File]::ReadLines($CredentialsFile)) {
            if ($line -match '^\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.*?)\s*$' -and $names.ContainsKey($Matches[1])) {
                $target = $names[$Matches[1]]
                if (-not [Environment]::GetEnvironmentVariable($target)) {
                    $savedKeys[$target] = $null
                    [Environment]::SetEnvironmentVariable($target, $Matches[2].Trim('"', "'", [char]96))
                }
            }
        }
    }
    & $python -m englishscript (Join-Path $PSScriptRoot 'bouncer.english') --model "jev+openai:$OpenAIModel"
    exit $LASTEXITCODE
} finally {
    $env:PYTHONPATH = $previousPythonPath
    foreach ($name in $savedKeys.Keys) { [Environment]::SetEnvironmentVariable($name, $null) }
}
