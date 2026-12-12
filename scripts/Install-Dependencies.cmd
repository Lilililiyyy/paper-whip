@echo off
setlocal
chcp 65001 >nul
set "winget=%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe"
if not exist "%winget%" (
  echo 没有找到 Windows 程序包管理器。请按 Windows.txt 的说明手动安装。
  pause
  exit /b 1
)
echo 将检查 Git、Pandoc 和 Microsoft Edge WebView2。每项缺失的组件会单独询问。
set "failed=0"
where.exe git.exe >nul 2>&1 || call :install Git.Git
where.exe pandoc.exe >nul 2>&1 || call :install JohnMacFarlane.Pandoc
set "key=SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
reg.exe query "HKLM\%key%" /v pv /reg:32 >nul 2>&1 && goto done
reg.exe query "HKCU\%key%" /v pv /reg:32 >nul 2>&1 && goto done
call :install Microsoft.EdgeWebView2Runtime
:done
if "%failed%"=="1" echo 有组件未安装，请按 Windows.txt 手动安装。
echo 如已安装新组件，请保存工作并重新登录 Windows，再打开 PaperWhip.exe。
pause
exit /b %failed%

:install
choice.exe /C YN /M "使用 winget 下载和安装 %1 吗？"
if not "%errorlevel%"=="1" (
  set "failed=1"
  exit /b 0
)
"%winget%" install --exact --source winget --id %1
if errorlevel 1 set "failed=1"
exit /b 0
