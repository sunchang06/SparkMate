Unicode true
RequestExecutionLevel user
!include "MUI2.nsh"
!include "x64.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!define PRODUCT "SparkMate 火花助手"
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\SparkMate"
Name "${PRODUCT}"
OutFile "..\release\SparkMate-Setup-${VERSION}-x64.exe"
InstallDir "$LOCALAPPDATA\Programs\SparkMate"
SetCompressor /SOLID lzma
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "SparkMate"
VIAddVersionKey "FileDescription" "${PRODUCT} 安装程序"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Copyright (c) 2026 sunchang06"
!define MUI_ICON "..\ui\SparkMate.ico"
!define MUI_UNICON "..\ui\SparkMate.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "欢迎安装 SparkMate 火花助手"
!define MUI_WELCOMEPAGE_TEXT "将在当前 Windows 用户下安装 SparkMate ${VERSION}。$\r$\n$\r$\n请先退出正在运行的助手。安装和升级会保留本机的登录资料、任务和预设。$\r$\n$\r$\n首次从源码版迁移时，可从开始菜单打开“选择原数据目录”。使用本软件需要 Microsoft Edge WebView2 运行时。"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\SparkMate.exe"
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!define MUI_FINISHPAGE_RUN_TEXT "启动 SparkMate"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Var ExtractOnly
!macro CheckRunning
  System::Call 'kernel32::OpenMutexW(i 0x100000, i 0, w "Local\SparkMateDailyV2") p.r0'
  ${If} $0 != 0
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_OK|MB_ICONEXCLAMATION "SparkMate 正在运行。请先正常退出火花助手，再重试。" /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
!macroend

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP|MB_OK "请使用 64 位 Windows 系统。" /SD IDOK
    Abort
  ${EndIf}
  StrCpy $ExtractOnly 0
  ${If} ${Silent}
    ${GetParameters} $R0
    ClearErrors
    ${GetOptions} $R0 "/EXTRACT" $R1
    ${IfNot} ${Errors}
      StrCpy $ExtractOnly 1
      Return
    ${EndIf}
  ${EndIf}
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\SparkMate"
  !insertmacro CheckRunning
FunctionEnd

Function un.onInit
  !insertmacro CheckRunning
FunctionEnd

Section "SparkMate"
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File /r "..\dist\SparkMate\*.*"
  ${If} $ExtractOnly == 1
    Return
  ${EndIf}
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\SparkMate"
  CreateShortCut "$SMPROGRAMS\SparkMate\SparkMate.lnk" "$INSTDIR\SparkMate.exe"
  CreateShortCut "$SMPROGRAMS\SparkMate\选择原数据目录.lnk" "$INSTDIR\SparkMate.exe" "--select-profile"
  CreateShortCut "$DESKTOP\SparkMate 火花助手.lnk" "$INSTDIR\SparkMate.exe"
  WriteRegStr HKCU "${UNKEY}" "DisplayName" "${PRODUCT}"
  WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNKEY}" "Publisher" "sunchang06"
  WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\SparkMate.exe"
  WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNKEY}" "URLInfoAbout" "https://sunchang06.github.io/SparkMate/"
  WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${UNKEY}" "EstimatedSize" "$0"
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$SMPROGRAMS\SparkMate\SparkMate.lnk"
  Delete "$SMPROGRAMS\SparkMate\选择原数据目录.lnk"
  RMDir "$SMPROGRAMS\SparkMate"
  Delete "$DESKTOP\SparkMate 火花助手.lnk"
  DeleteRegKey HKCU "${UNKEY}"
  !include "..\build\uninstall.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
