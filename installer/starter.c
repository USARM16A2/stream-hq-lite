/* "Stream HQ Lite.exe": opens the app with the Python that came with it. It has no logic of its own, so app updates
   never need a new one. The installer also uses it, with these words and its exit code:
     /open            1 if a copy of the app is running, from any folder
     /busy  FOLDER    1 if the copy in FOLDER is in use
     /quit  FOLDER    closes the running app and waits until FOLDER is free; 1 if that didn't work
     /unlink FOLDER   removes the desktop and Start menu shortcuts that open FOLDER, and no others */
#define COBJMACROS
#include <winsock2.h>
#include <windows.h>
#include <shellapi.h>
#include <shlobj.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>

#define NAME L"Stream HQ Lite"
#define ROOM 2048

static int port(void) {
    wchar_t text[16];
    DWORD n = GetEnvironmentVariableW(L"STREAMHQ_LITE_PORT", text, 16);
    int value = n && n < 16 ? _wtoi(text) : 0;
    return value > 0 && value < 65536 ? value : 18770;
}

/* Asks the app on this computer, and only says yes if it answers as Stream HQ Lite. Gives up after a few seconds. */
static BOOL ask(const char *method, const char *path, const char *expect) {
    BOOL ok = FALSE;
    WSADATA data;
    char text[1024];
    int size, got = 0, n;
    DWORD wait = 3000;
    struct sockaddr_in app = {0};
    SOCKET line;
    if (WSAStartup(MAKEWORD(2, 2), &data)) return FALSE;
    app.sin_family = AF_INET;
    app.sin_port = htons((u_short)port());
    app.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    line = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (line != INVALID_SOCKET) {
        setsockopt(line, SOL_SOCKET, SO_RCVTIMEO, (const char *)&wait, sizeof wait);
        setsockopt(line, SOL_SOCKET, SO_SNDTIMEO, (const char *)&wait, sizeof wait);
        size = snprintf(text, sizeof text, "%s %s HTTP/1.0\r\nHost: 127.0.0.1:%d\r\nX-Stream-HQ: 1\r\nContent-Length: %d\r\n\r\n%s",
                        method, path, port(), strcmp(method, "POST") ? 0 : 2, strcmp(method, "POST") ? "" : "{}");
        if (!connect(line, (struct sockaddr *)&app, sizeof app) && send(line, text, size, 0) == size) {
            while (got < (int)sizeof text - 1 && (n = recv(line, text + got, (int)sizeof text - 1 - got, 0)) > 0) got += n;
            text[got] = 0;
            ok = strstr(text, " 200 ") && strstr(text, expect);
        }
        closesocket(line);
    }
    WSACleanup();
    return ok;
}

static BOOL is_open(void) { return ask("GET", "/ping", "\"Stream HQ Lite\""); }

/* Windows refuses to open a program for writing while it runs. */
static BOOL busy(const wchar_t *folder) {
    wchar_t file[ROOM];
    HANDLE handle;
    _snwprintf(file, ROOM - 1, L"%ls\\runtime\\pythonw.exe", folder);
    file[ROOM - 1] = 0;
    handle = CreateFileW(file, GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING, 0, NULL);
    if (handle != INVALID_HANDLE_VALUE) {
        CloseHandle(handle);
        return FALSE;
    }
    return GetLastError() == ERROR_SHARING_VIOLATION;
}

static int quit(const wchar_t *folder) {
    if (is_open()) ask("POST", "/api/quit", "ok");
    for (int i = 0; i < 120; i++) { /* up to a minute: it saves, and closes a game world it runs */
        if (!busy(folder) && !is_open()) return 0;
        Sleep(500);
    }
    return 1;
}

static void unlink_one(int place, const wchar_t *folder) {
    wchar_t file[MAX_PATH + 32], target[ROOM] = L"";
    IShellLinkW *link = NULL;
    IPersistFile *disk = NULL;
    size_t n = wcslen(folder);
    if (FAILED(SHGetFolderPathW(NULL, place, NULL, 0, file))) return;
    wcscat(file, L"\\" NAME L".lnk");
    if (FAILED(CoCreateInstance(&CLSID_ShellLink, NULL, CLSCTX_INPROC_SERVER, &IID_IShellLinkW, (void **)&link))) return;
    if (SUCCEEDED(IShellLinkW_QueryInterface(link, &IID_IPersistFile, (void **)&disk))) {
        if (SUCCEEDED(IPersistFile_Load(disk, file, STGM_READ))) IShellLinkW_GetPath(link, target, ROOM, NULL, SLGP_RAWPATH);
        IPersistFile_Release(disk);
    }
    IShellLinkW_Release(link);
    if (n && !_wcsnicmp(target, folder, n) && target[n] == L'\\') DeleteFileW(file);
}

static int start(void) {
    wchar_t home[ROOM], program[ROOM], line[ROOM * 2], *cut;
    STARTUPINFOW how = {0};
    PROCESS_INFORMATION made;
    DWORD n = GetModuleFileNameW(NULL, home, ROOM);
    how.cb = sizeof how;
    if (!n || n >= ROOM - 64 || !(cut = wcsrchr(home, L'\\'))) return 1;
    *cut = 0;
    _snwprintf(program, ROOM, L"%ls\\runtime\\pythonw.exe", home);
    _snwprintf(line, ROOM * 2, L"\"%ls\" -I -B \"%ls\\app\\launch.py\"", program, home);
    if (!CreateProcessW(program, line, NULL, NULL, FALSE, 0, NULL, home, &how, &made)) {
        MessageBoxW(NULL, L"Some of the app's files are missing. Run the Stream HQ Lite installer again. Your settings are kept.", NAME, MB_ICONWARNING);
        return 1;
    }
    AllowSetForegroundWindow(made.dwProcessId);
    CloseHandle(made.hThread);
    CloseHandle(made.hProcess);
    return 0;
}

int WINAPI wWinMain(HINSTANCE me, HINSTANCE before, PWSTR text, int show) {
    int count = 0;
    wchar_t **words = CommandLineToArgvW(GetCommandLineW(), &count);
    (void)me; (void)before; (void)text; (void)show;
    if (!words || count < 2) return start();
    if (!wcscmp(words[1], L"/open")) return is_open();
    if (count > 2 && !wcscmp(words[1], L"/busy")) return busy(words[2]);
    if (count > 2 && !wcscmp(words[1], L"/quit")) return quit(words[2]);
    if (count > 2 && !wcscmp(words[1], L"/unlink")) {
        CoInitialize(NULL);
        unlink_one(CSIDL_DESKTOPDIRECTORY, words[2]);
        unlink_one(CSIDL_PROGRAMS, words[2]);
        return 0;
    }
    return start();
}
