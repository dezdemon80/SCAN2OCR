# Сборка .deb пакета scan2ocr в Docker
# Запускать из PowerShell: .\scripts\build.ps1

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$dockerDir = Join-Path $repoRoot "docker"
$outputDir = Join-Path $repoRoot ".."
$tempDir = Join-Path $env:TEMP "scan2ocr-build-$([System.IO.Path]::GetRandomFileName())"

Write-Host "=== scan2ocr .deb builder ===" -ForegroundColor Cyan
Write-Host "Репозиторий: $repoRoot"
Write-Host "Dockerfile:  $dockerDir/Dockerfile"
Write-Host ""

# Проверка Docker
try {
    docker version --format "{{.Server.Version}}" | Out-Null
    Write-Host "[OK] Docker запущен" -ForegroundColor Green
} catch {
    Write-Host "[ERROR] Docker не доступен. Убедитесь что Docker Desktop запущен." -ForegroundColor Red
    exit 1
}

# Создаём временную директорию с полными исходниками + модели
Write-Host "Создание сборки в $tempDir ..."
New-Item -ItemType Directory -Force -Path (Join-Path $tempDir "scan2ocr") | Out-Null

# Копируем всё из репозитория
Get-ChildItem $repoRoot -Recurse -File | Where-Object {
    $_.FullName -notmatch '\\\.(git|vscode|idea)' -and
    $_.Name -ne '__pycache__' -and
    $_.Name -ne '*.pyc'
} | ForEach-Object {
    $relPath = $_.FullName.Substring($repoRoot.Length + 1)
    $dest = Join-Path (Join-Path $tempDir "scan2ocr") $relPath
    $destDir = Split-Path $dest -Parent
    if (-not (Test-Path $destDir)) { New-Item -ItemType Directory -Force -Path $destDir | Out-Null }
    Copy-Item $_.FullName $dest -Force
}

Write-Host "Исходники скопированы."

# Запускаем Docker контейнер для сборки
Write-Host ""
Write-Host "Запуск docker build ..." -ForegroundColor Yellow
docker build -t scan2ocr-builder "$dockerDir"

Write-Host "Запуск docker run (dpkg-buildpackage) ..." -ForegroundColor Yellow
docker run --rm `
    -v "${tempDir}/scan2ocr:/build-src:ro" `
    -v "${outputDir}:/output" `
    scan2ocr-builder

# Проверяем результат
$debs = Get-ChildItem (Join-Path $outputDir "scan2ocr_*.deb") -ErrorAction SilentlyContinue
if ($debs) {
    Write-Host ""
    Write-Host "=== СБОРКА УСПЕШНА ===" -ForegroundColor Green
    foreach ($deb in $debs) {
        Write-Host "  ${deb.Name} ($( [math]::Round($deb.Length/1MB, 2) ) MB)" -ForegroundColor Cyan
    }
    Write-Host ""
    Write-Host "Путь: $(Join-Path $outputDir 'scan2ocr_*.deb')"
} else {
    Write-Host ""
    Write-Host "[ERROR] .deb файл не найден в $outputDir" -ForegroundColor Red
    Write-Host "Проверьте вывод docker выше."
}

# Очистка временных файлов
Write-Host "Очистка временных файлов ..."
Remove-Item $tempDir -Recurse -Force -ErrorAction SilentlyContinue
