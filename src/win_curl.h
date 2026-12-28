#pragma once
// SPICELIB (f2c) declares VOID as a macro before <winnt.h> can define CHAR.
#undef VOID
#include <winsock2.h>
#include <curl/curl.h>
#undef DELETE
#undef ERROR
#undef FILE_CREATE
#undef GetObject
#undef CreateFile
#undef min
#undef max
#undef GetMessage
#undef GetCurrentTime
#undef LoadImage
