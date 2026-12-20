/* HyperBowl patchers: add (or remove) one patch in Hyperbowl_unpacked.exe. build.sh builds one exe per patch
 * (-DPATCH=PATCH_SEAMLESS_CAMERA or PATCH_XINPUT) and one with all of them (-DPATCH=PATCH_ALL); see
 * tools/hbtools/exe_patch.py for what each one does.
 *
 * Usage: put the patcher next to Hyperbowl_unpacked.exe and run it, drag the exe onto it, or run
 *     <patcher>.exe [path\to\Hyperbowl_unpacked.exe] [/yes] [/quiet]
 * /yes answers Yes to the question, /quiet shows no windows (result in the exit code: 0 done, 1 cancelled,
 * 2 error). The exe must be the original (SHA-256 checked) apart from the known patches, which are left as they
 * are, so the patches combine. A copy of the original is kept as Hyperbowl_unpacked.original.exe. Run the
 * patcher again to remove its patch.
 *
 * Freestanding Win32 (no C runtime, no Windows headers): built by build.sh with clang + lld-link.
 */
#include "patch_data.h"

#define PATCH_ALL (-1)
#ifndef PATCH
#define PATCH PATCH_SEAMLESS_CAMERA
#endif

typedef unsigned short wchar;
typedef void *HANDLE;
typedef unsigned long DWORD;
typedef int BOOL;
#define WINAPI __attribute__((stdcall))
#define IMPORT __declspec(dllimport)

IMPORT HANDLE WINAPI CreateFileW(const wchar *, DWORD, DWORD, void *, DWORD, DWORD, HANDLE);
IMPORT BOOL WINAPI ReadFile(HANDLE, void *, DWORD, DWORD *, void *);
IMPORT BOOL WINAPI WriteFile(HANDLE, const void *, DWORD, DWORD *, void *);
IMPORT BOOL WINAPI FlushFileBuffers(HANDLE);
IMPORT BOOL WINAPI CloseHandle(HANDLE);
IMPORT DWORD WINAPI GetFileSize(HANDLE, DWORD *);
IMPORT DWORD WINAPI GetFileAttributesW(const wchar *);
IMPORT DWORD WINAPI GetModuleFileNameW(HANDLE, wchar *, DWORD);
IMPORT BOOL WINAPI MoveFileExW(const wchar *, const wchar *, DWORD);
IMPORT BOOL WINAPI DeleteFileW(const wchar *);
IMPORT void *WINAPI VirtualAlloc(void *, DWORD, DWORD, DWORD);
IMPORT wchar *WINAPI GetCommandLineW(void);
IMPORT __attribute__((noreturn)) void WINAPI ExitProcess(unsigned);
IMPORT int WINAPI MessageBoxW(HANDLE, const wchar *, const wchar *, unsigned);
IMPORT wchar **WINAPI CommandLineToArgvW(const wchar *, int *);

#define GENERIC_READ 0x80000000u
#define GENERIC_WRITE 0x40000000u
#define FILE_SHARE_READ 1u
#define CREATE_ALWAYS 2u
#define CREATE_NEW 1u
#define OPEN_EXISTING 3u
#define INVALID ((HANDLE)(long)-1)
#define NO_FILE 0xFFFFFFFFu
#define MB_OK 0u
#define MB_YESNO 4u
#define MB_ICONERROR 0x10u
#define MB_ICONQUESTION 0x20u
#define MB_ICONINFO 0x40u
#define IDYES 6
#define MOVEFILE_REPLACE_EXISTING 1u
#define MOVEFILE_WRITE_THROUGH 8u

#define PATH_MAX_CHARS 1024
#if PATCH == PATCH_SEAMLESS_CAMERA
static const wchar TITLE[] = u"HyperBowl Seamless Camera Patcher";
static const wchar ASK_ON[] =
    u"Patch HyperBowl for seamless camera turning?\n\n"
    u"On stages where the camera turns with the ball, it will keep turning smoothly all the way round instead of "
    u"swinging back when the ball heads backwards. Other stages play as before.\n\n"
    u"A copy of the original is kept as Hyperbowl_unpacked.original.exe.";
