param([switch]$SkipEngineDownload, [switch]$StageOnly)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$grabbyTarget = Join-Path $PSScriptRoot 'dist\Grabby'
function Assert-GrabbyClosed {
    $grabbyExe = Join-Path $grabbyTarget 'Grabby.exe'
    if (Get-Process -Name Grabby -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $grabbyExe }) {
        throw 'Feche o Grabby antes de atualizar.'
    }
}
if (-not $StageOnly) { Assert-GrabbyClosed }
# A unique environment prevents old packages from leaking into the release.
$grabbyEnv = Join-Path $PSScriptRoot ('build\env-' + [guid]::NewGuid().ToString('N'))
$grabbyBootstrap = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $grabbyBootstrap)) {
    $grabbyBootstrap = (Get-Command python -ErrorAction Stop).Source
}
& $grabbyBootstrap -m venv $grabbyEnv
if ($LASTEXITCODE -ne 0) { throw 'Instale Python x64 compatível com requirements.lock.' }
$grabbyPython = Join-Path $grabbyEnv 'Scripts\python.exe'
& $grabbyPython -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r build-tools.lock
if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar ferramentas verificadas.' }
# proxy_tools is source-only; build it with the already locked setuptools.
& $grabbyPython -m pip install --no-cache-dir --require-hashes --no-build-isolation -r requirements.lock
if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar dependências verificadas.' }
& $grabbyPython -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependências incompatíveis.' }
if ($SkipEngineDownload) {
    & $grabbyPython scripts/install_engines.py --verify
} else {
    & $grabbyPython scripts/install_engines.py
}
if ($LASTEXITCODE -ne 0) { throw 'Falha na verificação dos motores.' }
& $grabbyPython scripts/sync_platforms.py --check
if ($LASTEXITCODE -ne 0) { throw 'Catalogo de plataformas desatualizado.' }
& $grabbyPython -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw 'Testes falharam.' }
& $grabbyPython -m PyInstaller --clean --noconfirm --workpath build/release-work --distpath build/release Grabby.spec
if ($LASTEXITCODE -ne 0) { throw 'Empacotamento falhou.' }
$grabbyStage = Join-Path $PSScriptRoot 'build\release\Grabby'
Copy-Item -LiteralPath 'bin' -Destination $grabbyStage -Recurse -Force
foreach ($file in @('Grabby.exe.config','LICENSE','docs/LEIA-ME.txt','THIRD_PARTY.md','requirements.lock','build-tools.lock','engines.lock.json')) {
    Copy-Item -LiteralPath $file -Destination $grabbyStage -Force
}
Remove-Item -LiteralPath $grabbyEnv -Recurse -Force
# The public ZIP comes from this fresh folder, never from dist, which holds personal data.
foreach ($name in @('config.json','history.json','downloads')) {
    if (Test-Path -LiteralPath (Join-Path $grabbyStage $name)) { throw "Dados pessoais no pacote: $name" }
}
$grabbyVersion = (Get-Item -LiteralPath (Join-Path $grabbyStage 'Grabby.exe')).VersionInfo.ProductVersion
$grabbyZip = Join-Path $PSScriptRoot "build\release\Grabby-$grabbyVersion-windows-x64.zip"
if (Test-Path -LiteralPath $grabbyZip) { Remove-Item -LiteralPath $grabbyZip -Force }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($grabbyStage, $grabbyZip, [IO.Compression.CompressionLevel]::Optimal, $true)
$grabbyHash = (Get-FileHash -LiteralPath $grabbyZip -Algorithm SHA256).Hash.ToLower()
Set-Content -LiteralPath "$grabbyZip.sha256" -Value "$grabbyHash  $(Split-Path -Leaf $grabbyZip)" -Encoding ascii
Write-Host "ZIP para publicar: $grabbyZip"
if ($StageOnly) {
    Write-Host "Pacote pronto para verificar: $grabbyStage"
    exit 0
}
# The build takes a while: the app may have been opened meanwhile.
Assert-GrabbyClosed
New-Item -ItemType Directory -Path $grabbyTarget -Force | Out-Null
# Copy only release assets: never erase or replace portable user data.
$grabbyDataHashes = @{}
foreach ($name in @('config.json','history.json')) {
    $dataPath = Join-Path $grabbyTarget $name
    if (Test-Path -LiteralPath $dataPath) { $grabbyDataHashes[$name] = (Get-FileHash -LiteralPath $dataPath).Hash }
}
$grabbyInternal = Join-Path $grabbyTarget '_internal'
if (Test-Path -LiteralPath $grabbyInternal) {
    $grabbyResolved = (Resolve-Path -LiteralPath $grabbyInternal).Path
    $grabbyWorkspace = (Resolve-Path -LiteralPath $PSScriptRoot).Path
    if (-not $grabbyResolved.StartsWith($grabbyWorkspace + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) { throw 'Destino fora do projeto.' }
    $grabbyOld = Join-Path $PSScriptRoot ('build/previous-internal-' + [guid]::NewGuid().ToString('N'))
    Move-Item -LiteralPath $grabbyResolved -Destination $grabbyOld
}
foreach ($asset in @('Grabby.exe','_internal','bin','Grabby.exe.config','LICENSE','LEIA-ME.txt','THIRD_PARTY.md','requirements.lock','build-tools.lock','engines.lock.json')) {
    Copy-Item -LiteralPath (Join-Path $grabbyStage $asset) -Destination $grabbyTarget -Recurse -Force
}
foreach ($name in $grabbyDataHashes.Keys) {
    if ((Get-FileHash -LiteralPath (Join-Path $grabbyTarget $name)).Hash -ne $grabbyDataHashes[$name]) {
        throw "Os dados mudaram durante o build: $name"
    }
}
Write-Host "Pronto: $grabbyTarget\Grabby.exe"
