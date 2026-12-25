# Подготовка окружения описана в BUILD.md. Результат остаётся в .win-build/dist.
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '..')).FullName
$stage = Join-Path $root '.win-build'
$python = Join-Path $stage 'env/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) {throw 'Сначала создайте окружение по инструкции windows/BUILD.md.'}
$before = @{}
foreach ($key in @('PATH','TEMP','TMP','PYINSTALLER_CONFIG_DIR','PYTHONPATH','PYTHONHOME','PYTHONDONTWRITEBYTECODE')) {
    $before[$key] = [Environment]::GetEnvironmentVariable($key)
}
Push-Location $root
try {
    $env:PYTHONPATH = $null
    $env:PYTHONHOME = $null
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $stage 'pyinstaller-cache'
    $env:TMP = Join-Path $stage 'tmp'
    $env:TEMP = $env:TMP
    New-Item -ItemType Directory -Path $env:TMP -Force | Out-Null
    $base = & $python -c "import sys,sysconfig; assert sys.version_info[:2]==(3,13) and sysconfig.get_platform()=='win-amd64';print(sys.base_prefix)"
    if ($LASTEXITCODE) {throw 'Нужен CPython 3.13 для Windows x64.'}
    $env:PATH = "$stage\env\Scripts;$base;$base\DLLs;$env:SystemRoot\System32;$env:SystemRoot"
    & $python windows/make_icon.py
    if ($LASTEXITCODE) {throw 'Ошибка сборки значка.'}
    & $python -m PyInstaller --clean --noconfirm --distpath .win-build/dist --workpath .win-build/work windows/Garage.spec
    if ($LASTEXITCODE) {throw 'Ошибка сборки программы.'}
} finally {
    foreach ($key in $before.Keys) {
        [Environment]::SetEnvironmentVariable($key,$before[$key],'Process')
    }
    Pop-Location
}
