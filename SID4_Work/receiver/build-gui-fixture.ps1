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
    & $compiler /nologo /noconfig /platform:x86 /target:exe /main:GuiFixture /define:LOCAL_E2E,TEST,STATION,DIALOG_FIXTURE,PREVIEWCHECK,PREVIEW_FIXTURE /out:GuiFixture.exe @wpfRefs /reference:System.dll /reference:System.Core.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll $resource Receiver.cs Desktop.cs Station.cs PreviewDialog.cs PreviewCheck.cs GuiFixture.cs
    if ($LASTEXITCODE -ne 0) {throw 'Local GUI fixture compile failed'}
} finally { Pop-Location }
