// FilmShelf USB helper. Resolve every Python component relative to this
// executable, even after the app moves or launches from a read-only volume.
#include <Python.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void check(PyStatus status) {
    if (PyStatus_Exception(status)) Py_ExitStatusException(status);
}

static void add_path(PyConfig *config, const char *contents, const char *relative) {
    char path[PATH_MAX];
    int n = snprintf(path, sizeof path, "%s/%s", contents, relative);
    if (n < 0 || (size_t)n >= sizeof path) exit(1);
    wchar_t *value = Py_DecodeLocale(path, NULL);
    if (!value) exit(1);
    check(PyWideStringList_Append(&config->module_search_paths, value));
    PyMem_RawFree(value);
}

int main(int argc, char **argv) {
    char raw[PATH_MAX], exe[PATH_MAX], contents[PATH_MAX];
    uint32_t length = sizeof raw;
    if (_NSGetExecutablePath(raw, &length) || !realpath(raw, exe)) return 1;
    strcpy(contents, exe);
    for (int i = 0; i < 2; i++) {
        char *slash = strrchr(contents, '/');
        if (!slash) return 1;
        *slash = '\0';
    }

    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    check(Py_PreInitialize(&pre));

    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.parse_argv = 1;
    config.site_import = 0;
    config.write_bytecode = 0;
    check(PyConfig_SetBytesArgv(&config, argc, argv));
    check(PyConfig_SetBytesString(&config, &config.program_name, exe));
    check(PyConfig_SetBytesString(&config, &config.executable, exe));
    check(PyConfig_SetBytesString(&config, &config.home, contents));
    config.module_search_paths_set = 1;
    add_path(&config, contents, "Resources/runtime/python314.zip");
    add_path(&config, contents, "Frameworks");
    check(Py_InitializeFromConfig(&config));
    PyConfig_Clear(&config);
    return Py_RunMain();
}