static const wchar ASK_OFF[] = u"This HyperBowl already has seamless camera turning.\n\nRemove the patch?";
static const wchar DONE_ON[] = u"Done. Seamless camera turning is on.\n\nRun the patcher again to remove it.";
static const wchar DONE_OFF[] = u"Done. Seamless camera turning is removed.";
static const wchar ASK_UPDATE[] = u"This HyperBowl has an older seamless camera patch.\n\nUpdate it to this version?";
static const wchar DONE_UPDATE[] = u"Done. Seamless camera turning is updated.";
#elif PATCH == PATCH_XINPUT
static const wchar TITLE[] = u"HyperBowl Controller Patcher";
static const wchar ASK_ON[] =
    u"Patch HyperBowl for controller support?\n\n"
    u"The left stick of an Xbox-style (XInput) controller will roll the ball, like the trackball or mouse. "
    u"The mouse keeps working, and without a controller nothing changes.\n\n"
    u"A copy of the original is kept as Hyperbowl_unpacked.original.exe.";
static const wchar ASK_OFF[] = u"This HyperBowl already has controller support.\n\nRemove the patch?";
static const wchar DONE_ON[] = u"Done. Controller support is on: the left stick rolls the ball.\n\n"
                               u"Run the patcher again to remove it.";
static const wchar DONE_OFF[] = u"Done. Controller support is removed.";
static const wchar ASK_UPDATE[] =
    u"This HyperBowl has an older version of the controller patch.\n\n"
    u"Update it to this version? The stick then rolls the ball like a steady mouse movement.";
static const wchar DONE_UPDATE[] = u"Done. Controller support is updated.";
#elif PATCH == PATCH_ALL
static const wchar TITLE[] = u"HyperBowl Patcher (camera + controller)";
static const wchar ASK_ON[] =
    u"Patch HyperBowl with all the patches?\n\n"
    u"- Seamless camera turning: on stages where the camera turns with the ball, it keeps turning smoothly all the "
    u"way round instead of swinging back when the ball heads backwards.\n"
    u"- Controller support: the left stick of an Xbox-style (XInput) controller rolls the ball like the trackball. "
    u"The mouse keeps working.\n\n"
    u"Older versions of these patches are updated. A copy of the original is kept as "
    u"Hyperbowl_unpacked.original.exe.";
static const wchar ASK_OFF[] =
    u"This HyperBowl already has seamless camera turning and controller support.\n\nRemove both patches?";
static const wchar DONE_ON[] = u"Done. Seamless camera turning and controller support are on.\n\n"
                               u"Run the patcher again to remove them.";
static const wchar DONE_OFF[] = u"Done. Both patches are removed; Hyperbowl_unpacked.exe is the original again.";
static const wchar ASK_UPDATE[] = u"";
static const wchar DONE_UPDATE[] = u"";
#else
#error unknown PATCH
#endif
static int quiet, yes;

/* The compiler may emit calls to these. */
void *memcpy(void *d, const void *s, unsigned n) { char *a = d; const char *b = s; while (n--) *a++ = *b++; return d; }
void *memset(void *d, int c, unsigned n) { char *a = d; while (n--) *a++ = (char)c; return d; }

static int same(const unsigned char *a, const unsigned char *b, unsigned n) {
    while (n--) if (*a++ != *b++) return 0;
    return 1;
}

static unsigned wlen(const wchar *s) { unsigned n = 0; while (s[n]) n++; return n; }

static void wcat(wchar *d, const wchar *s) {
    unsigned n = wlen(d), i = 0;
    while (s[i] && n + 1 < PATH_MAX_CHARS) d[n++] = s[i++];
    d[n] = 0;
}

