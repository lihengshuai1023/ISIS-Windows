"""Apply the shared Python typemaps on a private copy of the two ISIS SWIG inputs."""
from pathlib import Path
from stage import update

def interface(name, source, output):
    if name not in ('astroset','isiscore'):raise ValueError(name)
    text=source.read_text()
    start=text.index('%typemap(in) nlohmann::json {')
    end=text.index('namespace std {',start)
    if 'new QString(' not in text[start:end] or 'Py_BuildValue("s#"' not in text[start:end]:
        raise ValueError('Upstream SWIG type mappings changed')
    new=text[:start]+Path(__file__).with_suffix('.i').read_text()+'\n'+text[end:]
    target=output/(name+'_win64.i')
    update(target,new)
    return target

def metadata(sites):
    """Record the actual, locally built native modules for importlib.metadata."""
    from layout import src
    import base64,csv,hashlib,io,re
    match=re.search(r'set\(VERSION\s+"([0-9.]+)"', (src/'CMakeLists.txt').read_text())
    if not match or match[1]!='10.0.0':raise ValueError('Check Python binding versions')
    version=match[1]
    for name,recipe in [('astroset',src/'python_bindings/setup.py.in'),
                        ('isiscore',src/'src/core/swig/python/setup.py.in')]:
        license=re.search(r"license='([^']+)'",recipe.read_text())[1]
        folder=sites/name
        pyd=folder/('_'+name+'.pyd')
        if not pyd.is_file():raise FileNotFoundError(pyd)
        info=sites/(name+'-'+version+'.dist-info')
        update(info/'METADATA',f'Metadata-Version: 2.3\nName: {name}\nVersion: {version}\n'
               f'Summary: ISIS {name} native Windows Python bindings\nLicense: {license}\n\n')
        update(info/'top_level.txt',name+'\n')
        record=io.StringIO(newline='')
        writer=csv.writer(record)
        files=sorted(f for f in folder.rglob('*') if f.is_file() and '__pycache__'not in f.parts)
        files.extend([info/'METADATA',info/'top_level.txt'])
        for path in files:
            data=path.read_bytes()
            checksum=base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode('ascii').rstrip('=')
            writer.writerow([path.relative_to(sites).as_posix(),'sha256='+checksum,len(data)])
        writer.writerow([(info/'RECORD').relative_to(sites).as_posix(),'',''])
        update(info/'RECORD',record.getvalue())

def dependencies(name,folder):
    """Bind generated SWIG output to the rules and ISIS headers it parses."""
    from layout import build
    import re
    files=sorted(folder.glob('*.i'))
    if name in ('astroset','isiscore'):
        headers={h for f in files for h in re.findall(r'(?m)^%include "([^"]+\.h)"',f.read_text())}
        if 'Pvl.h'not in headers:raise ValueError('Missing PVL header')
        files.extend(build/'inc'/h for h in sorted(headers))
        files.append(build/'gen'/(name+'_win64.i'))
    return files
