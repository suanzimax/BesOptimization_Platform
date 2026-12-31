#define UNICODE
#define _UNICODE
#define WINVER 0x0601
#undef _WIN32_WINNT
#define _WIN32_WINNT 0x0601
#include <windows.h>
#include <commdlg.h>
#include <shellapi.h>
#include <wchar.h>
#include "profile.h"

enum { SNAP=101, CHOOSE };
static HWND statusLine, fileLine, heading, details;
static HFONT font;
static int scale=96;
static int px(int i){ return MulDiv(i,scale,96); }
static HWND item(HWND parent, LPCWSTR kind, LPCWSTR title, DWORD style, int id,
                 int x, int y, int w, int h) {
    HWND c=CreateWindowW(kind,title,WS_VISIBLE|WS_CHILD|style,px(x),px(y),px(w),px(h),
                         parent,(HMENU)(INT_PTR)id,GetModuleHandleW(NULL),NULL);
    SendMessageW(c,WM_SETFONT,(WPARAM)font,TRUE); /* own child only */
    return c;
}
static void snapshot(void) {
    /* Exact top-level titles only, never click or send messages to SID4. */
    int mainWin=FindWindowW(NULL,L"SID4")!=NULL;
    int mirror=FindWindowW(NULL,L"Mirror Control Window")!=NULL;
    SetWindowTextW(statusLine,mainWin?
        (mirror?L"SID4   found         Mirror Control Window   found":L"SID4   found         Mirror Control Window   not matched"):
        (mirror?L"SID4   not matched    Mirror Control Window   found":L"SID4   not matched    Mirror Control Window   not matched"));
}
static void examine(const wchar_t *path);
static void checkFile(HWND parent) {
    wchar_t path[MAX_PATH]={0};
    OPENFILENAMEW of={0};
    of.lStructSize=sizeof(of); of.hwndOwner=parent; of.lpstrFile=path;
    of.nMaxFile=MAX_PATH; of.lpstrFilter=L"SID4 TXT (*.txt)\0*.txt\0\0";
    of.lpstrTitle=L"Select a previous SID4 file for read-only inspection";
    of.Flags=OFN_FILEMUSTEXIST|OFN_PATHMUSTEXIST|OFN_NOCHANGEDIR|OFN_DONTADDTORECENT|
             OFN_HIDEREADONLY|OFN_NODEREFERENCELINKS|OFN_EXPLORER|OFN_NONETWORKBUTTON;
    if(!GetOpenFileNameW(&of)) return;
    examine(path);
}
static void examine(const wchar_t *path) {
    const wchar_t *name=path;
    for (const wchar_t *p=path;*p;p++) if (*p==L'\\') name=p+1;
    SetWindowTextW(fileLine,name);
    SetWindowTextW(heading,L"Not checked");
    SetWindowTextW(details,L"Select a regular TXT on a local disk or USB drive.");
    size_t len=wcslen(path);
    if(len<7 || path[1]!=L':' || path[2]!=L'\\' || wcschr(path+2,L':') || lstrcmpiW(path+len-4,L".txt"))return;
    wchar_t drive[]={path[0],L':',L'\\',0};
    UINT kind=GetDriveTypeW(drive);
    if(kind!=DRIVE_FIXED && kind!=DRIVE_REMOVABLE)return;
    DWORD attr=GetFileAttributesW(path);
    if(attr==INVALID_FILE_ATTRIBUTES || (attr&(FILE_ATTRIBUTE_REPARSE_POINT|FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_OFFLINE)))return;
    static unsigned char bytes[4097]; DWORD n=0;
    HANDLE f=CreateFileW(path,GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,
                         NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    if(f==INVALID_HANDLE_VALUE) {SetWindowTextW(details,L"Cannot read this file. Check access permissions.");return;}
    BOOL readOK=ReadFile(f,bytes,sizeof(bytes),&n,NULL);
    CloseHandle(f);
    if(!readOK || !n || n>4096){SetWindowTextW(details,L"Empty file, read failure or file over 4096 bytes.");return;}
    Values v;
    Layout layout=check_profile(bytes,n,&v);
    static const wchar_t *desc[]={
        L"BOM, non-ASCII text or an extra control character.",
        L"Expected 52 integers separated by 51 tabs.",
        L"Check integer syntax, spaces, decimals or empty fields.",
        L"Check two-line layout, metadata label, tabs and line endings.",
        L"Check date, AM/PM time and trailing characters.",
        L"52 tab-separated integers. Set-up timestamp. LF at both line ends.",
        L"52 integers. Applied voltages timestamp. CRLF separator. Reference layout only."
    };
    const wchar_t *result=L"Unknown layout - review file";
    if(layout>=SETUP) result=v.over_limit?L"Over the original software limit (+/-17000). Review file.":
      (layout==SETUP?L"Layout matches historical Set-up files":L"Reference layout matches 00102.txt");
    SetWindowTextW(heading,result); SetWindowTextW(details,desc[layout]);
}
static LRESULT CALLBACK proc(HWND w,UINT msg,WPARAM wp,LPARAM lp) {
    if(msg==WM_CREATE) {
        font=CreateFontW(-px(16),0,0,0,FW_NORMAL,0,0,0,DEFAULT_CHARSET,0,0,CLEARTYPE_QUALITY,0,L"Segoe UI");
        item(w,L"STATIC",L"01    Window titles",0,0,20,21,300,27);
        item(w,L"BUTTON",L"Check windows",BS_PUSHBUTTON,SNAP,425,14,155,36);
        statusLine=item(w,L"STATIC",L"",0,0,20,64,555,30);
        item(w,L"STATIC",L"02    Profile format",0,0,20,117,300,27);
        item(w,L"BUTTON",L"Check TXT",BS_PUSHBUTTON,CHOOSE,425,110,155,36);
        fileLine=item(w,L"STATIC",L"No file selected",SS_ENDELLIPSIS|SS_NOPREFIX,0,20,163,555,30);
        heading=item(w,L"STATIC",L"Choose a previous SID4 voltage file.",0,0,20,204,555,35);
        details=item(w,L"STATIC",L"Works offline. No mirror connection required.",0,0,20,244,555,65);
        item(w,L"STATIC",L"Read only. No baseline or hardware check. No Load or Apply.",0,0,20,319,560,46);
        snapshot();return 0;
    }
    if(msg==WM_COMMAND){
        if(LOWORD(wp)==SNAP)snapshot();
        if(LOWORD(wp)==CHOOSE)checkFile(w);
        return 0;
    }
    if(msg==WM_DESTROY){PostQuitMessage(0);return 0;}
    return DefWindowProcW(w,msg,wp,lp);
}
int WINAPI WinMain(HINSTANCE h,HINSTANCE prev,LPSTR cmd,int show){
    (void)prev;(void)cmd;
    SetProcessDPIAware();
    HDC dc=GetDC(NULL);scale=GetDeviceCaps(dc,LOGPIXELSY);ReleaseDC(NULL,dc);
    WNDCLASSW wc={0};
    wc.lpfnWndProc=proc;wc.hInstance=h;wc.hCursor=LoadCursor(NULL,IDC_ARROW);
    wc.hbrBackground=(HBRUSH)(COLOR_BTNFACE+1);wc.lpszClassName=L"SID4ReadOnlyCheck";
    if(!RegisterClassW(&wc))return 1;
    DWORD style=WS_CAPTION|WS_SYSMENU|WS_MINIMIZEBOX;
    RECT r={0,0,px(606),px(370)};AdjustWindowRect(&r,style,FALSE);
    HWND w=CreateWindowW(wc.lpszClassName,L"SID4 Check    |    Read only",style,
        CW_USEDEFAULT,CW_USEDEFAULT,r.right-r.left,r.bottom-r.top,NULL,NULL,h,NULL);
    if(!w)return 2;
    int argc=0;
    LPWSTR *args=CommandLineToArgvW(GetCommandLineW(),&argc);
    if(args && argc==2) examine(args[1]);
    if(args) LocalFree(args);
    ShowWindow(w,show);
    MSG msg;
    while(GetMessageW(&msg,NULL,0,0)>0){TranslateMessage(&msg);DispatchMessageW(&msg);}
    if(font)DeleteObject(font);
    return 0;
}

#ifdef SID4_NATIVE_ENTRY
void start(void) {
    ExitProcess((UINT)WinMain(GetModuleHandleW(NULL),NULL,NULL,SW_SHOWDEFAULT));
}
#endif
