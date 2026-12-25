# Самопроверка и штатное открытие GUI из отдельной копии. Запускать через pwsh.
param([Parameter(Mandatory=$true)][string]$Executable)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '..')).FullName
$stage = Join-Path $root '.win-build'
$test = Join-Path $stage ("check-" + [Guid]::NewGuid().ToString('N'))
$program = Join-Path $test 'Проверка Garage'
$work = Join-Path $test 'Рабочая папка'
$temp = Join-Path $test 'temp'
$exe = Join-Path $program 'Garage.exe'
foreach ($folder in @($program, $work, $temp)) {
    New-Item -ItemType Directory -Path $folder | Out-Null
}
Copy-Item -LiteralPath $Executable -Destination $exe
$version = (Get-Item -LiteralPath $exe).VersionInfo
if ($version.ProductName -ne 'Garage' -or $version.OriginalFilename -ne 'Garage.exe') {
    throw 'В файле отсутствуют свойства Garage.'
}
Write-Output ("Windows x64 / Garage " + $version.FileVersion)

function Start-GarageProbe([string]$Arguments) {
    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $exe
    $psi.Arguments = $Arguments
    $psi.WorkingDirectory = $work
    $psi.UseShellExecute = $false
    $psi.Environment.Clear()
    foreach ($key in @('SystemRoot','windir','ComSpec','SystemDrive','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS')) {
        $psi.Environment[$key] = [Environment]::GetEnvironmentVariable($key)
    }
    $psi.Environment['PATH'] = Join-Path $env:SystemRoot 'System32'
    foreach ($key in @('TMP','TEMP','APPDATA','LOCALAPPDATA','USERPROFILE')) {
        $psi.Environment[$key] = $temp
    }
    return [System.Diagnostics.Process]::Start($psi)
}

function Wait-GarageProbe([System.Diagnostics.Process]$Process) {
    if (-not $Process.WaitForExit(60000)) { throw 'Программа не завершилась за 60 секунд.' }
    if ($Process.ExitCode -ne 0) { throw "Код приложения $($Process.ExitCode)" }
}

function Test-GarageWindow {
    $proc = Start-GarageProbe ''
    $timer=[Diagnostics.Stopwatch]::StartNew()
    $seen=$false
    while (-not $proc.HasExited -and $timer.Elapsed.TotalSeconds -lt 60) {
        Start-Sleep -Milliseconds 150
        # У однофайловой сборки интерфейс в дочернем процессе. Проверяем уникальный путь.
        foreach ($app in @(Get-Process -Name Garage -ErrorAction SilentlyContinue)) {
            if ($app.Path -ne $exe -or $app.MainWindowHandle -eq 0) {continue}
            if ($app.MainWindowTitle -notlike 'Garage *Диагностика*') {continue}
            $loaded=@($app.Modules | Where-Object { $_.ModuleName -match '^(python3\d*|Qt6Core|Qt6Widgets|sqlite3|qwindows)\.dll$' })
            foreach ($item in $loaded) {
                if (-not $item.FileName.StartsWith($temp + '\',[StringComparison]::OrdinalIgnoreCase)) {
                    throw ('Внешняя библиотека ' + $item.ModuleName)
                }
            }
            foreach ($dll in @('python313.dll','Qt6Core.dll','Qt6Widgets.dll','qwindows.dll','sqlite3.dll')) {
                if ($loaded.ModuleName -notcontains $dll) {throw ('Библиотека не загружена ' + $dll)}
            }
            Write-Output ("Окно открыто. Встроенные библиотеки " + (($loaded.ModuleName | Sort-Object) -join ', '))
            $seen=$app.CloseMainWindow()
            break
        }
        if ($seen) {break}
    }
    if (-not $seen) {throw 'Главное окно не обнаружено.'}
    Wait-GarageProbe $proc
}

try {
    $proc = Start-GarageProbe '--self-check'
    Wait-GarageProbe $proc
    $check=Get-Content -LiteralPath (Join-Path $work 'Garage-check.json') -Raw -Encoding utf8 | ConvertFrom-Json
    if (-not $check.ok -or $check.usb_loaded -or $check.pages -ne 7 -or $check.themes -ne 3 -or
        $check.reports -ne 4 -or -not $check.virtual_elm -or -not $check.storage) {
        throw 'Ошибка самопроверки.'
    }
    Write-Output $check.preflight
    if (Test-Path -LiteralPath (Join-Path $program 'data')) {throw 'Самопроверка затронула рабочую базу.'}
    Test-GarageWindow
    $db=Join-Path $program 'data/garage.sqlite3'
    if ((Get-Item -LiteralPath $db).Length -lt 10000) {throw 'Не создана библиотека.'}
    $created=(Get-Item -LiteralPath $db).CreationTimeUtc
    Test-GarageWindow
    if ((Get-Item -LiteralPath $db).CreationTimeUtc -ne $created) {throw 'База пересоздана.'}
    if ((Test-Path -LiteralPath (Join-Path $work 'data')) -or (Test-Path -LiteralPath (Join-Path $program 'data/engine.sqlite3'))) {
        throw 'Неожиданная запись в рабочий каталог или журнал USB.'
    }
    Write-Output 'Два запуска, семь разделов, три темы, обе машины, хранение рядом с EXE. Проверка пройдена.'
} finally {
    # Удаляем только собственную копию после полного завершения обоих запусков.
    if ($test -match '\\check-[0-9a-f]{32}$' -and (Split-Path -Parent $test) -eq $stage -and
        (Test-Path -LiteralPath $test) -and (Get-Item -LiteralPath $test).FullName -eq $test -and
        -not @(Get-Process -Name Garage -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }).Count) {
        if (Test-Path -LiteralPath (Join-Path $work 'Garage-check.json')) {
            Write-Output (Get-Content -LiteralPath (Join-Path $work 'Garage-check.json') -Raw -Encoding utf8)
        }
        Remove-Item -LiteralPath $test -Force -Recurse
    }
}
