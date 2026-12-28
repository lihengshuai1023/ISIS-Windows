"""Exercise both transport and geometry. The only input permitted for a live
spiceinit request is the unmodified, published ISIS CTX test product below."""
import os,sys,json,hashlib,re,shutil,threading,secrets,tempfile,traceback,math
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.parse import urlsplit,parse_qs
from driver import run_process,WIN
from checks import measurements,compare
CTX_SHA='6642ad12c5dd3841620804dea31057d2838784ecc61d5e8bbf3b461930610e82'
USGS='https://astrogeology.usgs.gov/apis/ale/v0.9.1/spiceserver/'
def roundtrip(cwd,env,live=False,reference=None):
    sample=Path(env['ISIS_SAMPLES'])/'upstream/mroCtxImage/ctxTestImage.cub'
    payload=sample.read_bytes()
    if hashlib.sha256(payload).hexdigest()!=CTX_SHA:raise ValueError('Unexpected CTX sample. Request refused.')
    (cwd/'ctx.cub').write_bytes(payload)
    report={'app':'spiceinit','kind':'network' if live else 'loopback','id':'WEB-USGS' if live else 'WEB-loopback','status':'FAIL'}
    env=env.copy()
    env.update(HOME=cwd.as_posix(),TMP=str(cwd),TEMP=str(cwd),TEMPORARY=cwd.as_posix(),TMPDIR=str(cwd),PWD=cwd.as_posix())
    exe=Path(env['ISISROOT'])/'bin'
    def call(tool,*args):
        info=run_process([str(exe/(tool+('.exe' if WIN else ''))),*args],cwd,env,180)
        report[tool]=info
        return info
    token='/'+secrets.token_hex(16)
    class Service(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            try:
                sz=int(self.headers['Content-Length'])
                if urlsplit(self.path).path!=token or not (0<sz<1024*1024):self.send_error(400);return
                body=self.rfile.read(sz).decode('ascii')
                text=parse_qs(body.lstrip('?'))['name'][0]
                if not re.fullmatch('[0-9a-fA-F]+',text):raise ValueError('Invalid request')
                xml=bytes.fromhex(text)
                label=bytes.fromhex(re.search(b'<label>(.*?)</label>',xml,re.S)[1].decode())
                if b'Mars_Reconnaissance_Orbiter' not in label or b'CTX' not in label:raise ValueError('Wrong camera')
                (cwd/'input.hex').write_text(text+'\n',encoding='ascii')
                rc=call('spiceserver','from=input.hex','to=output.hex','tempfile=server.cub','checkversion=yes')
                if rc['exit']!=0:raise RuntimeError('spiceserver failed')
                response=(cwd/'output.hex').read_bytes()
                report['reply_size']=len(response)
                self.send_response(200)
                self.send_header('Content-Type','text/plain')
                self.send_header('Content-Length',str(len(response)))
                self.end_headers()
                self.wfile.write(response)
            except Exception:
                report['server_error']=traceback.format_exc()[-1500:]
                self.send_error(500)
    server=None
    try:
        addr=USGS
        if not live:
            server=HTTPServer(('127.0.0.1',0),Service)
            addr='http://127.0.0.1:'+str(server.server_port)+token
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
        reply=call('spiceinit','from=ctx.cub','web=yes','shape=ellipsoid','url='+addr)
        if reply['exit']!=0:
            report['reason']='spiceinit WEB failed'
            return report
        label=(cwd/'ctx.cub').read_bytes()[:34000]
        required=[b'InstrumentPointing',b'InstrumentPosition',b'BodyRotation',b'SunPosition',b'Table']
        if not all(k in label for k in required) or (not live and not report.get('reply_size')):
            report['reason']='Missing attached SPICE tables or local response'
            return report
        point=call('campt','from=ctx.cub','to=ground.pvl','type=image')
        if point['exit']!=0:report['reason']='campt failed after WEB';return report
        fields=measurements((cwd/'ground.pvl').read_text(errors='replace'))
        assert {'planetocentriclatitude','positiveeast360longitude','localradius'}<=set(fields.get('numbers',{})),fields.keys()
        report['ground']=fields
        report['status']='PASS'
        if reference is not None:
            count,issues=compare(reference,fields)
            report.update(checks=count,differences=issues)
            if issues:report.update(status='REVIEW',reason='Geometry differs from Linux reference')
        return report
    finally:
        if server:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

if __name__=='__main__':
    dest=Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(dir=dest.parent) as d:
        result=roundtrip(Path(d),os.environ,'--live' in sys.argv)
    dest.write_text(json.dumps(result,indent=2))
    print(result['status'],result.get('reason',''),list(result))
    sys.exit(result['status']!='PASS')
