# Runs the frozen questions against the real hosted model with a disposable local database.
# Missing settings are requested in this window. Keys are never written to disk or shown.
param(
    [ValidateSet('development', 'holdout', 'phase3_holdout', 'phase3_validation', 'owner')][string]$Cases = 'development',
    [string]$Backend = (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)),
    [string]$Label = 'candidate',
    [string]$Model = '@cf/qwen/qwen3.8-27b',
    [ValidateSet('json_object', 'json_schema')][string]$ResponseFormat = 'json_object',
    [int]$MaxTokens = 1024,
    [int]$Repeat = 1,
    [int]$Workers = 3,
    [int]$Pause = 0,
    [string]$Effort = 'low',
    # Model=effort pairs to run one after another, for example 'model-a=none,model-b=low'.
    [string]$Configs = '',
    [string]$Only = '',
    # Neurons: conservative local estimate cap in 24 hours, and real dashboard use when higher.
    [int]$Limit = 8500,
    [int]$Used = 0,
    # Enforceable cap on dispatched provider attempts (0 = legacy unlimited; phase3_holdout defaults to 14).
    [int]$MaxAttempts = 0,
    [switch]$Embeddings,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'

if ($Cases -in @('phase3_holdout', 'phase3_validation')) {
    if (-not $PSBoundParameters.ContainsKey('Workers')) { $Workers = 1 }
    if (-not $PSBoundParameters.ContainsKey('MaxAttempts')) { $MaxAttempts = 14 }
}

if ($Cases -eq 'phase3_validation') {
    if (-not $PSBoundParameters.ContainsKey('Effort')) { $Effort = 'none' }
    if (-not $PSBoundParameters.ContainsKey('Limit')) { $Limit = $Used + 2500 }
    if ($Workers -ne 1 -or $Repeat -ne 1 -or $Configs -or $Embeddings -or $Effort -ne 'none') {
        throw 'Validation requires one sequential run with reasoning and embeddings disabled.'
    }
    if ($MaxAttempts -lt 1 -or $MaxAttempts -gt 14 -or $Used -lt 0 -or $Limit -le $Used -or $Limit -gt ($Used + 2500)) {
        throw 'Validation allows 1-14 attempts and at most 2500 incremental estimated Neurons.'
    }
}

$casesPath = Join-Path $PSScriptRoot "$Cases.json"
if (-not (Test-Path $casesPath)) { throw "Cases file not found: $casesPath" }
$expectedSha = @{
    'phase3_validation' = 'd12c079303d6a3d8cf9c04e1d958759bf19cd4dbba516e0213722d8d74878d49'
    'phase3_holdout' = '86e026bb7cbb3f8ce175601071d846d39e27b2a78acb4c403223e9d7a9024614'
}
$actualSha = (Get-FileHash -Path $casesPath -Algorithm SHA256).Hash.ToLowerInvariant()
if ($expectedSha.ContainsKey($Cases) -and $actualSha -ne $expectedSha[$Cases]) {
    throw "Frozen holdout SHA-256 mismatch for ${Cases}: expected $($expectedSha[$Cases]), got $actualSha"
}

$evalArgs = "python /eval/run.py $Cases --repeat $Repeat --workers $Workers --pause $Pause --configs '$Configs' --only '$Only' --limit $Limit --used $Used --max-attempts $MaxAttempts"

if ($DryRun) {
    @{
        cases = $Cases
        label = $Label
        model = $Model
        response_format = $ResponseFormat
        effort = $Effort
        max_tokens = $MaxTokens
        repeat = $Repeat
        workers = $Workers
        pause = $Pause
        limit = $Limit
        used = $Used
        max_attempts = $MaxAttempts
        sha256 = $actualSha
        command = $evalArgs
    } | ConvertTo-Json -Compress
    exit 0
}

