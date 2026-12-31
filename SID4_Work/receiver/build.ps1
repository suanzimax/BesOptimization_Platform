$ErrorActionPreference='Stop'
$refsDir=Join-Path $env:TEMP 'DM-SID4-net35-ref'
$compiler=Join-Path $env:windir 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
$refs=@('mscorlib','System','System.Core','System.Drawing','System.Windows.Forms',
        'UIAutomationClient','UIAutomationTypes','WindowsBase','System.Xml','System.Security') |
    ForEach-Object { '/reference:' + (Get-Item -LiteralPath (Join-Path $refsDir "$_.dll")).FullName }
Push-Location $PSScriptRoot
try {
    & $compiler /nologo /noconfig /nostdlib+ /platform:x86 /target:exe /out:SID4_Receiver.exe @refs Receiver.cs Desktop.cs
    if ($LASTEXITCODE -ne 0) {throw 'Build failed'}
    & $compiler /nologo /noconfig /platform:x86 /target:exe /define:TEST /reference:System.dll /reference:System.Core.dll /out:Replay.exe Receiver.cs Replay.cs
    if ($LASTEXITCODE -ne 0) {throw 'Test build failed'}
    Copy-Item -LiteralPath '..\BO\00102.txt' -Destination '.\00102.txt'
    Get-FileHash -LiteralPath 'SID4_Receiver.exe','Replay.exe','00102.txt' | Format-Table Hash,Path
} finally { Pop-Location }
