param(
    [string]$OpenSearchHome = 'reports/search/opensearch-3.1.0',
    [string]$Python = 'python',
    [switch]$Once
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
Push-Location $root
try {
    $runtime = (New-Item -ItemType Directory -Force -Path 'infra/data').FullName
    $lock = [IO.File]::Open((Join-Path $runtime 'start-windows.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    $env:OPENSEARCH_URL = 'http://127.0.0.1:49134'
    $env:OPENSEARCH_INDEX = 'opportunities'
    $cacheUrl = 'http://127.0.0.1:8003'

    function Get-LocalJson($url) {
        try { Invoke-RestMethod -Uri $url -TimeoutSec 2 } catch { $null }
    }

    function Invoke-Step($program, $arguments) {
        & $program @arguments
        if ($LASTEXITCODE -ne 0) { throw "$program exited with code $LASTEXITCODE" }
    }

    function Start-LocalProcess($program, $arguments, $directory, $name) {
        $options = @{
            FilePath = $program; ArgumentList = $arguments; WorkingDirectory = $directory
            WindowStyle = 'Hidden'; PassThru = $true
            RedirectStandardOutput = Join-Path $runtime "$name.stdout.log"
            RedirectStandardError = Join-Path $runtime "$name.stderr.log"
        }
        Start-Process @options
    }

    if (!(Get-LocalJson "$env:OPENSEARCH_URL/")) {
        $installation = (Resolve-Path $OpenSearchHome).Path
        $launcher = Join-Path $installation 'bin/opensearch.bat'
        $search = Start-LocalProcess $launcher @(
            '-Ediscovery.type=single-node', '-Enetwork.host=127.0.0.1',
            '-Ehttp.port=49134', '-Etransport.port=49135', '-Eplugins.security.disabled=true'
        ) $installation 'opensearch'
    }
    $until = (Get-Date).AddMinutes(4)
    do {
        $health = Get-LocalJson "$env:OPENSEARCH_URL/_cluster/health"
        if ($health.status -in @('green', 'yellow')) { break }
        if ($search -and $search.HasExited) { throw "OpenSearch exited. See $runtime/opensearch.stderr.log" }
        if ((Get-Date) -gt $until) { throw "OpenSearch did not become ready. See $runtime/opensearch.stdout.log" }
        Start-Sleep -Seconds 2
    } while ($true)

    if (!(Get-LocalJson "$cacheUrl/health")) {
        $cache = Start-LocalProcess 'node' @('services/cache/sqlite.mjs') $root 'search-cache'
        $until = (Get-Date).AddSeconds(15)
        while (!(Get-LocalJson "$cacheUrl/health")) {
            if ($cache.HasExited -or (Get-Date) -gt $until) { throw "Cache failed to start. See $runtime/search-cache.stderr.log" }
            Start-Sleep -Seconds 1
        }
    }

    $indexCommand = @('--env-file-if-exists=.env.local', 'scripts/search/index.ts')
    $crawlCommand = @('-u', '-m', 'job_crawler.cli', '--data-dir', 'data')
    $crawlerDirectory = Join-Path $root 'services/job_crawler'
    $envPath = Join-Path $root '.env.local'
    $alias = Invoke-WebRequest -Uri "$env:OPENSEARCH_URL/_alias/opportunities" -SkipHttpErrorCheck -TimeoutSec 10
    if ($alias.StatusCode -eq 404) {
        Push-Location $crawlerDirectory
        try {
            & $Python @crawlCommand --once
            if ($LASTEXITCODE -ne 0) { Write-Warning 'The fresh crawl failed. Trying pending SQLite listings.' }
        } finally { Pop-Location }

        $index = 'opportunities-live-' + [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        Invoke-Step 'node' ($indexCommand + @('create', $index))
        Push-Location $crawlerDirectory
        try { Invoke-Step $Python ($crawlCommand + @('--sync-only', '--preview-index', $index)) }
        finally { Pop-Location }
        $count = Invoke-Step 'node' ($indexCommand + @('status', $index))
        if ([int]$count -lt 1) { throw 'The staging index has no active crawled listings. Check the crawler log.' }
        Invoke-Step 'node' ($indexCommand + @('promote', $index))
    } elseif ($alias.StatusCode -ne 200) {
        throw "Could not inspect the live alias. OpenSearch returned HTTP $($alias.StatusCode)."
    }

    $settings = @{
        OPENSEARCH_URL = $env:OPENSEARCH_URL
        OPENSEARCH_INDEX = $env:OPENSEARCH_INDEX
        SEARCH_CACHE_URL = $cacheUrl
    }
    $lines = @(if (Test-Path -LiteralPath $envPath) { Get-Content -LiteralPath $envPath })
    if (!($lines -match '^\s*SEARCH_RANKING_MODE\s*=')) { $settings.SEARCH_RANKING_MODE = 'bm25' }
    $keys = ($settings.Keys | Sort-Object) -join '|'
    $lines = @($lines | Where-Object { $_ -notmatch "^\s*($keys)\s*=" })
    $lines += @($settings.Keys | Sort-Object | ForEach-Object { "$_=$($settings[$_])" })
    $content = ($lines -join [Environment]::NewLine) + [Environment]::NewLine
    if (!(Test-Path -LiteralPath $envPath) -or [IO.File]::ReadAllText($envPath) -cne $content) {
        [IO.File]::WriteAllText($envPath, $content)
    }

    Push-Location $crawlerDirectory
    try { Invoke-Step $Python ($crawlCommand + @('--sync-only')) }
    finally { Pop-Location }

    if (!$Once) {
        $pidFile = Join-Path $runtime 'crawler.pid'
        $running = if (Test-Path -LiteralPath $pidFile) {
            $record = Get-Content -LiteralPath $pidFile | ConvertFrom-Json
            $process = Get-Process -Id $record.id -ErrorAction SilentlyContinue
            $process -and $process.StartTime.ToUniversalTime().Ticks.ToString() -eq $record.started
        }
        if (!$running) {
            $crawler = Start-LocalProcess $Python ($crawlCommand + @('--sync', '--interval', '900')) $crawlerDirectory 'crawler'
            @{ id = $crawler.Id; started = $crawler.StartTime.ToUniversalTime().Ticks.ToString() } |
                ConvertTo-Json -Compress | Set-Content -LiteralPath $pidFile
        }
    }

    $count = Invoke-Step 'node' ($indexCommand + @('status'))
    Write-Host "OpenSearch $env:OPENSEARCH_URL, alias $env:OPENSEARCH_INDEX, $count active crawled listings."
} finally {
    if ($lock) { $lock.Dispose() }
    Pop-Location
}
