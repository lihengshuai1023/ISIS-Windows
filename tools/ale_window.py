"""Use the full LROC sensor acquisition for SPICE, even on a cropped ISIS cube.
AlphaCube relates the beta (cropped) image to the original scan. It does not
change the spacecraft clock at the start of the parent image.
"""
from layout import *
from stage import update
import shutil
driver='drivers/lro_drivers.py'
scanner='base/type_sensor.py'
def apply(root):
    f=root/driver
    body=f.read_text()
    mark='class LroLrocNacIsisLabelNaifSpiceDriver(LineScanner, NaifSpice, IsisLabel, Driver):'
    assert body.count(mark)==1
    if 'def _spice_scan_lines(' not in body:
        body=body.replace(mark,mark+'''
    @property
    def _spice_scan_lines(self):
        alpha = self.label['IsisCube'].get('AlphaCube')
        if not alpha:
            return self.image_lines
        parent = int(alpha['AlphaLines'])
        if parent < 1 or int(alpha['BetaLines']) != self.image_lines:
            raise ValueError('Inconsistent AlphaCube dimensions for LROC NAC')
        return parent
''')
        update(f,body)
    f=root/scanner
    code=f.read_text()
    if 'def _spice_scan_lines(' not in code:
        before,after=code.split('class PushFrame():',1)
        # Preserve the image size exposed by the driver. Only the sampling
        # interval, count and stop time of the camera cache use parent lines.
        assert before.count('self.image_lines')>=5
        before=before.replace('self.image_lines','self._spice_scan_lines')
        before=before.replace('    @property\n    def name_model(self):','''    @property
    def _spice_scan_lines(self):
        return self.image_lines

    @property
    def name_model(self):''')
        update(f,before+'class PushFrame():'+after)
def reference():
    source=next((linux/'lib').glob('python3.*/site-packages/ale'))
    dest=build/'reference-tools/parent-ale/ale'
    if not dest.exists():shutil.copytree(source,dest,ignore=shutil.ignore_patterns('__pycache__','*.pyc','tests'))
    apply(dest)
    return dest.parent
if __name__=='__main__':
    print(reference())
    if 'ISIS_PORT_INSTALL' in os.environ:apply(out/'lib/python3.14/site-packages/ale')
