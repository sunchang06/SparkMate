Unicode true
RequestExecutionLevel user
!include "MUI2.nsh"
!include "x64.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "nsDialogs.nsh"
!define PRODUCT "SparkMate 火花助手"
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\SparkMate"
!define DEFAULT_DIR "$LOCALAPPDATA\Programs\SparkMate"
!define STATE_DIR "$LOCALAPPDATA\SparkMate"
!define LOCATION_FILE "${STATE_DIR}\install-location.txt"
Name "${PRODUCT}"
OutFile "..\release\SparkMate-Setup-${VERSION}-x64.exe"
InstallDir "${DEFAULT_DIR}"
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
!define MUI_DIRECTORYPAGE_TEXT_TOP "请选择 SparkMate 的安装位置。可以直接输入路径，或点击“浏览”选择文件夹。请使用当前用户可写的空目录或原安装目录。"
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE ValidateDirectory
!insertmacro MUI_PAGE_DIRECTORY
Page custom OptionsPage OptionsLeave
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\SparkMate.exe"
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!define MUI_FINISHPAGE_RUN_TEXT "启动 SparkMate"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Var ExtractOnly
Var PreviousDir
Var DesktopChoice
Var DesktopControl
Var IconHandle
Var DirectoryIssue
!define APP_ICON "$INSTDIR\_internal\ui\SparkMate.ico"
!define DESKTOP_LINK "$DESKTOP\SparkMate 火花助手.lnk"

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
      ClearErrors
      ${GetOptions} $R0 "/WITHUNINSTALLER" $R1
      ${IfNot} ${Errors}
        StrCpy $ExtractOnly 2
      ${EndIf}
      Return
    ${EndIf}
  ${EndIf}
  SetShellVarContext current
  ReadRegStr $PreviousDir HKCU "${UNKEY}" "InstallLocation"
  ; A per-user location record also works when Windows restricts uninstall registration.
  ${If} ${FileExists} "${LOCATION_FILE}"
    FileOpen $0 "${LOCATION_FILE}" r
    FileReadUTF16LE $0 $1
    FileClose $0
    ${If} ${FileExists} "$1\SparkMate.exe"
    ${AndIf} ${FileExists} "$1\Uninstall.exe"
      StrCpy $PreviousDir $1
    ${EndIf}
  ${EndIf}
  ${If} $PreviousDir == ""
  ${AndIf} ${FileExists} "${DEFAULT_DIR}\SparkMate.exe"
  ${AndIf} ${FileExists} "${DEFAULT_DIR}\Uninstall.exe"
    StrCpy $PreviousDir "${DEFAULT_DIR}"
  ${EndIf}
  ${If} $PreviousDir != ""
  ${AndIf} $INSTDIR == "${DEFAULT_DIR}"
    System::Call 'kernel32::GetCommandLineW() w.r0'
    System::Call 'shlwapi::StrStrIW(w r0, w " /D=") p.r1'
    ${If} $1 == 0
      StrCpy $INSTDIR $PreviousDir
    ${EndIf}
  ${EndIf}
  StrCpy $DesktopChoice ${BST_CHECKED}
  ${If} $PreviousDir != ""
    ${IfNot} ${FileExists} "${DESKTOP_LINK}"
      StrCpy $DesktopChoice ${BST_UNCHECKED}
    ${EndIf}
  ${EndIf}
  ${If} ${Silent}
    ClearErrors
    ${GetOptions} $R0 "/NODESKTOP" $R1
    ${IfNot} ${Errors}
      StrCpy $DesktopChoice ${BST_UNCHECKED}
    ${EndIf}
    ClearErrors
    ${GetOptions} $R0 "/DESKTOP" $R1
    ${IfNot} ${Errors}
      StrCpy $DesktopChoice ${BST_CHECKED}
    ${EndIf}
  ${EndIf}
  !insertmacro CheckRunning
FunctionEnd

