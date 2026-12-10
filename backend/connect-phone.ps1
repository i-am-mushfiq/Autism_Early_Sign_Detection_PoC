param(
    [string]$Serial,
    [switch]$Install
)

$ErrorActionPreference = 'Stop'
$sdkRoot = $env:ANDROID_SDK_ROOT
if (-not $sdkRoot) { $sdkRoot = 'C:\Android\Sdk' }
$adbPath = Join-Path $sdkRoot 'platform-tools\adb.exe'
if (-not (Test-Path -LiteralPath $adbPath)) { throw 'Android platform-tools adb.exe was not found.' }

if (-not $Serial) {
    $phones = @(& $adbPath devices | Where-Object {
        $_ -match '^\S+\s+device$' -and $_ -notmatch '^emulator-'
    } | ForEach-Object { ($_ -split '\s+')[0] })
    if ($phones.Count -ne 1) {
        throw 'Connect and authorize exactly one USB phone, or supply -Serial from adb devices.'
    }
    $Serial = $phones[0]
}

if ($Install) {
    $apkPath = Join-Path $PSScriptRoot '..\mobile\sanket_mobile\release-artifacts\Sanket-1.1.2-local-usb-debug.apk'
    if (-not (Test-Path -LiteralPath $apkPath)) { throw 'Build the local phone APK first.' }
    & $adbPath -s $Serial install -r $apkPath
    if ($LASTEXITCODE -ne 0) { throw 'Phone APK installation failed; check the phone for an approval prompt.' }
}

# Apply after installation because a USB transport reset can remove this rule.
& $adbPath -s $Serial reverse tcp:8443 tcp:8443
if ($LASTEXITCODE -ne 0) { throw 'USB forwarding failed; unlock and authorize the phone.' }
& $adbPath -s $Serial shell am start -n 'com.sanket.sanket_mobile.local/com.sanket.sanket_mobile.MainActivity'
if ($LASTEXITCODE -ne 0) { throw 'Sanket Local could not be opened.' }
Write-Output 'Sanket Local is open. USB localhost HTTPS forwarding is active on port 8443.'
