"""Keep the upstream numerical truth and Linux token comparisons distinct.

The historical scripts/textdiff.py compares line and field counts and numeric
fields, skipping pairs of text fields. For the Linux comparison retain those
text fields as well. Never infer agreement from a matching process exit alone.
"""
import math,re,hashlib
def checksum(text):
    return hashlib.sha256(text.encode('utf8')).hexdigest()

def lines(text,exclusions):
    filters=[re.compile(s) for s in exclusions]
    for line in text.split('\n'):
        if not line.strip() or 'pkg_resources' in line or any(p.search(line) for p in filters):continue
        if line.split()[0]=='#':continue
        words=re.sub(r'[,=]+',' ',line).split()
        if words and words[0]=='#':continue
        yield words

def compare(expected,observed,entry,strict=True):
    tol=entry['abs_tol']
    a=list(lines(expected,entry['exclusions']))
    b=list(lines(observed,entry['exclusions']))
    checks=numeric=errors=0
    first=None
    maxerr=0.0
    def mismatch(number,left,right):
        nonlocal errors,first
        errors+=1
        if first is None:
            first={'line':number,'expected':str(left)[:155],'observed':str(right)[:155]}
    if len(a)!=len(b):mismatch(0,'lines '+str(len(a)),'lines '+str(len(b)))
    for i,(left,right) in enumerate(zip(a,b),1):
        if len(left)!=len(right):
            mismatch(i,' '.join(left),' '.join(right))
            continue
        for x,y in zip(left,right):
            try:ax=float(x)
            except ValueError:ax=None
            try:by=float(y)
            except ValueError:by=None
            if ax is None and by is None:
                if strict:
                    checks+=1
                    if x!=y:mismatch(i,x,y)
                continue
            numeric+=1
            checks+=1
            if ax is None or by is None:
                mismatch(i,x,y)
            elif math.isfinite(ax) and math.isfinite(by):
                err=abs(ax-by)
                if math.isfinite(err):maxerr=max(maxerr,err)
                if err>tol:mismatch(i,x,y)
            elif ax!=by and not(math.isnan(ax) and math.isnan(by)):mismatch(i,x,y)
    result=dict(status='DIFFERENT' if errors else 'MATCH',lines=len(b),expected_lines=len(a),checks=checks,
                numeric=numeric,errors=errors,abs_tol=tol,max_abs=maxerr)
    if strict and not checks and not errors:result['status']='EMPTY'
    if first:result['first']=first
    return result

def portable(text,folder,env):
    # Use canonical mount points for host, drive, and temporary directories
    # only. Keep all numeric values, labels, filenames and relative paths.
    names={str(folder):'@scratch@'}
    for key,replacement in [('ISISDATA','@data@'),('ISISROOT','@root@'),('ISISTESTDATA','@tests@'),('CONDA_PREFIX','@prefix@')]:
        if env.get(key):names.setdefault(env[key],replacement)
    for name,token in sorted(names.items(),key=lambda item:-len(item[0])):
        text=text.replace(name.replace('\\','/'),token)
        if '\\' in name or (len(name)>1 and name[1]==':'):
            text=text.replace(name.replace('/','\\'),token)
    return text

def verdict(code,upstream,cross,baseline_exit=0):
    if code!=0:return 'FAIL','Class test exit '+str(code)
    if baseline_exit!=0:return 'REVIEW','Linux baseline exit '+str(baseline_exit)
    if cross and cross['status']!='MATCH':
        return 'REVIEW','Linux output '+cross['status']+' ('+str(cross['errors'])+' fields or lengths)'
    if upstream['status']!='MATCH':return 'REVIEW','Upstream numerical truth differs'
    return 'PASS',''
