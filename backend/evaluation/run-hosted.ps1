# Run from the evaluation worktree with the production RAG_HOSTED_* settings already in the process.
$ErrorActionPreference = 'Stop'
$backend = Split-Path -Parent $PSScriptRoot
$required = @(
    'RAG_HOSTED_EMBEDDING_API_KEY', 'RAG_HOSTED_EMBEDDING_BASE_URL',
    'RAG_HOSTED_EMBEDDING_MODEL', 'RAG_HOSTED_EMBEDDING_DIMENSIONS',
    'RAG_HOSTED_LLM_API_KEY', 'RAG_HOSTED_LLM_BASE_URL', 'RAG_HOSTED_LLM_MODEL'
)
foreach ($name in $required) {
    if (-not [Environment]::GetEnvironmentVariable($name, 'Process')) { throw "Missing $name" }
}
$hosted = foreach ($item in Get-ChildItem Env:RAG_HOSTED_*) { '--env'; $item.Name }
$run = [guid]::NewGuid().ToString('N')
$network = "tadimetre-quality-$run"
$database = "tadimetre-quality-$run"
$image = "tadimetre-quality:$run"
$connection = @('--env', 'POSTGRES_USER=places',
                '--env', 'POSTGRES_PASSWORD=fixture-only', '--env', 'POSTGRES_DB=places')
$created = $false
docker build --target development --tag $image $backend
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
docker network create $network | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Network creation failed' }
try {
    docker run -d --network $network --network-alias tadimetre-quality-db --name $database @connection pgvector/pgvector:0.8.7-pg17-bookworm | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Database creation failed' }
    $created = $true
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        docker exec $database pg_isready -h 127.0.0.1 -U places -d places | Out-Null
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Milliseconds 500
    }
    if ($LASTEXITCODE -ne 0) { throw 'Database did not become ready' }
    $argsForDocker = @('--rm', '--network', $network, '--env', 'POSTGRES_HOST=tadimetre-quality-db') + $connection
    docker run @argsForDocker $image python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Migrations failed' }
    $output = Join-Path $PSScriptRoot "hosted-$run.jsonl"
    $rows = docker run @argsForDocker @hosted $image python -m evaluation.local - --hosted
    if ($LASTEXITCODE -ne 0) { throw 'Hosted evaluation failed' }
    foreach ($line in $rows) { $null = $line | ConvertFrom-Json -ErrorAction Stop }
    if ($rows.Count -ne 50) { throw 'Incomplete run' }
    [IO.File]::WriteAllLines($output, [string[]]$rows, [Text.UTF8Encoding]::new($false))
    Write-Output $output
} finally {
    if ($created) { docker rm -f -v $database | Out-Null }
    docker network rm $network | Out-Null
    docker image rm $image | Out-Null
}