Function InspectDirectory
  StrCpy $DirectoryIssue ""
  ; The NSIS GetFullPathName instruction can fail on a folder not yet created.
  System::Call 'kernel32::GetFullPathNameW(w "$INSTDIR", i ${NSIS_MAX_STRLEN}, w .r0, p 0) i.r1'
  ${If} $1 == 0
  ${OrIf} $1 >= ${NSIS_MAX_STRLEN}
  ${OrIf} $INSTDIR == ""
    StrCpy $DirectoryIssue "请输入有效的安装路径。"
    Return
  ${EndIf}
  StrCpy $INSTDIR $0
  ${GetRoot} "$INSTDIR" $1
  ${If} $INSTDIR == $1
  ${OrIf} $INSTDIR == "$1\"
    StrCpy $DirectoryIssue "请使用专门的安装文件夹，不能直接安装在磁盘根目录。"
    Return
  ${EndIf}
  StrLen $0 $INSTDIR
  ${If} $0 > 185
    StrCpy $DirectoryIssue "安装路径过长，请选择更短的路径以便写入运行库。"
    Return
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\*.*"
    System::Call 'shlwapi::PathIsDirectoryEmptyW(w "$INSTDIR") i.r0'
    ${If} $0 == 0
      ${IfNot} ${FileExists} "$INSTDIR\SparkMate.exe"
      ${OrIfNot} ${FileExists} "$INSTDIR\Uninstall.exe"
      ${OrIfNot} ${FileExists} "${APP_ICON}"
        StrCpy $DirectoryIssue "这个目录已有其他文件。请选择一个空文件夹，或选择原 SparkMate 安装目录。"
        Return
      ${EndIf}
    ${EndIf}
  ${EndIf}
FunctionEnd

Function ValidateDirectory
  Call InspectDirectory
  ${If} $DirectoryIssue != ""
    MessageBox MB_OK|MB_ICONEXCLAMATION "$DirectoryIssue"
    Abort
  ${EndIf}
FunctionEnd

Function OnDesktopChange
  Pop $0
  ${NSD_GetState} $DesktopControl $DesktopChoice
FunctionEnd

Function OptionsPage
  !insertmacro MUI_HEADER_TEXT "安装选项" "确认安装位置，并选择是否创建桌面快捷方式。"
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateIcon} 1u 4u 24u 24u ""
  Pop $0
  ${NSD_SetIconFromInstaller} $0 $IconHandle
  ${NSD_CreateLabel} 32u 6u 255u 14u "SparkMate 火花助手　v${VERSION}"
  Pop $0
  ${NSD_CreateLabel} 32u 21u 255u 12u "仅为当前 Windows 用户安装"
  Pop $0
  ${NSD_CreateLabel} 1u 45u 290u 12u "安装位置"
  Pop $0
  ${NSD_CreateText} 1u 60u 294u 16u "$INSTDIR"
  Pop $0
  SendMessage $0 ${EM_SETREADONLY} 1 0
  ${NSD_CreateCheckBox} 1u 88u 294u 16u "在桌面创建 SparkMate 快捷方式"
  Pop $DesktopControl
  ${NSD_SetState} $DesktopControl $DesktopChoice
  ${NSD_OnClick} $DesktopControl OnDesktopChange
  ${NSD_CreateLabel} 1u 111u 294u 31u "可以随时从开始菜单打开 SparkMate。取消勾选会移除旧版创建的桌面快捷方式，登录资料和任务会保留。"
  Pop $0
  nsDialogs::Show
  ${NSD_FreeIcon} $IconHandle
FunctionEnd

Function OptionsLeave
  ${NSD_GetState} $DesktopControl $DesktopChoice
FunctionEnd

Function un.onInit
  !insertmacro CheckRunning
FunctionEnd

