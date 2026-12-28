/* The Windows ISIS and SpiceyPy interfaces pass UTF-8 paths to CSPICE.
 * Keep its original Fortran filename comparison and record handling. Convert
 * only at the file I/O boundary, without changing the process locale. */
#include <windows.h>
#include <errno.h>
#include <io.h>
#include <stdio.h>
#include <stdlib.h>

static wchar_t *spice_path(const char *name) {
    int size;
    wchar_t *path;
    if (!name) { errno = EINVAL; return NULL; }
    size = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, name, -1, NULL, 0);
    if (!size) { errno = EILSEQ; return NULL; }
    path = malloc((size_t)size * sizeof(*path));
    if (!path) { errno = ENOMEM; return NULL; }
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, name, -1, path, size)) {
        free(path);
        errno = EILSEQ;
        return NULL;
    }
    return path;
}

FILE *isis_spice_stream(const char *name, const char *mode, FILE *existing) {
    wchar_t flags[16], *path;
    FILE *result;
    int saved;
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, mode, -1, flags, 16)) {
        errno = EINVAL;
        return NULL;
    }
    path = spice_path(name);
    if (!path) return NULL;
    result = existing ? _wfreopen(path, flags, existing) : _wfopen(path, flags);
    saved = errno;
    free(path);
    errno = saved;
    return result;
}

int isis_spice_access(const char *name, int mode) {
    wchar_t *path = spice_path(name);
    int result, saved;
    if (!path) return -1;
    result = _waccess(path, mode);
    saved = errno;
    free(path);
    errno = saved;
    return result;
}

int isis_spice_remove(const char *name) {
    wchar_t *path = spice_path(name);
    int result, saved;
    if (!path) return -1;
    result = _wremove(path);
    saved = errno;
    free(path);
    errno = saved;
    return result;
}
