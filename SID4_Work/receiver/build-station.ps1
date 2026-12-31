$ErrorActionPreference='Stop'
$refsDir=Join-Path $env:TEMP 'DM-SID4-net35-ref'
$compiler=Join-Path $env:windir 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
$refs=@('mscorlib','System','System.Core','System.Drawing','System.Windows.Forms',
        'UIAutomationClient','UIAutomationTypes','WindowsBase','System.Xml','System.Security') |
    ForEach-Object { '/reference:' + (Get-Item -LiteralPath (Join-Path $refsDir "$_.dll")).FullName }
Push-Location $PSScriptRoot
try {
    $capture='..\replays\station-fixture\first.png'
    $test='..\replays\station-fixture\TEST_ONLY_01.txt'
    if ((Get-FileHash -LiteralPath $capture).Hash -ne 'd42a649a1148fafc7958ba1a19ac864c5227ab7841efa01e371c996b5fd7d992'){throw 'Wrong capture'}
    $resource="/resource:$capture,reference.png"
    $wpf=Join-Path (Split-Path $compiler) 'WPF'
    $wpfRefs=@('UIAutomationClient','UIAutomationTypes','WindowsBase') |
        ForEach-Object { '/reference:' + (Join-Path $wpf "$_.dll") }
    $sources = @('Receiver.cs','Desktop.cs','PreviewCheck.cs','PreviewDialog.cs','Station.cs','MirrorView.cs')
    & $compiler /nologo /noconfig /platform:x86 /target:exe /main:Desktop /define:PREVIEWCHECK,STATION,PREVIEW_FIXTURE /out:StationFixture.exe @wpfRefs /reference:System.dll /reference:System.Core.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll $resource @sources
    if ($LASTEXITCODE -ne 0) {throw 'Fixture compile failed'}
    & .\StationFixture.exe $capture $test .\00102.txt '..\replays\station-fixture\preview-now.png' '..\replays\station-fixture\v2-now.png'
    if ($LASTEXITCODE -ne 0) {throw 'Offline check failed'}
    & $compiler /nologo /noconfig /platform:x86 /target:exe /define:STATION,TEST /reference:System.dll /reference:System.Core.dll /out:StationReplay.exe Receiver.cs Replay.cs
    if ($LASTEXITCODE -ne 0) {throw 'Protocol replay build failed'}
    & $compiler /nologo /noconfig /nostdlib+ /platform:x86 /target:exe /main:Desktop /define:PREVIEWCHECK,STATION /out:SID4_Station.exe @refs $resource @sources
    if ($LASTEXITCODE -ne 0) {throw 'Station build failed'}
    Get-FileHash -LiteralPath 'SID4_Station.exe'
} finally { Pop-Location }
