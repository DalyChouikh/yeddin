# Installs the setup that was just built over 1.1.1, which was still called Gestura, and uses the app the way people do:
# close it, start it again, update it, remove it. Windows only, on a computer that is nobody's.
$ErrorActionPreference = "Stop"
$setup = (Get-Item dist/*-setup.exe).FullName
$app = "$env:LOCALAPPDATA\Programs\Yeddin\Yeddin.exe"
$settings = "$env:LOCALAPPDATA\Yeddin\settings.json"
$quiet = "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER"

function Check($what, $ok) {
    if (-not $ok) { Get-Content "$env:LOCALAPPDATA\Yeddin\logs\*" -Tail 40 -ErrorAction SilentlyContinue; throw "NOT TRUE: $what" }
    Write-Output "ok: $what"
}
function Wait-For($seconds, $condition) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) { if (& $condition) { return $true }; Start-Sleep -Milliseconds 200 }
    return $false
}
function Install { (Start-Process $setup $quiet -Wait -PassThru).ExitCode }
function Shown($process) { $process.Refresh(); -not $process.HasExited -and $process.MainWindowHandle -ne 0 }

$former = "$env:LOCALAPPDATA\Programs\Gestura", "$env:LOCALAPPDATA\Gestura"
$desktop, $menu = [Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs")
$address = "https://github.com/$env:GITHUB_REPOSITORY/releases/download/v1.1.1/Gestura-1.1.1-setup.exe"
Invoke-WebRequest $address -OutFile build/former.exe
Start-Process (Get-Item build/former.exe) ($quiet + "/TASKS=desktop") -Wait
$gestura = Start-Process "$($former[0])\Gestura.exe" -PassThru
Check "Gestura 1.1.1 runs" (Wait-For 60 { Shown $gestura })
Check "with an icon on the desktop" (Test-Path "$desktop\Gestura.lnk")
'{"version": 1, "camera": {"zoom": 1.5}}' | Set-Content "$($former[1])\settings.json" -Encoding ascii
Remove-Item (Split-Path $settings) -Recurse  # from the self-test

Check "the setup installs" ((Install) -eq 0 -and (Test-Path $app))
Check "Gestura had to end for it" ($gestura.WaitForExit(5000))
Check "and is gone" (Wait-For 20 { -not (Test-Path $former[0]) })
Check "also from the desktop and the start menu" (-not ((Test-Path "$desktop\Gestura.lnk") -or (Test-Path "$menu\Gestura.lnk")))
Check "where Yeddin is now" ((Test-Path "$desktop\Yeddin.lnk") -and (Test-Path "$menu\Yeddin.lnk"))
$listed = Get-ItemProperty HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\* | Where-Object DisplayName -Match "Gestura|Yeddin"
Check "Windows lists one app, not two" (@($listed).Count -eq 1 -and $listed.DisplayName -match "Yeddin")

$first = Start-Process $app -PassThru
Check "the window opens" (Wait-For 60 { Shown $first })
Check "it asks GitHub for the newest version" (Wait-For 60 { (Get-Content "$env:LOCALAPPDATA\Yeddin\logs\yeddin.log" -Raw) -match "GitHub answered \(" })
Check "with the settings from Gestura" ((Get-Content $settings -Raw) -match "1\.5" -and -not (Test-Path $former[1]))
Start-Sleep 2
[void]$first.CloseMainWindow()
Check "closing hides the window" (Wait-For 10 { -not (Shown $first) })
Start-Sleep 3
Check "and Yeddin stays, beside the clock" (-not $first.HasExited)

$second = Start-Process $app -PassThru
Check "starting it again starts no second one" ($second.WaitForExit(30000))
Check "but shows the first" (Wait-For 10 { Shown $first })
[void]$first.CloseMainWindow()
Check "it hides again" (Wait-For 10 { -not (Shown $first) })

Check "an update installs over the running app" ((Install) -eq 0)
Check "which had to end for it" ($first.WaitForExit(5000))

'{"version": 1, "interface": {"stay_when_closed": false}}' | Set-Content $settings -Encoding ascii
$third = Start-Process $app -PassThru
Check "it opens after the update" (Wait-For 60 { Shown $third })
Start-Sleep 2
[void]$third.CloseMainWindow()
Check "with Quit chosen, closing ends the process" ($third.WaitForExit(9000))
Check "without an error" ($third.ExitCode -eq 0)
Check "and nothing of it is left" (-not (Get-Process Yeddin -ErrorAction SilentlyContinue))

Remove-Item $settings
$fourth = Start-Process $app -PassThru
Check "it opens once more" (Wait-For 60 { Shown $fourth })
Start-Sleep 2
[void]$fourth.CloseMainWindow()
Check "and hides" (Wait-For 10 { -not (Shown $fourth) })
$remove = Get-Item "$env:LOCALAPPDATA\Programs\Yeddin\unins000.exe"
Start-Process $remove.FullName $quiet -Wait
Check "it can be removed from there" (Wait-For 20 { -not (Test-Path (Split-Path $app)) })
Check "which ends it" ($fourth.WaitForExit(5000))

# The update most people make: 1.4.0 runs, and the new setup is started over it.
Invoke-WebRequest "https://github.com/$env:GITHUB_REPOSITORY/releases/download/v1.4.0/Yeddin-1.4.0-setup.exe" -OutFile build/last.exe
Start-Process (Get-Item build/last.exe) $quiet -Wait
'{"version": 1, "camera": {"zoom": 1.5}}' | Set-Content $settings -Encoding ascii
$last = Start-Process $app -PassThru
Check "1.4.0 runs" ((Wait-For 60 { Shown $last }) -and (Get-Item $app).VersionInfo.ProductVersion -eq "1.4.0")
Check "the new setup installs over it" ((Install) -eq 0)
Check "1.4.0 had to end for it" ($last.WaitForExit(5000))
$version = (Get-Item $app).VersionInfo.ProductVersion
Check "the new version is in its place" ($version -ne "1.4.0" -and $setup.EndsWith("Yeddin-$version-setup.exe"))
$listed = Get-ItemProperty HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\* | Where-Object DisplayName -Match "Yeddin"
Check "Windows lists one Yeddin, the new one" (@($listed).Count -eq 1 -and $listed.DisplayVersion -eq $version)
# Windows writes this name on its notifications (looked at on Windows Server 2025, which has Windows 11's).
Check "and calls it Yeddin" ((Get-Item $app).VersionInfo.FileDescription -eq "Yeddin")

$now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
(Get-Content $settings -Raw) -replace '"version": 1', "`"version`": 1, `"updates`": {`"newest`": `"99.0.0`", `"asked`": $now}" |
    Set-Content $settings -Encoding ascii
$new = Start-Process $app -PassThru
Check "it tells about a newer version" (Wait-For 60 { (Get-Content $settings -Raw) -match '"told": "99\.0\.0"' })
Check "with the settings from before" ((Get-Content $settings -Raw) -match "1\.5")
Stop-Process $new
[void]$new.WaitForExit(5000)

$before = Get-WinUserLanguageList
Set-WinUserLanguageList fr-FR -Force
$french = Start-Process $app -PassThru
Check "it speaks the language chosen in Windows" (Wait-For 60 { (Get-Content "$env:LOCALAPPDATA\Yeddin\logs\yeddin.log" -Raw) -match "The language is Fran" })
Set-WinUserLanguageList $before -Force
Stop-Process $french
[void]$french.WaitForExit(5000)
Start-Process $remove.FullName $quiet -Wait
