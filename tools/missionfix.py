import re
def fix(file,s):
    if file=='api.cpp':
        s='#include <winsock2.h>\n#undef ERROR\n#undef DELETE\n#undef FILE_CREATE\n'+s
        s=s.replace('restincurl::Client client;', '''restincurl::Client client;
        const char *root = std::getenv("ISISROOT");
        std::string caFile = root ? std::string(root) + "/lib/python3.14/site-packages/certifi/cacert.pem" : "";
        const char *bundle = caFile.empty() ? std::getenv("CURL_CA_BUNDLE") : caFile.c_str();''')
        s=s.replace('.Option(CURLOPT_TIMEOUT, 180)', '.Option(CURLOPT_CAINFO, bundle).ConnectTimeout(45000).RequestTimeout(170000)')
        s=s.replace('if (result.http_response_code != 200) {','''if (result.http_response_code != 200) {
                    throw runtime_error("SpiceQL HTTP " + std::to_string(result.http_response_code)
                        + ", curl " + std::to_string(int(result.curl_code)) + " " + result.msg);''')
    if file=='inventoryimpl.cpp':
        s=s.replace('#include <fc/disk_btree.h>','#include <fc/disk_btree.h>\n#undef FILE_CREATE\n#undef ERROR')
        s=s.replace('e =  data_dir / e;', 'e = (data_dir / e).generic_string();').replace('e = data_dir / e;', 'e = (data_dir / e).generic_string();')
    if file=='config.cpp':
        s=s.replace('(string)fsDataPath','fsDataPath.generic_string()').replace('getPathsFromRegex(fsDataPath,','getPathsFromRegex(fsDataPath.generic_string(),')
    if file=='inventory.cpp':
        s=s.replace('key = p.parent_path();','key = p.parent_path().generic_string();').replace(' = part;',' = part.generic_string();')
    if file in ('inventory.cpp','inventoryimpl.cpp'):
        s=s.replace('= fs::path(getCacheDir()) / DB_HDF_FILE;','= (fs::path(getCacheDir()) / DB_HDF_FILE).generic_string();')
    if file=='inventoryimpl.cpp':
        s=s.replace('push_back(relative_path_kernel);','push_back(relative_path_kernel.generic_string());')
        # Do not convert the native filesystem path back to a narrow CRT
        # filename. A user profile or a temporary directory may be non-ANSI.
        assert s.count('std::ofstream temp_file(temp_path.string());')==1
        s=s.replace('std::ofstream temp_file(temp_path.string());','std::ofstream temp_file(temp_path);')
        for expr in ('data_dir / final_time_kernels[i]', 'data_dir / e'):
            s=s.replace('push_back('+expr+');','push_back(('+expr+').generic_string());')
        s=s.replace('= db_root / DB_HDF_FILE;','= (db_root / DB_HDF_FILE).generic_string();')
    if file in ('memo.h','inventoryimpl.cpp'):
        # getenv() loses characters in the process ANSI code page before
        # std::filesystem ever sees them. Read the original UTF-16 value,
        # then use MinGW's UTF-8 generic path for SpiceQL and HDF5.
        lookup='"SPICEQL_CACHE_DIR"' if file=='memo.h' else 'CACHE_DIR_ENV_VAR.c_str()'
        old='const char* cache_dir_char = getenv('+lookup+');'
        assert s.count(old)==(1 if file=='memo.h' else 2)
        s=s.replace(old,'''const wchar_t *wide_cache = _wgetenv(L"SPICEQL_CACHE_DIR");
          const auto cache_utf8 = fs::path(wide_cache ? wide_cache : L"").generic_string();
          const char *cache_dir_char = wide_cache ? cache_utf8.c_str() : nullptr;''')
        s=s.replace('= fs::temp_directory_path() / tempname / "spiceql_cache";','= (fs::temp_directory_path() / tempname / "spiceql_cache").generic_string();')
    if file=='spice_types.cpp':
        s=s.replace('this->path = getDataDirectory() / fs::path(path);','this->path = (getDataDirectory() / fs::path(path)).generic_string();')
    if file in ('query.cpp','inventory.cpp','utils.cpp'):
        s=s.replace('.filename();','.filename().generic_string();').replace('.extension();','.extension().generic_string();')
    if file=='query.cpp':
        s=s.replace('(string)k.filename()', 'k.filename().generic_string()').replace('files[i].push_back(k);','files[i].push_back(k.generic_string());').replace('files.push_back({k});','files.push_back({k.generic_string()});')
    if file=='utils.cpp':
        for arg,variable in [('isisdata_ptr','ISISDATA'),('alespice_ptr','ALESPICEROOT'),('spiceroot_ptr','SPICEROOT')]:
            old=f'char* {arg} = getenv("{variable}");'
            assert s.count(old)==1
            s=s.replace(old,f'const wchar_t* {arg} = _wgetenv(L"{variable}");')
            s=s.replace(arg+' == NULL ? "" : '+arg,arg+' == NULL ? L"" : '+arg)
        s=s.replace('paths.emplace_back(i->path());','paths.emplace_back(i->path().generic_string());')
        s=s.replace('string(fs::path(f).filename())','fs::path(f).filename().generic_string()').replace('glob(dbDir,','glob(dbDir.generic_string(),')
        for key in ('p','dbPath','spiceDataDir','aleDataDir','isisDataDir','aliasMapPath'):
            s=s.replace('return '+key+';', 'return '+key+'.generic_string();')
        for call in ('frmchg_','refchg_'):
            s=s.replace(call+'((int *) &refFrame, (int *) &toFrame,',call+'((integer *) &refFrame, (integer *) &toFrame,')
        s=s.replace('char* condaPrefix = std::getenv("CONDA_PREFIX");','''const wchar_t *prefix_w = _wgetenv(L"ISISROOT");
    if (!prefix_w) prefix_w = _wgetenv(L"CONDA_PREFIX");
    if (!prefix_w) throw runtime_error("ISISROOT or CONDA_PREFIX required");
    const std::string condaPrefix = fs::path(prefix_w).generic_string();''')
    return s