static int ieq(const wchar *a, const wchar *b) {
    for (;; a++, b++) {
        wchar x = *a >= 'A' && *a <= 'Z' ? *a + 32 : *a, y = *b >= 'A' && *b <= 'Z' ? *b + 32 : *b;
        if (x != y) return 0;
        if (!x) return 1;
    }
}

static int say(const wchar *text, unsigned flags) {
    if (quiet) return flags & MB_YESNO ? (yes ? IDYES : 0) : 0;
    if ((flags & MB_YESNO) && yes) return IDYES;
    return MessageBoxW(0, text, TITLE, flags);
}

__attribute__((noreturn)) static void fail(const wchar *text) { say(text, MB_OK | MB_ICONERROR); ExitProcess(2); }

/* ---- SHA-256 ---- */
static const unsigned K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

#define ROR(x, n) (((x) >> (n)) | ((x) << (32 - (n))))

static void block(unsigned h[8], const unsigned char *p) {
    unsigned w[64], a, b, c, d, e, f, g, k, i;
    for (i = 0; i < 16; i++) w[i] = (unsigned)p[4 * i] << 24 | p[4 * i + 1] << 16 | p[4 * i + 2] << 8 | p[4 * i + 3];
    for (i = 16; i < 64; i++) {
        unsigned s0 = ROR(w[i - 15], 7) ^ ROR(w[i - 15], 18) ^ (w[i - 15] >> 3);
        unsigned s1 = ROR(w[i - 2], 17) ^ ROR(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    a = h[0]; b = h[1]; c = h[2]; d = h[3]; e = h[4]; f = h[5]; g = h[6]; k = h[7];
    for (i = 0; i < 64; i++) {
        unsigned t1 = k + (ROR(e, 6) ^ ROR(e, 11) ^ ROR(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i];
        unsigned t2 = (ROR(a, 2) ^ ROR(a, 13) ^ ROR(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
        k = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += k;
}

static void sha256(const unsigned char *data, unsigned n, unsigned char out[32]) {
    unsigned h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    unsigned char tail[128];
    unsigned i, done = n & ~63u, rest = n - done, total = rest < 56 ? 64 : 128;
    for (i = 0; i < done; i += 64) block(h, data + i);
    memset(tail, 0, sizeof tail);
    memcpy(tail, data + done, rest);
    tail[rest] = 0x80;
    /* bit length (files here are far below 512 MB, so 32 bits of byte count suffice) */
    tail[total - 5] = (unsigned char)(n >> 29);
    tail[total - 4] = (unsigned char)(n >> 21);
    tail[total - 3] = (unsigned char)(n >> 13);
    tail[total - 2] = (unsigned char)(n >> 5);
    tail[total - 1] = (unsigned char)(n << 3);
    for (i = 0; i < total; i += 64) block(h, tail + i);
    for (i = 0; i < 32; i++) out[i] = (unsigned char)(h[i / 4] >> (24 - 8 * (i % 4)));
}

/* ---- files ---- */
static unsigned char *read_all(const wchar *path, unsigned *size) {
    HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, 0, OPEN_EXISTING, 0, 0);
    DWORD got = 0;
    unsigned char *data;
    if (f == INVALID) return 0;
    *size = GetFileSize(f, 0);
    if (*size == NO_FILE || *size > 64u << 20) { CloseHandle(f); return 0; }
    data = VirtualAlloc(0, *size + 1, 0x3000, 4);
    if (!data || !ReadFile(f, data, *size, &got, 0) || got != *size) { CloseHandle(f); return 0; }
    CloseHandle(f);
    return data;
}

static int write_all(const wchar *path, const unsigned char *data, unsigned size, unsigned mode) {
    HANDLE f = CreateFileW(path, GENERIC_WRITE, 0, 0, mode, 0, 0);
    DWORD put = 0;
    int ok;
    if (f == INVALID) return 0;
    ok = WriteFile(f, data, size, &put, 0) && put == size && FlushFileBuffers(f);
    CloseHandle(f);
    return ok;
}

static int exists(const wchar *path) { return GetFileAttributesW(path) != NO_FILE; }

static void folder_of(wchar *path) {
    unsigned n = wlen(path);
    while (n && path[n - 1] != '\\' && path[n - 1] != '/') n--;
    path[n] = 0;
}

static void find_exe(wchar *path) {
    static const wchar *const known[] = {
        u"C:\\Hyper Entertainment\\HyperBowl Arcade Edition\\Hyperbowl_unpacked.exe",
        u"C:\\Program Files\\Hyper Entertainment\\HyperBowl Arcade Edition\\Hyperbowl_unpacked.exe",
        u"C:\\Program Files (x86)\\Hyper Entertainment\\HyperBowl Arcade Edition\\Hyperbowl_unpacked.exe",
    };
    unsigned i;
    GetModuleFileNameW(0, path, PATH_MAX_CHARS);
    folder_of(path);
    wcat(path, u"Hyperbowl_unpacked.exe");
    if (exists(path)) return;
    for (i = 0; i < sizeof known / sizeof *known; i++)
        if (exists(known[i])) { path[0] = 0; wcat(path, known[i]); return; }
    fail(u"Hyperbowl_unpacked.exe was not found.\n\nPut this patcher in the HyperBowl folder (next to "
         u"Hyperbowl_unpacked.exe) and run it again, or drag Hyperbowl_unpacked.exe onto the patcher.");
}

/* 0 not patched, 1 the current version, 2… an older version, -1 unknown (mixed bytes) */
static int state_of(const unsigned char *data, int patch) {
    unsigned i;
    int v, off = 1, versions = 1;
    for (i = 0; i < sizeof SPANS / sizeof *SPANS; i++)
        if (SPANS[i].patch == patch) {
            if (SPANS[i].version > versions) versions = SPANS[i].version;
            if (SPANS[i].version == 1 && !same(data + SPANS[i].offset, SPANS[i].before, SPANS[i].size)) off = 0;
        }
    if (off) return 0;
    for (v = 1; v <= versions; v++) {
        int match = 1;
        for (i = 0; i < sizeof SPANS / sizeof *SPANS; i++)
            if (SPANS[i].patch == patch && SPANS[i].version == v && !same(data + SPANS[i].offset, SPANS[i].after,
                                                                            SPANS[i].size)) match = 0;
        if (match) return v;
    }
    return -1;
}

/* version 0: remove whatever version `from` is there; otherwise write that version */
static void apply(unsigned char *data, int patch, int version, int from) {
    unsigned i;
    for (i = 0; i < sizeof SPANS / sizeof *SPANS; i++)
        if (SPANS[i].patch == patch && SPANS[i].version == (version ? version : from))
            memcpy(data + SPANS[i].offset, version ? SPANS[i].after : SPANS[i].before, SPANS[i].size);
}

/* Turn every patch that is on off and back on again around a check that the rest is the original. */
static int is_original_apart_from_patches(unsigned char *data, unsigned size) {
    int states[PATCH_COUNT], p, ok;
    unsigned char digest[32];
    for (p = 0; p < PATCH_COUNT; p++) {
        states[p] = state_of(data, p);
        if (states[p] < 0) return 0;
    }
    for (p = 0; p < PATCH_COUNT; p++) if (states[p]) apply(data, p, 0, states[p]);
    sha256(data, size, digest);
    ok = same(digest, ORIGINAL_SHA, 32);
    for (p = 0; p < PATCH_COUNT; p++) if (states[p]) apply(data, p, states[p], 0);
    return ok;
}

static int write_original(const wchar *path, unsigned char *data, unsigned size) {
    int states[PATCH_COUNT], p, ok;
    for (p = 0; p < PATCH_COUNT; p++) { states[p] = state_of(data, p); if (states[p]) apply(data, p, 0, states[p]); }
    ok = write_all(path, data, size, CREATE_NEW);
    for (p = 0; p < PATCH_COUNT; p++) if (states[p]) apply(data, p, states[p], 0);
    return ok;
}

void start(void) {
    static wchar exe[PATH_MAX_CHARS], temp[PATH_MAX_CHARS], backup[PATH_MAX_CHARS];
    unsigned size = 0, i;
    unsigned char *data;
    int argc = 0, on, was;
    wchar **argv = CommandLineToArgvW(GetCommandLineW(), &argc);

    exe[0] = 0;
    for (i = 1; argv && i < (unsigned)argc; i++) {
        if (ieq(argv[i], u"/yes") || ieq(argv[i], u"-yes")) yes = 1;
        else if (ieq(argv[i], u"/quiet") || ieq(argv[i], u"-quiet")) quiet = 1;
        else { exe[0] = 0; wcat(exe, argv[i]); }
    }
    if (!exe[0]) find_exe(exe);

    data = read_all(exe, &size);
    if (!data) fail(u"Couldn't read Hyperbowl_unpacked.exe. Is the game running, or the file in use?");
    if (size != EXE_SIZE) fail(u"This isn't the Hyperbowl_unpacked.exe the patch was made for (wrong size).");
    if (!is_original_apart_from_patches(data, size))
        fail(u"This Hyperbowl_unpacked.exe is a different version (or changed by something else), "
             u"so it was left alone.");
    {
        int p, lo = PATCH == PATCH_ALL ? 0 : PATCH, hi = PATCH == PATCH_ALL ? PATCH_COUNT - 1 : PATCH;
        int states[PATCH_COUNT], current = 1, older = 0;
        for (p = lo; p <= hi; p++) {
            states[p] = state_of(data, p);
            if (states[p] != 1) current = 0;
            if (states[p] > 1) older = 1;
        }
        on = !current;  /* anything off or older: (re)apply the current versions; all current: remove */
        was = older && PATCH != PATCH_ALL ? 2 : 0;  /* the single patchers say "update" */

        if (say(was ? ASK_UPDATE : on ? ASK_ON : ASK_OFF, MB_YESNO | MB_ICONQUESTION) != IDYES) ExitProcess(1);

        if (on) {  /* keep the original, written before any change; an existing copy is kept */
            backup[0] = 0; wcat(backup, exe); folder_of(backup); wcat(backup, u"Hyperbowl_unpacked.original.exe");
            if (!exists(backup) && !write_original(backup, data, size))
                fail(u"Couldn't save a copy of the original exe; nothing was changed.");
        }
        for (p = lo; p <= hi; p++) {
            if (states[p]) apply(data, p, 0, states[p]);
            if (on) apply(data, p, 1, 0);
        }
        for (p = lo; p <= hi; p++)
            if (state_of(data, p) != on) fail(u"Internal check failed; nothing was changed.");
        if (!is_original_apart_from_patches(data, size)) fail(u"Internal check failed; nothing was changed.");
    }
    temp[0] = 0; wcat(temp, exe); wcat(temp, u".patching");
    if (!write_all(temp, data, size, CREATE_ALWAYS)) {
        DeleteFileW(temp);
        fail(u"Couldn't write next to Hyperbowl_unpacked.exe (no permission?). Nothing was changed.\n\n"
             u"Try running the patcher as administrator.");
    }
    if (!MoveFileExW(temp, exe, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
        DeleteFileW(temp);
        fail(u"Couldn't replace Hyperbowl_unpacked.exe. Close the game and try again. Nothing was changed.");
    }
    say(was ? DONE_UPDATE : on ? DONE_ON : DONE_OFF, MB_OK | MB_ICONINFO);
    ExitProcess(0);
}
