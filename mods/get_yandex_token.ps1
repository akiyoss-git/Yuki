<#
.SYNOPSIS
    Получение OAuth токена для Яндекс Умного дома.
.DESCRIPTION
    Открывает браузер для авторизации, получает код и обменивает на токен.
    Сохраняет конфиг в mods/.yandex_smart_home.json.
.NOTES
    Запусти: .\get_yandex_token.ps1
#>

$ErrorActionPreference = "Stop"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Яндекс Умный дом — OAuth токен" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

$clientId     = Read-Host "ClientID"
$clientSecret = Read-Host "ClientSecret"

if (-not $clientId -or -not $clientSecret) {
    Write-Host "Ошибка: оба параметра обязательны." -ForegroundColor Red
    exit 1
}

# Открываем браузер для авторизации
$authUrl = "https://oauth.yandex.ru/authorize?response_type=code&client_id=$clientId&force_confirm=no&scope=iot:view%20iot:control"
Write-Host ""
Write-Host "Открываю браузер — авторизуйся и разреши доступ." -ForegroundColor Yellow
Start-Process $authUrl

Write-Host ""
Write-Host "Скопируй код из URL (после ?code=) и вставь сюда." -ForegroundColor Gray
$code = Read-Host "Код авторизации"

if (-not $code) {
    Write-Host "Ошибка: код обязателен." -ForegroundColor Red
    exit 1
}

# Обмен кода на токен
$pair   = "$clientId`:$clientSecret"
$bytes  = [System.Text.Encoding]::UTF8.GetBytes($pair)
$base64 = [System.Convert]::ToBase64String($bytes)

$headers = @{
    "Authorization" = "Basic $base64"
    "Content-Type"  = "application/x-www-form-urlencoded"
}
$body = "grant_type=authorization_code&code=$code"

try {
    $response = Invoke-RestMethod -Uri "https://oauth.yandex.ru/token" -Method Post -Headers $headers -Body $body
} catch {
    Write-Host "Ошибка: $_" -ForegroundColor Red
    exit 1
}

if (-not $response.access_token) {
    Write-Host "Токен не получен." -ForegroundColor Red
    exit 1
}

$expiresDays = [math]::Round($response.expires_in / 86400)
Write-Host "Токен получен! (действует $expiresDays дней)" -ForegroundColor Green

# Сохраняем конфиг
$configFile = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) ".yandex_smart_home.json"

@{
    token         = $response.access_token
    refresh_token = $response.refresh_token
    user_id       = ""
    created       = (Get-Date).ToString("o")
} | ConvertTo-Json | Out-File -FilePath $configFile -Encoding utf8

Write-Host "Сохранено: $configFile" -ForegroundColor Green
Write-Host "Перезагрузи Юки." -ForegroundColor Gray
