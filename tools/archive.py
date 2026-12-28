"""Archived UCRT packages outside the current database. Keep different ABIs side by side."""
import sys,hashlib,tarfile,json
from layout import *
def extract(file,name,checksum):
    package=w/'net'/file
    with package.open('rb') as f: assert hashlib.file_digest(f,'sha256').hexdigest()==checksum
    with tarfile.open(package,'r|*') as f:
        f.extractall(dep/name,members=(p for p in f if p.name.startswith('ucrt64/')),filter='data')
if __name__=='__main__':
    extract('mingw-w64-ucrt-x86_64-opencv-4.12.0-13-any.pkg.tar.zst','opencv4','04a4f22f7bf5c0118083199d94bf10fb8443053545f8eb5adf8a64a736fa4c9f')
    extract('mingw-w64-ucrt-x86_64-abseil-cpp-20260526.0-1-any.pkg.tar.zst','opencv4','89803dbb88b7e1a18169fd2ecefa2b85de3d99fcd5d6899b737e4451532b691f')
    extract('mingw-w64-ucrt-x86_64-openexr-3.4.16-1-any.pkg.tar.zst','opencv4','eb061392de0df52dcf6ecb52e3314737ac12ee439f9e61d1dc7b94de78a1a944')
    extract('mingw-w64-ucrt-x86_64-openjph-0.32.0-1-any.pkg.tar.zst','opencv4','5ef96678170cf69ebb553723cf9209e61ce21f85b7afe084da7797d686e98b5c')
