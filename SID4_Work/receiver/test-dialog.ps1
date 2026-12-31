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
    & $compiler /nologo /noconfig /platform:x86 /target:exe /main:Desktop /define:PREVIEWCHECK,DIALOG_FIXTURE /out:DialogFixture.exe @wpfRefs /reference:System.dll /reference:System.Core.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll $resource Receiver.cs Desktop.cs PreviewDialog.cs PreviewCheck.cs DialogFixture.cs
    if ($LASTEXITCODE -ne 0) {throw 'Dialog fixture compile failed'}
    $testProcess = Start-Process -FilePath (Join-Path $PSScriptRoot 'DialogFixture.exe') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $PSScriptRoot 'dialog-test.log')
    if (!$testProcess.WaitForExit(25000)) { Stop-Process -Id $testProcess.Id; throw 'Dialog fixture timeout' }
    Get-Content .\dialog-test.log
    if ($testProcess.ExitCode -ne 0) {throw 'Dialog check failed'}
} finally { Pop-Location }
