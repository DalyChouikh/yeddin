# Opens the recorder's one file the way people do. Windows only, on a computer that is nobody's.
$ErrorActionPreference = "Stop"
$file = (Get-Item dist/Yeddin-recorder.exe).FullName
$pictures = "$PWD\build\recorder"
$desktop = [Environment]::GetFolderPath("Desktop")

function Check($what, $ok) {
    if (-not $ok) { Photo "failed"; throw "NOT TRUE: $what" }
    Write-Output "ok: $what"
}
function Wait-For($seconds, $condition) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) { if (& $condition) { return $true }; Start-Sleep -Milliseconds 200 }
    return $false
}
function Photo($name) {
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $picture = New-Object System.Drawing.Bitmap $screen.Width, $screen.Height
    [System.Drawing.Graphics]::FromImage($picture).CopyFromScreen($screen.Location, [System.Drawing.Point]::Empty, $screen.Size)
    $picture.Save("$pictures\$name.png")
}
function Recorder { Get-Process "Yeddin recorder" -ErrorAction SilentlyContinue | Where-Object MainWindowHandle -NE 0 }
function Traces {
    Get-ChildItem $env:TEMP -Directory -Filter "is-*.tmp" | ForEach-Object FullName
    Get-ChildItem $env:LOCALAPPDATA, $env:APPDATA, $desktop -Filter "*Yeddin*" | ForEach-Object FullName
    Get-ItemProperty HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\* -ErrorAction SilentlyContinue | Where-Object DisplayName -Match "Yeddin" | ForEach-Object DisplayName
}

New-Item $pictures -ItemType Directory -Force | Out-Null
Check "nothing of it is here before" (-not (Traces))

$test = Start-Process $file "/selftest=$pictures" -PassThru
Check "a session with a simulated person ends by itself" ($test.WaitForExit(240000))
Get-Content "$pictures\result.txt", "$pictures\stuck.txt" -ErrorAction SilentlyContinue
Check "without a complaint" ((Get-Content "$pictures\result.txt" -Raw).Trim() -eq "ok")
Check "with a file for each language" (@(Get-ChildItem $pictures -Filter "*.zip").Count -ge 1)

$first = Start-Process $file -PassThru
$began = Get-Date
Check "opened with a double click, its window comes" (Wait-For 90 { Recorder })
Write-Output "after $([int]((Get-Date) - $began).TotalSeconds) s"
Start-Sleep 4
Photo "desktop"
Check "and nothing of the setup is in front of it" (-not (Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and $_.ProcessName -like "Yeddin-recorder*" }))
$second = Start-Process $file -PassThru
Check "a second double click ends by itself" ($second.WaitForExit(20000))
Check "and the first stays open" (@(Recorder).Count -eq 1 -and -not $first.HasExited)
[void](Recorder).CloseMainWindow()
Check "closing it ends everything" ($first.WaitForExit(20000))
Check "and it leaves nothing behind" (-not (Traces))
