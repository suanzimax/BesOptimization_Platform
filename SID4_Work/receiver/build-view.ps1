$ErrorActionPreference='Stop'
$refsDir=Join-Path $env:TEMP 'DM-SID4-net35-ref'
$compiler=Join-Path $env:windir 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
$refs=@('mscorlib','System','System.Core','System.Drawing','UIAutomationClient','UIAutomationTypes','WindowsBase','System.Xml') |
    ForEach-Object { '/reference:' + (Get-Item -LiteralPath (Join-Path $refsDir "$_.dll")).FullName }
Push-Location $PSScriptRoot
try {
    & $compiler /nologo /noconfig /nostdlib+ /platform:x86 /target:exe /out:SID4_View.exe @refs MirrorView.cs
    if ($LASTEXITCODE -ne 0) {throw 'View build failed'}
    Get-FileHash -LiteralPath 'SID4_View.exe'
} finally { Pop-Location }
