"""Planetary instrument imports and calibrations, using upstream cropped acquisitions."""
from custom import *
def imports():
    rows="""chan1m32isis chan1m32isis/forwardDescending/M3G20081129T171431_V03_L1B_cropped.LBL
chan1m32isis chan1m32isis/l0/M3G20090106T113423_V01_L0_cropped.LBL
ciss2isis ciss2isis/N1472853667_1.cropped.lbl
ciss2isis ciss2isis/W1472855646_5.cropped.lbl
crism2isis crism2isis/frt0001e5c3_07_if124s_trr3_cropped.lbl
crism2isis crism2isis/frt00003e25_01_de156l_ddr1.lbl
eis2isis eis2isis/nacRs/simulated_clipper_eis_nac_rolling_shutter_cropped.xml mainreadout=simulated_clipper_eis_nac_rolling_shutter_times_cropped.csv
eis2isis eis2isis/wacFc/simulated_clipper_eis_wac_rolling_shutter_cropped.xml
fits2isis fits2isis/default.fits
fits2isis fits2isis/organization.fits
hi2isis hi2isis/PSP_001446_1790_BG12_0.IMG
hi2isis hi2isis/PSP_001331_2260_IR10_1.IMG
hrsc2isis hrsc2isis/default/h0279_0000_re2_cropped.img
hrsc2isis hrsc2isis/phobos/h7926_0009_s22_cropped.img
hrsc2isis hrsc2isis/srcImage/h2862_0006_sr2_cropped.img
hyb2onc2isis hyb2onc2isis/hyb2_onc_20151203_000006_w2f_l2a.fit
kaguyami2isis kaguyami2isis/vis_cropped.img
kaguyami2isis kaguyami2isis/nir_cropped.img
kaguyatc2isis kaguyatc2isis/TC1S2B0_01_05186N225E0040_mini.lbl
leisa2isis leisa2isis/lsb_0034933739_0x53c_sci_1_cropped.fit
leisa2isis leisa2isis/calib.fit
lo2isis lo2isis/case01/3133_h1_cropped.cub
lo2isis lo2isis/reimport/3133_h1.pds_cropped.img
lorri2isis lorri2isis/lor_0035140199_0x630_eng_1_cropped.fit
lorri2isis lorri2isis/lor_0034974377_0x630_sci_1_cropped.fit
lrowac2isis lrowac2isis/wac0000a1c4_cropped.img
marci2isis marci2isis/MOI_000009_0294_MU_00N044W_cropped.IMG
marci2isis marci2isis/P07_003640_2331_MA_00N288W_cropped.IMG
mimap2isis mimap2isis/MI_MAP_03_N51E124N50E125SC_cropped.lbl
mimap2isis mimap2isis/MI_MAP_02_N65E328N64E329SC_cropped.img
mvic2isis mvic2isis/mpf_0035126517_0x539_sci_1_cropped.fits
mvic2isis mvic2isis/mc1_0034942918_0x536_eng_1_cropped.fits
ocams2isis osirisRexImages/ocams/20190328T200344S309_pol_iofL2pan.fits
ocams2isis osirisRexImages/ocams/20190223T023051S790_map_iofL2pan.fits
ocams2isis osirisRexImages/ocams/20200811T221418S029_sam_iofL2pan5.fits
pds2isis pds2isis/ff17_cropped.lbl
std2isis stdFormatImages/rgb.tif
std2isis stdFormatImages/special.png
tagcams2isis tagcams2isis/20200303T213031S138_ncm_L0.fits
tagcams2isis tagcams2isis/20201020T214241S004_nft_L0.fits
tgocassis2isis tgoCassis/CAS-MCO-2016-11-26T22.50.27.381-BLU-03005-B1.xml
thm2isis thm2isis/I00831002RDR_cropped.QUB
thm2isis thm2isis/V00821003RDR_cropped.QUB
isisimport isisimport/1M189529263EFF64KCP2977M2F1_cropped.IMG
isisimport isisimport/2M189392700EFFAL00P2977M2F1_cropped.IMG"""
    for n,row in enumerate(rows.splitlines()):
        app,name,*more=row.split()
        p=u/name
        inp={p.name:name}
        if p.suffix.lower() in ('.xml','.lbl') or app=='mimap2isis':
            for child in sorted(p.parent.iterdir()):
                if child.is_file() and (app!='tgocassis2isis' or child.stem==p.stem):
                    inp[child.name]=child.relative_to(u).as_posix()
        case(app+f'-{n:02}',app,inp,[[app,'from='+p.name,'to=result.cub',*more]],kind='import')
def calibrations():
    rows="""lronaccal lronaccal/nacl00007053.cub
lronaccal lronaccal/nacr00007053.cub
lronacecho lronaccal/nacl00007053.cub
lrowaccal lrowaccal/M1388981421CE.tmp.vis.even.reduced.cub
hical hical/mroHical.cub
shadowcamcal shadowcam/M013049982SE.2isis.crop.cub
ctxcal mroCtxImage/ctxTestImage.cub iof=false
ctxcal mroCtxImage/ctxTestImage.cub
marcical marcical/K14_059003_3475_MA_00N112W_cropped.cub
marcical marcical/P12_005901_3391_MA_00N096W_cropped.cub
marciflip marciflip/T02_001002_1200_MC_00N284W_cropped.cub
moccal mgsImages/mocImage.cub
lronacpho lronacpho/M143947267L.cal.echo.crop.cub phopar=@samples@/upstream/lronacpho/NAC_PHO_LROC_Empirical.0001.pvl
dstripe dstripe/dstripe-default.cub
isis2pds isis2pds/dawnEqui1.cub
isis2std isis2pds/ldem_4_reduced.cub format=png"""
    for n,row in enumerate(rows.splitlines()):
        app,name,*more=row.split()
        ext={'isis2std':'png','isis2pds':'img'}.get(app,'cub')
        case(app+f'-cal-{n:02}',app,{'source.cub':name},[[app,'from=source.cub','to=output.'+ext,*more]],kind='calibration')
    case('hi-cube','hicubeit',{x+'.cub':'hicubeit/'+x+'.cub' for x in ['RE','IR','BG']},
         ['hicubeit red=RE.cub ir=IR.cub bg=BG.cub to=color.cub'],['color.cub'])
    case('wac-pds','lrowac2pds',{f.name:f.relative_to(u).as_posix() for f in (u/'lrowac2pds/vis').iterdir() if f.is_file()},
         ['lrowac2pds fromlist=vis.lis to=wac.img'],write={'vis.lis':'wac00002cf4.vis.even.cal.reduced.cub\nwac00002cf4.vis.odd.cal.reduced.cub\n'})
if __name__=='__main__':
    imports()
    calibrations()
    finish('imaging')
