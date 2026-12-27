# Installs the package for the Microsoft Store that was just built, and uses it: open it, close it, start it again,
# remove it. The Store signs it with its own certificate; here a certificate of our own stands in for that one.
# Windows only, on a computer that is nobody's.
$ErrorActionPreference = "Stop"
$package = (Get-Item dist/*-store.msix).FullName
$publisher = (Get-Content installer/store/identity.json -Raw | ConvertFrom-Json).PUBLISHER
$name = (Get-Content installer/store/identity.json -Raw | ConvertFrom-Json).NAME

function Check($what, $ok) {
    if (-not $ok) {
        $folders = "$env:LOCALAPPDATA\Packages\$name*", "$env:LOCALAPPDATA\Yeddin"
        Get-ChildItem $folders -Recurse -Filter *.log -ErrorAction SilentlyContinue | Get-Content -Tail 40
        throw "NOT TRUE: $what"
    }
    Write-Output "ok: $what"
}
function Wait-For($seconds, $condition) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) { if (& $condition) { return $true }; Start-Sleep -Milliseconds 200 }
    return $false
}
function Running { @(Get-Process Yeddin -ErrorAction SilentlyContinue) }
# By its name, because the message about a crash is a window too.
function Shown { @(Running | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -eq "Yeddin" }).Count -eq 1 }

$certificate = New-SelfSignedCertificate -Type Custom -Subject $publisher -KeyUsage DigitalSignature `
    -CertStoreLocation Cert:\CurrentUser\My -TextExtension "2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}"
Export-Certificate -Cert $certificate -FilePath build/try.cer | Out-Null
Import-Certificate build/try.cer -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null
$signtool = Get-Item "C:\Program Files (x86)\Windows Kits\10\bin\10.*\x64\signtool.exe" | Select-Object -Last 1
Copy-Item $package build/try.msix  # the one for the Store stays unsigned
& $signtool sign /q /fd SHA256 /sha1 $certificate.Thumbprint build/try.msix
Check "the package can be signed" ($LASTEXITCODE -eq 0)

$data = "$env:LOCALAPPDATA\Yeddin"  # as on a computer that never had Yeddin
Remove-Item $data -Recurse -ErrorAction SilentlyContinue
Add-AppxPackage build/try.msix
$installed = Get-AppxPackage $name
Check "it installs" ($null -ne $installed)
$app = "shell:AppsFolder\$($installed.PackageFamilyName)!Yeddin"

Start-Process $app
Check "the window opens" (Wait-For 60 { Shown })
$first = (Running)[0]
Check "from the package" ($first.Path.StartsWith($installed.InstallLocation))
Start-Sleep 3
[void]$first.CloseMainWindow()
Check "closing hides the window" (Wait-For 10 { -not (Shown) })
Start-Sleep 3
Check "and Yeddin stays, beside the clock" (-not $first.HasExited)
$log = Get-ChildItem "$env:LOCALAPPDATA\Packages\$name*" -Recurse -Filter yeddin.log
Check "its log is in the package's own folder" ($null -ne $log)
Check "it leaves updates to the Store" ((Get-Content $log.FullName -Raw) -match "The Microsoft Store updates this copy")
Check "and asks GitHub nothing" ((Get-Content $log.FullName -Raw) -notmatch "GitHub")
Start-Process $app
Check "starting it again shows the first" (Wait-For 30 { Shown })
Check "and starts no second one" (Wait-For 30 { (Running).Count -eq 1 -and (Running)[0].Id -eq $first.Id })

Remove-AppxPackage $installed.PackageFullName
Check "it can be removed while it runs" ($null -eq (Get-AppxPackage $name))
Check "which ends it" (Wait-For 10 { (Running).Count -eq 0 })
Check "and leaves nothing" (Wait-For 10 { -not (Test-Path "$env:LOCALAPPDATA\Packages\$($installed.PackageFamilyName)") })
Check "also no settings and no log" (-not (Test-Path $data))

# Somebody who used 1.1.1 or older, called Gestura then, from GitHub.
New-Item "$env:LOCALAPPDATA\Gestura" -ItemType Directory -Force | Out-Null
'{"version": 1, "camera": {"zoom": 1.5}}' | Set-Content "$env:LOCALAPPDATA\Gestura\settings.json" -Encoding ascii
$before = Get-WinUserLanguageList
Set-WinUserLanguageList fr-FR -Force
Add-AppxPackage build/try.msix
Start-Process $app
Check "it opens beside Gestura's settings" (Wait-For 60 { Shown })
$taken = Get-ChildItem "$env:LOCALAPPDATA\Packages\$name*", "$data*" -Recurse -Filter settings.json -ErrorAction SilentlyContinue
$taken | ForEach-Object { Write-Output $_.FullName }
$log = Get-ChildItem "$env:LOCALAPPDATA\Packages\$name*" -Recurse -Filter yeddin.log
Check "it speaks the language chosen in Windows" (Wait-For 30 { (Get-Content $log.FullName -Raw) -match "The language is Fran" })
Set-WinUserLanguageList $before -Force
Check "and takes them over" (@($taken | Where-Object { (Get-Content $_ -Raw) -match "1\.5" }).Count -eq 1)
Remove-AppxPackage (Get-AppxPackage $name).PackageFullName
Remove-Item "Cert:\LocalMachine\TrustedPeople\$($certificate.Thumbprint)", "Cert:\CurrentUser\My\$($certificate.Thumbprint)"
