#Requires -Version 5.1
<#
    Device loop helpers for the Krystal rig.

    The rig is one phone with two WhatsApp installs: post from WhatsApp Business,
    then read the delivered file back out of the Business "Sent" folder. That file
    is ground truth.

    Examples
        .\scripts\device.ps1 connect
        .\scripts\device.ps1 devices
        .\scripts\device.ps1 push .\out\clip_krystal.mp4
        .\scripts\device.ps1 list
        .\scripts\device.ps1 latest
#>
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('connect', 'devices', 'push', 'list', 'latest')]
    [string]$Action,

    [Parameter(Position = 1)]
    [string]$Path
)

$ErrorActionPreference = 'Stop'

$Adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
if (-not (Test-Path $Adb)) { throw "adb not found at $Adb" }

$RemoteDir = '/sdcard/Download/krystal'
$SentDir = '/sdcard/Android/media/com.whatsapp.w4b/WhatsApp Business/Media/WhatsApp Business Video/Sent'
$ReturnedDir = Join-Path (Split-Path -Parent $PSScriptRoot) 'returned'

function Get-Serial {
    $lines = & $Adb devices | Select-Object -Skip 1 | Where-Object { $_ -match "`tdevice$" }
    if (-not $lines) { throw 'No device attached. Run: .\scripts\device.ps1 connect' }
    return ($lines[0] -split "`t")[0]
}

function Invoke-Shell([string]$Command) {
    $serial = Get-Serial
    & $Adb -s $serial shell $Command
}

switch ($Action) {
    'connect' {
        # Wireless debugging mDNS name, or pass an explicit ip:port.
        $target = if ($Path) { $Path } else { 'adb-38091JEHN08212-3AMy3s._adb-tls-connect._tcp' }
        & $Adb connect $target
    }

    'devices' {
        & $Adb devices -l
    }

    'push' {
        if (-not $Path) { throw 'push needs a file path.' }
        if (-not (Test-Path $Path)) { throw "File not found: $Path" }
        $serial = Get-Serial
        & $Adb -s $serial shell mkdir -p $RemoteDir | Out-Null
        & $Adb -s $serial push $Path "$RemoteDir/"
        # Without the rescan the file exists on disk but never appears in WhatsApp's picker.
        & $Adb -s $serial shell content call --uri content://media --method scan_volume --arg external_primary | Out-Null
        "Pushed and rescanned: $Path"
    }

    'list' {
        Invoke-Shell "ls -lat '$RemoteDir'"
    }

    'latest' {
        $name = (Invoke-Shell "ls -t '$SentDir' | head -n 1").Trim()
        if (-not $name) { throw "No delivered files in $SentDir" }
        New-Item -ItemType Directory -Force -Path $ReturnedDir | Out-Null
        $serial = Get-Serial
        $local = Join-Path $ReturnedDir $name
        & $Adb -s $serial pull "$SentDir/$name" $local | Out-Null
        $f = Get-Item $local
        "{0}  {1:N2} MB  {2}" -f $f.Name, ($f.Length / 1MB), $f.FullName
    }
}
