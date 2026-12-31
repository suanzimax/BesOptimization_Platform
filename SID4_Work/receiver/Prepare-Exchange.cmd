@echo off
setlocal
title PC-SID4 - Prepare file exchange only
if /I not "%COMPUTERNAME%"=="PC-SID4" (
  echo This setup is only for PC-SID4. Nothing changed.
  pause
  exit /b 1
)
echo This creates C:\DMTransfer\SID4_Exchange.
echo Grants local SID4 and BvSsh_VirtualUsers Modify in this exchange folder only.
echo Does not change Bitvise settings, passwords, firewall or SID4.
set "root=C:\DMTransfer"
set "folder=C:\DMTransfer\SID4_Exchange"
"%SystemRoot%\System32\net.exe" user BvSsh_VirtualUsers >nul || goto fail
"%SystemRoot%\System32\net.exe" user SID4 >nul || goto fail
if not exist "%root%\" mkdir "%root%" || goto fail
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "if ((Get-Item -Force -LiteralPath 'C:\DMTransfer' -ErrorAction Stop).Attributes -band [IO.FileAttributes]::ReparsePoint) { exit 1 }" || goto fail
if not exist "%folder%\" mkdir "%folder%" || goto fail
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "if ((Get-Item -Force -LiteralPath 'C:\DMTransfer\SID4_Exchange' -ErrorAction Stop).Attributes -band [IO.FileAttributes]::ReparsePoint) { exit 1 }" || goto fail
"%SystemRoot%\System32\icacls.exe" "%folder%" /grant "%COMPUTERNAME%\BvSsh_VirtualUsers:(OI)(CI)M" "%COMPUTERNAME%\SID4:(OI)(CI)M" || goto fail
echo Ready. Set the dmtransfer Bitvise root directory to C:\DMTransfer and save.
pause
exit /b 0
:fail
echo Stopped. Check the error above. No account or firewall changes made.
pause
exit /b 1
