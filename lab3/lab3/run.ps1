$ErrorActionPreference = 'Stop'
$project = 'itmo-networks-ansible-caddy-' + [Guid]::NewGuid().ToString('N')
$startupAttempted = $false
$tokenName = 'ITMO_CADDY_RENDERER_TOKEN'
$previousToken = [Environment]::GetEnvironmentVariable($tokenName, 'Process')
$runStarted = [DateTime]::UtcNow
Push-Location -LiteralPath $PSScriptRoot

function Invoke-Compose {
    & docker compose --project-name $project @args
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose exited with code $LASTEXITCODE."
    }
}

try {
    New-Item -ItemType Directory -Path 'evidence' -Force | Out-Null
    $token = [Convert]::ToBase64String([System.Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
    [Environment]::SetEnvironmentVariable($tokenName, $token, 'Process')
    Invoke-Compose config --quiet
    Invoke-Compose pull renderer 2>&1 | Out-File -FilePath 'evidence/pull.txt' -Encoding utf8
    Invoke-Compose build target 2>&1 | Tee-Object -FilePath 'evidence/build.txt'
    $startupAttempted = $true
    Invoke-Compose up -d --no-build --pull never 2>&1 | Out-File -FilePath 'evidence/startup.txt' -Encoding utf8
    & {
        docker version --format 'Docker Engine {{.Server.Version}}'
        docker compose version
        docker network inspect "${project}_default" --format 'Internal={{.Internal}}'
        Invoke-Compose ps --format json | ForEach-Object { $_ | ConvertFrom-Json } | ForEach-Object {
            $published = @($_.Publishers | Where-Object PublishedPort -gt 0).Count
            "$($_.Service) $($_.State) published-ports=$published"
        }
    } | Set-Content -LiteralPath 'evidence/runtime-scope.txt' -Encoding utf8
    try {
        Invoke-Compose exec -T target python -u verify.py 2>&1 | Tee-Object -FilePath 'evidence/verification.txt'
        foreach ($name in @('01-file-operations.png', '02-caddy-homepage.png')) {
            $encoded = Invoke-Compose exec -T target base64 -w 0 "/lab/runtime/evidence/$name"
            $imagePath = Join-Path $PSScriptRoot "evidence/$name"
            [IO.File]::WriteAllBytes($imagePath, [Convert]::FromBase64String($encoded))
        }
        Set-Content -LiteralPath 'evidence/verification-exit.txt' -Value 0 -Encoding utf8
    } catch {
        Set-Content -LiteralPath 'evidence/verification-exit.txt' -Value 1 -Encoding utf8
        throw
    }
} finally {
    try {
        if ($startupAttempted) {
            Invoke-Compose down --volumes 2>&1 | Out-File -FilePath 'evidence/cleanup.txt' -Encoding utf8
            $containers = @(docker ps -aq --filter "label=com.docker.compose.project=$project")
            $networks = @(docker network ls -q --filter "label=com.docker.compose.project=$project")
            $volumes = @(docker volume ls -q --filter "label=com.docker.compose.project=$project")
            "Remaining project containers=$($containers.Count); networks=$($networks.Count); volumes=$($volumes.Count)" |
                Tee-Object -FilePath 'evidence/cleanup.txt' -Append
            if ($containers.Count -or $networks.Count -or $volumes.Count) {
                throw 'The lab still has Docker resources.'
            }
        }
    } finally {
        [Environment]::SetEnvironmentVariable($tokenName, $previousToken, 'Process')
        @("Started UTC: $($runStarted.ToString('o'))", "Finished UTC: $([DateTime]::UtcNow.ToString('o'))") |
            Set-Content -LiteralPath 'evidence/run-time.txt' -Encoding utf8
        Pop-Location
    }
}