function Request-Setting([string]$Name, [string]$Prompt, [switch]$Secret) {
    if ([Environment]::GetEnvironmentVariable($Name, 'Process')) { return }
    if ($Secret) {
        $value = [Net.NetworkCredential]::new('', (Read-Host $Prompt -AsSecureString)).Password
    } else { $value = Read-Host $Prompt }
    if (-not $value) { throw "Missing $Name" }
    [Environment]::SetEnvironmentVariable($Name, $value.Trim(), 'Process')
}

Request-Setting 'RAG_HOSTED_LLM_BASE_URL' 'Cloudflare base URL (https://.../ai/v1)'
Request-Setting 'RAG_HOSTED_LLM_API_KEY' 'Cloudflare API token' -Secret
$env:RAG_HOSTED_LLM_MODEL = $Model
$env:RAG_HOSTED_LLM_RESPONSE_FORMAT = $ResponseFormat
$env:RAG_HOSTED_LLM_REASONING_EFFORT = $Effort
$env:RAG_HOSTED_LLM_MAX_COMPLETION_TOKENS = "$MaxTokens"
$env:RAG_HOSTED_LLM_TIMEOUT_SECONDS = '30'
$names = @('BASE_URL', 'API_KEY', 'MODEL', 'RESPONSE_FORMAT', 'REASONING_EFFORT', 'MAX_COMPLETION_TOKENS',
           'TIMEOUT_SECONDS') | ForEach-Object { "RAG_HOSTED_LLM_$_" }
if ($Embeddings) {
    # Cloudflare serves both models from one base URL and token.
    $env:RAG_HOSTED_EMBEDDING_BASE_URL = $env:RAG_HOSTED_LLM_BASE_URL
    $env:RAG_HOSTED_EMBEDDING_API_KEY = $env:RAG_HOSTED_LLM_API_KEY
    $env:RAG_HOSTED_EMBEDDING_MODEL = '@cf/baai/bge-m3'
    $env:RAG_HOSTED_EMBEDDING_DIMENSIONS = '1024'
    $names += @('BASE_URL', 'API_KEY', 'MODEL', 'DIMENSIONS') | ForEach-Object { "RAG_HOSTED_EMBEDDING_$_" }
}
$hosted = foreach ($name in $names) { '--env'; $name }

$run = [guid]::NewGuid().ToString('N').Substring(0, 12)
$resource = "tadimetre-eval-$run"
$connection = @('--env', 'POSTGRES_USER=places', '--env', 'POSTGRES_PASSWORD=fixture-only', '--env', 'POSTGRES_DB=places')
docker build --quiet --target development --tag "${resource}:local" $Backend | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
docker network create $resource | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Network creation failed' }
try {
    docker run -d --network $resource --network-alias tadimetre-quality-db --name $resource @connection pgvector/pgvector:0.8.7-pg17-bookworm | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Database creation failed' }
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        docker exec $resource pg_isready -h 127.0.0.1 -U places -d places | Out-Null
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Milliseconds 500
    }
    if ($LASTEXITCODE -ne 0) { throw 'Database did not become ready' }
    $common = @('--rm', '--network', $resource, '--env', 'POSTGRES_HOST=tadimetre-quality-db') + $connection
    docker run @common "${resource}:local" python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Migrations failed' }
    $results = Join-Path $PSScriptRoot 'results'
    New-Item -ItemType Directory -Force $results | Out-Null
    $file = "$Label-$Cases-$run.jsonl"
    # The container writes the file itself, so Windows PowerShell cannot damage Turkish text.
    docker run @common @hosted --env PYTHONPATH=/app --env PYTHONIOENCODING=utf-8 --volume "${PSScriptRoot}:/eval" "${resource}:local" `
        sh -c "$evalArgs > /eval/results/$file"
    if ($LASTEXITCODE -ne 0) { throw 'Evaluation failed' }
    Write-Output (Join-Path $results $file)
} finally {
    # Windows PowerShell turns redirected stderr into errors when the preference is Stop.
    $ErrorActionPreference = 'Continue'
    docker rm -f -v $resource 2>$null | Out-Null
    docker network rm $resource 2>$null | Out-Null
    docker image rm "${resource}:local" 2>$null | Out-Null
}
