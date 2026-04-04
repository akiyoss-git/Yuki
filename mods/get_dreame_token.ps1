<#
.SYNOPSIS
    Получение IP и токена Dreame пылесоса через Xiaomi Cloud.
.DESCRIPTION
    Логинится в Xiaomi аккаунт, получает список устройств с IP и токенами.
    Сохраняет конфиг в mods/.dreame_vacuum.json.
.NOTES
    Требует: pip install python-miio
    Запусти: .\get_dreame_token.ps1
#>

$ErrorActionPreference = "Stop"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Dreame Vacuum — IP и токен" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Проверяем python-miio
try {
    $null = python -c "import miio" 2>$null
} catch {
    Write-Host "python-miio не установлен." -ForegroundColor Red
    Write-Host "Выполни: pip install python-miio" -ForegroundColor Yellow
    exit 1
}

Write-Host "[1/2] Логин в Xiaomi аккаунт" -ForegroundColor Yellow
Write-Host ""

$username = Read-Host "Xiaomi аккаунт (email/телефон)"
$password = Read-Host "Пароль" -AsSecureString

$bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($password)
$plainPassword = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)

Write-Host ""
Write-Host "Получаю список устройств..." -ForegroundColor White

$output = python -c "
import miio
from miio.cloud import CloudInterface

cloud = CloudInterface()
logged = cloud.login('$username', '$plainPassword')
if not logged:
    print('ERROR: не удалось залогиниться')
    exit(1)

devices = cloud.get_devices()
for d in devices:
    name = d.get('name', 'Unknown')
    model = d.get('model', '')
    ip = d.get('localip', '')
    token = d.get('token', '')
    if 'dreame' in model.lower() or 'vacuum' in model.lower() or 'p2008' in model.lower():
        print(f'DREAME|{name}|{model}|{ip}|{token}')
    else:
        print(f'OTHER|{name}|{model}|{ip}|{token}')
" 2>&1

if ($LASTEXITCODE -ne 0) {
    Write-Host "Ошибка: $output" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "[2/2] Выбор устройства" -ForegroundColor Yellow
Write-Host ""

$dreameDevices = @()
$allDevices = @()

foreach ($line in $output) {
    if ($line -match '^(DREAME|OTHER)\|(.+?)\|(.+?)\|(.+?)\|(.+?)$') {
        $type = $matches[1]
        $name = $matches[2]
        $model = $matches[3]
        $ip = $matches[4]
        $token = $matches[5]

        $obj = @{ type = $type; name = $name; model = $model; ip = $ip; token = $token }
        $allDevices += $obj

        if ($type -eq "DREAME") {
            $dreameDevices += $obj
        }
    }
}

if ($allDevices.Count -eq 0) {
    Write-Host "Устройства не найдены." -ForegroundColor Red
    exit 1
}

Write-Host "Найденные устройства:" -ForegroundColor White
Write-Host ""

$i = 1
foreach ($dev in $allDevices) {
    $prefix = if ($dev.type -eq "DREAME") { "🤖" } else { "  " }
    Write-Host "  $i. $($prefix) $($dev.name) ($($dev.model))" -ForegroundColor $(if($dev.type -eq "DREAME"){"Green"} else {"Gray"})
    Write-Host "     IP: $($dev.ip)  Token: $($dev.token)" -ForegroundColor Gray
    $i++
}

Write-Host ""

# Если есть Dreame устройства — предлагаем их
if ($dreameDevices.Count -gt 0) {
    Write-Host "Найдены Dreame устройства!" -ForegroundColor Green
    $selected = $dreameDevices[0]
} else {
    $choice = Read-Host "Номер устройства (или Enter для первого Dreame)"
    if ($choice -and [int]::TryParse($choice, [ref]$null)) {
        $selected = $allDevices[[int]$choice - 1]
    } else {
        $selected = $allDevices[0]
    }
}

Write-Host ""
Write-Host "Выбрано: $($selected.name)" -ForegroundColor Green
Write-Host "  IP: $($selected.ip)" -ForegroundColor Gray
Write-Host "  Token: $($selected.token)" -ForegroundColor Gray
Write-Host ""

# Сохраняем конфиг
$configFile = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) ".dreame_vacuum.json"

@{
    ip    = $selected.ip
    token = $selected.token
    name  = $selected.name
    model = $selected.model
} | ConvertTo-Json | Out-File -FilePath $configFile -Encoding utf8

Write-Host "Сохранено: $configFile" -ForegroundColor Green
Write-Host "Перезагрузи Юки." -ForegroundColor Gray
