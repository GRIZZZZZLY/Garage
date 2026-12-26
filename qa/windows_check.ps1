# Самопроверка и штатное открытие GUI из отдельной копии. Запускать через pwsh.
param([Parameter(Mandatory=$true)][string]$Executable, [switch]$CheckHistory, [switch]$CheckRelease)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '..')).FullName
$stage = Join-Path $root '.win-build'
$test = Join-Path $stage ("check-" + [Guid]::NewGuid().ToString('N'))
$program = Join-Path $test 'Проверка Garage Lab'
$work = Join-Path $test 'Рабочая папка'
$temp = Join-Path $test 'temp'
$exe = Join-Path $program 'Garage Lab.exe'
foreach ($folder in @($program, $work, $temp)) {
    New-Item -ItemType Directory -Path $folder | Out-Null
}
Copy-Item -LiteralPath $Executable -Destination $exe
$version = (Get-Item -LiteralPath $exe).VersionInfo
if ($version.ProductName -ne 'Garage Lab' -or $version.OriginalFilename -ne 'Garage Lab.exe') {
    throw 'В файле отсутствуют свойства Garage Lab.'
}
$source = Get-Content -LiteralPath (Join-Path $root 'garage/__init__.py') -Raw -Encoding utf8
if ($source -notmatch '(?m)^__version__ = "(\d+\.\d+)"') { throw 'Не удалось прочитать версию Garage Lab.' }
$release = $Matches[1]
$expected = "$release.0.0"
$fileParts = $version.FileMajorPart, $version.FileMinorPart, $version.FileBuildPart, $version.FilePrivatePart
$productParts = $version.ProductMajorPart, $version.ProductMinorPart, $version.ProductBuildPart, $version.ProductPrivatePart
if ($version.ProductVersion -ne $release -or $version.FileVersion -ne $expected -or
    ($fileParts -join '.') -ne $expected -or ($productParts -join '.') -ne $expected) {
    throw "Свойства EXE расходятся с версией Garage Lab $release."
}
Write-Output "Windows x64 / Garage Lab $release / версия файла $expected"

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
        foreach ($app in @(Get-Process -Name 'Garage Lab' -ErrorAction SilentlyContinue)) {
            if ($app.Path -ne $exe -or $app.MainWindowHandle -eq 0) {continue}
            if ($app.MainWindowTitle -notlike "Garage Lab $release *Диагностика*") {continue}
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
    if (-not $check.ok -or $check.garage_version -ne $release -or $check.usb_loaded -or
        $check.pages -ne 9 -or $check.views -ne 2 -or -not $check.log_preview -or $check.themes -ne 1 -or
        $check.reports -ne 4 -or -not $check.virtual_elm -or -not $check.storage -or $check.wizard_cases -ne 9) {
        throw 'Ошибка самопроверки.'
    }
    if (!$check.telemetry) {throw 'Ошибка проверки графиков или самотестов.'}
    if ($check.passport -lt 35160) {throw 'Нет встроенного каталога автомобилей.'}
    if ($check.reference -ne 9533) {throw 'Нет встроенного справочника.'}
    Write-Output 'Справочник из EXE · 9 533 записи, P0700 и источник OBDScanner без подключения.'
    if ($CheckHistory) {
        if ($check.diagnostic_tabs -ne 4 -or -not $check.history -or -not $check.migration) {
            throw 'Не пройдена проверка диагностики, истории или переноса журнала.'
        }
        Write-Output 'Четыре вкладки диагностики, поиск, сравнение и перенос временного журнала проверены.'
    }
    if ($CheckRelease) {
        if (-not $check.release -or -not $check.moved -or -not $check.unavailable -or -not $check.owner62_pdf -or $check.conclusions62 -ne 4) {
            throw 'Не подтверждены новые экраны, перенос данных или обработка недоступной папки.'
        }
        Write-Output 'Новые разделы, PDF, перенос и отказ доступа к папке проверены.'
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
    Write-Output 'Два запуска, девять разделов, два режима, одна тема, обе машины, хранение рядом с EXE. Проверка пройдена.'
} finally {
    # Удаляем только собственную копию после полного завершения обоих запусков.
    if ($test -match '\\check-[0-9a-f]{32}$' -and (Split-Path -Parent $test) -eq $stage -and
        (Test-Path -LiteralPath $test) -and (Get-Item -LiteralPath $test).FullName -eq $test -and
        -not @(Get-Process -Name 'Garage Lab' -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }).Count) {
        if (Test-Path -LiteralPath (Join-Path $work 'Garage-check.json')) {
            Write-Output (Get-Content -LiteralPath (Join-Path $work 'Garage-check.json') -Raw -Encoding utf8)
        }
        Remove-Item -LiteralPath $test -Force -Recurse
    }
}
