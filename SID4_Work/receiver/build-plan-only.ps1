# Build a preview-only viewer for one transferred field plan. No command receiver.
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^field-[a-f0-9]{12}$')][string]$Tag,
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{32}$')][string]$Job
)
$ErrorActionPreference='Stop'
$refsDir=Join-Path $env:TEMP 'DM-SID4-net35-ref'
$compiler=Join-Path $env:windir 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
$refs=@('mscorlib','System','System.Core','System.Drawing','System.Windows.Forms',
        'UIAutomationClient','UIAutomationTypes','WindowsBase','System.Xml','System.Security') |
    ForEach-Object { '/reference:' + (Get-Item -LiteralPath (Join-Path $refsDir "$_.dll")).FullName }
Push-Location $PSScriptRoot
$pin=Join-Path $env:TEMP ("plan-"+[guid]::NewGuid().ToString("N")+".cs")
try {
    $capture='..\replays\station-fixture\first.png'
    if ((Get-FileHash -LiteralPath $capture).Hash -ne 'd42a649a1148fafc7958ba1a19ac864c5227ab7841efa01e371c996b5fd7d992'){throw 'Wrong capture'}
    $path=Join-Path '..\web_sessions' $Tag
    $test=Join-Path $path "$Job.txt"
    $receipt=Get-Content -LiteralPath (Join-Path $path "$Job.transfer") -Raw | ConvertFrom-Json
    $mode=Get-Content -LiteralPath (Join-Path $path "settings.json") -Raw | ConvertFrom-Json
    $sha=(Get-FileHash -LiteralPath $test).Hash.ToLowerInvariant()
    if ($mode.mode -ne 'field' -or $receipt.name -cne "PLAN_$Job.txt" -or $receipt.sha256 -cne $sha) {throw 'Field receipt mismatch'}
    ('sealed partial class Desktop { const string testFile="PLAN_'+$Job+'.txt"; const string digest="'+$sha+'"; }') |
        Set-Content -LiteralPath $pin -Encoding Ascii
    $resource="/resource:$capture,reference.png"
    $wpf=Join-Path (Split-Path $compiler) 'WPF'
    $wpfRefs=@('UIAutomationClient','UIAutomationTypes','WindowsBase') |
        ForEach-Object { '/reference:' + (Join-Path $wpf "$_.dll") }
    $sources = @('Receiver.cs','Desktop.cs','PreviewCheck.cs','PreviewDialog.cs','PlanOnly.cs','MirrorView.cs',$pin)
    & $compiler /nologo /noconfig /platform:x86 /target:exe /main:Desktop /define:PREVIEWCHECK,PLAN_ONLY,PREVIEW_FIXTURE /out:PlanFixture.exe @wpfRefs /reference:System.dll /reference:System.Core.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll $resource @sources
    if ($LASTEXITCODE -ne 0) {throw 'Plan fixture compile failed'}
    $images=Split-Path $capture
    & .\PlanFixture.exe $capture $test .\00102.txt "$images\preview-now.png" "$images\v2-now.png"
    if ($LASTEXITCODE -ne 0) {throw 'Input verification failed'}
    & $compiler /nologo /noconfig /nostdlib+ /platform:x86 /target:winexe /main:Desktop /define:PREVIEWCHECK,PLAN_ONLY /out:SID4_PlanCheck.exe @refs $resource @sources
    if ($LASTEXITCODE -ne 0) {throw 'Plan-only build failed'}
    Get-FileHash -LiteralPath 'SID4_PlanCheck.exe'
} finally {
    if(Test-Path -LiteralPath $pin){Remove-Item -LiteralPath $pin}
    Pop-Location
}
