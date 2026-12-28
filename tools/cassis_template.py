"""Package the single-band CaSSIS BSQ template and compare it on Linux.
Keep the upstream archive template for explicit selection.
"""
import sys,shutil,json,tempfile,subprocess
from pathlib import Path
from layout import a,w,src,linux,out,build
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from replay import save
from text_capture import environment
from cassis_bsq import exercise,filename,sample
import hashlib
folder=build/'cassis-export'
origin=src/'appdata/export/TGOCaSSIS.tpl'
suffix=""" <File_Area_Observational>
  <File>
    <file_name>{{imageFileName}}</file_name>
    <creation_date_time>{{currentTime}}Z</creation_date_time>
    <file_size unit="byte">{{outputFileSize}}</file_size>
    <md5_checksum>{{md5Hash}}</md5_checksum>
  </File>
  <Header>
    <offset unit="byte">0</offset>
    <object_length unit="byte">{{MainLabel.Label.Bytes.Value}}</object_length>
    <parsing_standard_id>ISIS</parsing_standard_id>
    <description>ISIS attached header</description>
  </Header>
  <Array_2D_Image>
    <local_identifier>Image_Array_Object</local_identifier>
    <offset unit="byte">{{MainLabel.Label.Bytes.Value}}</offset>
    <axes>2</axes>
    <axis_index_order>Last Index Fastest</axis_index_order>
    <Element_Array>
      <data_type>{{pixelType}}</data_type>
      <unit>DN</unit>
      <scaling_factor>{{MainLabel.IsisCube.Core.Pixels.Multiplier.Value}}</scaling_factor>
      <value_offset>{{MainLabel.IsisCube.Core.Pixels.Base.Value}}</value_offset>
    </Element_Array>
    <Axis_Array>
      <axis_name>Line</axis_name>
      <elements>{{MainLabel.IsisCube.Core.Dimensions.Lines.Value}}</elements>
      <sequence_number>1</sequence_number>
    </Axis_Array>
    <Axis_Array>
      <axis_name>Sample</axis_name>
      <elements>{{MainLabel.IsisCube.Core.Dimensions.Samples.Value}}</elements>
      <sequence_number>2</sequence_number>
    </Axis_Array>
  </Array_2D_Image>
 </File_Area_Observational>
</Product_Observational>
"""

def template():
    if filehash(origin)!='c050b65102491934b9bdb6504d9357e5417092cc71fbc3373c42c24ffbcc5fe2':
        raise ValueError('Review changed TGOCaSSIS template')
    header=origin.read_text().split(' <File_Area_Observational>')[0]
    # Single-band products freshly ingested with tgocassis2isis. Do not
    # advertise as an archive validator for projected or multi-band products.
    header=header.replace('Array_3D_Image','Image_Array_Object').replace('.BandBin.Venter','.BandBin.Center')
    header=header.replace('1.488e-003','{{MainLabel.IsisCube.Instrument.ExposureDuration.Value}}')
    # Trim whitespace introduced by the multi-line template conditionals within the LID.
    start,tail=header.split('<logical_identifier>')
    lid,rest=tail.split('</logical_identifier>')
    lid=''.join(line.strip()for line in lid.splitlines())
    header=start+'<logical_identifier>'+lid+'</logical_identifier>'+rest
    return (header+suffix).encode()

def profile():
    return dict(source=filehash(Path(__file__)),tools={k:filehash(linux/'bin'/k)for k in ('tgocassis2isis','crop','isisexport')},
                original=filehash(origin),mapping=filehash(origin.with_name('mappingGroup.tpl')),reference=filehash(linux/'lib/libisis.so'),generated=hashlib.sha256(template()).hexdigest(),
                checks={k:filehash(a/'tests'/k)for k in ('cassis_bsq.py','export_labels.py')},
                inputs={ext:filehash(out/'samples'/sample.with_suffix(ext))for ext in ('.dat','.xml')})

def run():
    folder.mkdir(exist_ok=True)
    recipe=folder/filename
    recipe.write_bytes(template())
    shutil.copyfile(origin.with_name('mappingGroup.tpl'),folder/'mappingGroup.tpl')
    with tempfile.TemporaryDirectory(dir=w/'scratch',prefix='cassis-')as wd,(folder/'linux.log').open('wb')as log:
        env=environment()
        env.update(HOME=wd,TEMP=wd,TMP=wd,TEMPORARY=wd,PWD=wd,TMPDIR=wd)
        def call(tool,*args):
            subprocess.run([linux/'bin'/tool,*args],env=env,cwd=wd,timeout=180,stdout=log,stderr=subprocess.STDOUT,check=True)
        result=exercise(Path(wd),out/'samples',recipe,call)
        print(result)
        save(folder/'control.json',dict(profile=profile(),observations=result))

def attach(root):
    data=json.loads((folder/'control.json').read_bytes())
    if (data['profile']!=profile() or filehash(root/'appdata/export/TGOCaSSIS.tpl')!=filehash(origin)
        or filehash(root/'appdata/export/mappingGroup.tpl')!=data['profile']['mapping']):
        raise ValueError('Changed CaSSIS export control')
    for ext,digest in data['profile']['inputs'].items():
        if filehash(root/'samples'/sample.with_suffix(ext))!=digest:raise ValueError('Changed CaSSIS framelet')
    (root/'appdata/export'/filename).write_bytes(template())
    shutil.copyfile(folder/'control.json',root/'tests/cassis-reference.json')
    return data
if __name__=='__main__':run()
