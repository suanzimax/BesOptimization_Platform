$ErrorActionPreference='Stop'
$refsDir=Join-Path $env:TEMP 'DM-SID4-net35-ref'
$compiler=Join-Path $env:windir 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
$refs=@('mscorlib','System','System.Core','System.Drawing','System.Windows.Forms',
        'UIAutomationClient','UIAutomationTypes','WindowsBase','System.Xml','System.Security') |
    ForEach-Object { '/reference:' + (Get-Item -LiteralPath (Join-Path $refsDir "$_.dll")).FullName }
Push-Location $PSScriptRoot
try {
    $capture='..\replays\station-fixture\first.png'
    if ((Get-FileHash -LiteralPath $capture).Hash -ne 'd42a649a1148fafc7958ba1a19ac864c5227ab7841efa01e371c996b5fd7d992'){throw 'Wrong capture'}
    $resource="/resource:$capture,reference.png"
    $wpf=Join-Path (Split-Path $compiler) 'WPF'
    $wpfRefs=@('UIAutomationClient','UIAutomationTypes','WindowsBase') |
        ForEach-Object { '/reference:' + (Join-Path $wpf "$_.dll") }
    $sources = @('Receiver.cs','Desktop.cs','PreviewCheck.cs','PreviewDialog.cs','LoadClick.cs')
    & $compiler /nologo /noconfig /platform:x86 /target:exe /main:ClickFixture /define:PREVIEWCHECK,LOAD_CLICK_ONLY,LOAD_CLICK_TEST,DIALOG_FIXTURE /out:LoadClickFixture.exe @wpfRefs /reference:System.dll /reference:System.Core.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll $resource @sources LoadClickFixture.cs
    if ($LASTEXITCODE -ne 0) {throw 'Click fixture compile failed'}
    & .\LoadClickFixture.exe
    if ($LASTEXITCODE -ne 0) {throw 'Native chooser check failed'}
    & $compiler /nologo /noconfig /nostdlib+ /platform:x86 /target:winexe /main:Desktop /define:PREVIEWCHECK,LOAD_CLICK_ONLY /out:SID4_LoadClick2.exe @refs $resource @sources
    if ($LASTEXITCODE -ne 0) {throw 'Click-only build failed'}
    $names=[Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes((Resolve-Path 'SID4_LoadClick2.exe'))).Split([char]0)
    foreach ($name in @('Save','Load','Apply','Serve','SetValue','CompletePreviewDialog','FileAction','InvokeOf','Test')) {
        if ($name -cin $names) { throw "Unexpected method $name" }
    }
    if ('ClickAndObserve' -cnotin $names) {throw 'Wrong build'}
    Get-FileHash -LiteralPath 'SID4_LoadClick2.exe'
} finally { Pop-Location }
