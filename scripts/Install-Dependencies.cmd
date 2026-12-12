@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
set "winget=%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe"
echo 将检查 Git、Pandoc 和 Microsoft Edge WebView2。每项缺失的组件会单独询问。
set "failed=0"
set "installed="
set "nowinget="
where.exe git.exe >nul 2>&1 || call :install Git.Git Git https://git-scm.com/install/windows
where.exe pandoc.exe >nul 2>&1 || call :install JohnMacFarlane.Pandoc Pandoc https://pandoc.org/installing.html
set "key=SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
for %%H in (HKLM HKCU) do (
  for /f "tokens=1,3" %%A in ('reg.exe query "%%H\%key%" /v pv /reg:32 2^>nul') do (
    if /i "%%A"=="pv" if not "%%B"=="" if not "%%B"=="0.0.0.0" goto done
  )
)
call :install Microsoft.EdgeWebView2Runtime "Microsoft Edge WebView2 Runtime" https://developer.microsoft.com/microsoft-edge/webview2/
:done
if "%failed%"=="1" echo 有组件未安装，请按程序目录里的 Windows.txt 手动安装。
if "%failed%"=="0" if not defined installed echo 组件已齐全，可以直接打开 PaperWhip.exe。
if defined installed echo 安装完成后，请保存工作并重新登录 Windows，再打开 PaperWhip.exe。
pause
exit /b %failed%

:install
echo 未检测到 %~2。
if not exist "%winget%" (
  if not defined nowinget echo 没有找到 Windows 程序包管理器 winget，请使用下方官方下载页。
  set "nowinget=1"
  goto manual
)
choice.exe /C YN /M "使用 winget 下载和安装 %~2 吗？"
if not "%errorlevel%"=="1" goto manual
"%winget%" install --exact --source winget --id %1
if not "%errorlevel%"=="0" (
  echo %~2 安装未成功，错误代码 %errorlevel%。
  goto manual
)
set "installed=1"
exit /b 0

:manual
echo %~2 官方下载页 %3
set "failed=1"
exit /b 0