Section "SparkMate"
  SetShellVarContext current
  ${If} $ExtractOnly == 0
    !insertmacro CheckRunning
    Call InspectDirectory
    ${If} $DirectoryIssue != ""
      MessageBox MB_ICONSTOP|MB_OK "$DirectoryIssue" /SD IDOK
      SetErrorLevel 3
      Abort
    ${EndIf}
  ${EndIf}
  ClearErrors
  SetOutPath "$INSTDIR"
  ${If} ${Errors}
    MessageBox MB_ICONSTOP|MB_OK "无法写入所选目录，请选择当前用户可写的文件夹。" /SD IDOK
    SetErrorLevel 4
    Abort
  ${EndIf}
  SetOverwrite on
  ClearErrors
  File /r "..\dist\SparkMate\*.*"
  ${If} ${Errors}
    SetErrorLevel 5
    Abort
  ${EndIf}
  ${If} $ExtractOnly == 1
    Return
  ${EndIf}
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  ${If} $ExtractOnly == 2
    Return
  ${EndIf}
  CreateDirectory "${STATE_DIR}"
  FileOpen $0 "${LOCATION_FILE}" w
  FileWriteUTF16LE $0 "$INSTDIR"
  FileClose $0
  CreateDirectory "$SMPROGRAMS\SparkMate"
  CreateShortCut "$SMPROGRAMS\SparkMate\SparkMate.lnk" "$INSTDIR\SparkMate.exe" "" "${APP_ICON}" 0
  CreateShortCut "$SMPROGRAMS\SparkMate\选择原数据目录.lnk" "$INSTDIR\SparkMate.exe" "--select-profile" "${APP_ICON}" 0
  ${If} $DesktopChoice == ${BST_CHECKED}
    CreateShortCut "${DESKTOP_LINK}" "$INSTDIR\SparkMate.exe" "" "${APP_ICON}" 0
  ${ElseIf} $PreviousDir != ""
    Delete "${DESKTOP_LINK}"
  ${EndIf}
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
  ReadRegStr $0 HKCU "${UNKEY}" "InstallLocation"
  ${If} $0 != $INSTDIR
    CreateShortCut "$SMPROGRAMS\SparkMate\卸载 SparkMate.lnk" "$INSTDIR\Uninstall.exe" "" "${APP_ICON}" 0
  ${Else}
    Delete "$SMPROGRAMS\SparkMate\卸载 SparkMate.lnk"
  ${EndIf}
  ; On relocation remove only previously installed files. Never recurse into user folders.
  ${If} $PreviousDir != ""
  ${AndIf} $PreviousDir != $INSTDIR
  ${AndIf} ${FileExists} "$PreviousDir\SparkMate.exe"
  ${AndIf} ${FileExists} "$PreviousDir\Uninstall.exe"
  ${AndIf} ${FileExists} "$PreviousDir\_internal\ui\SparkMate.ico"
  ${AndIf} ${FileExists} "$PreviousDir\_internal\docs\feed.json"
    ; Skip cleanup if both paths resolve to the same folder through an alias.
    ClearErrors
    GetTempFileName $1 "$INSTDIR"
    ${IfNot} ${Errors}
      ${GetFileName} "$1" $2
      ${IfNot} ${FileExists} "$PreviousDir\$2"
        Push $INSTDIR
        StrCpy $INSTDIR $PreviousDir
        !include "..\build\uninstall.nsh"
        Delete "$INSTDIR\Uninstall.exe"
        RMDir "$INSTDIR"
        Pop $INSTDIR
      ${EndIf}
      Delete "$1"
    ${EndIf}
  ${EndIf}
  System::Call 'shell32::SHChangeNotify(i 0x8000000, i 0, p 0, p 0)'
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$SMPROGRAMS\SparkMate\SparkMate.lnk"
  Delete "$SMPROGRAMS\SparkMate\选择原数据目录.lnk"
  Delete "$SMPROGRAMS\SparkMate\卸载 SparkMate.lnk"
  RMDir "$SMPROGRAMS\SparkMate"
  Delete "${DESKTOP_LINK}"
  Delete "${LOCATION_FILE}"
  RMDir "${STATE_DIR}"
  DeleteRegKey HKCU "${UNKEY}"
  !include "..\build\uninstall.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
