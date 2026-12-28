"""Offline gate only: never dispatches, signs, publishes or reads a private key."""
import argparse, base64, hashlib, json, re, subprocess, tempfile
from pathlib import Path
CERT = '369c770895b6f20830f5aa5891e0146623c92391c8589f73542cdd7fbe559ee2'
BASE = 'https://mahmoudaljuorany.store/updates/sodfa/'
SHA = re.compile(r'[0-9a-f]{64}')
COMMIT = re.compile(r'[0-9a-f]{40}')
VERSION = re.compile(r'[0-9]+\.[0-9]+\.[0-9]+')
def require(ok, message):
    if not ok: raise ValueError(message)
def pairs(items):
    out={}
    for k,v in items:
        require(k not in out,'duplicate JSON key')
        out[k]=v
    return out
def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def manifest(p):
    d=json.loads(p.read_bytes(),object_pairs_hook=pairs)
    require(d['application_id']=='com.sodfa.sodfa' and d['platform']=='android' and d['channel']=='stable','wrong app/channel')
    require(type(d['build_number']) is int and d['build_number']>=11,'bad build')
    require(isinstance(d['version'],str) and VERSION.fullmatch(d['version']),'bad version')
    require(isinstance(d['sha256'],str) and SHA.fullmatch(d['sha256']),'bad digest')
    return d
def signature(p,sig,pem):
    raw=base64.b64decode(sig.read_text().strip(),validate=True)
    require(len(raw)==64,'wrong signature length')
    with tempfile.TemporaryDirectory() as t:
        f=Path(t)/'signature'; f.write_bytes(raw)
        subprocess.run(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(pem),'-in',str(p),'-sigfile',str(f)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def qualify(a):
    require(COMMIT.fullmatch(a.source) and a.source==a.reviewed_main==a.validation_source,'source mismatch')
    require(type(a.qa_run) is int and a.qa_run>0,'missing verified validation run')
    require(SHA.fullmatch(a.original_ota_spki_sha256),'independent OTA pin missing')
    der=subprocess.check_output(['openssl','pkey','-pubin','-in',str(a.public_key),'-outform','DER'])
    require(hashlib.sha256(der).hexdigest()==a.original_ota_spki_sha256,'wrong original OTA key')
    signature(a.current,a.current_sig,a.public_key)
    signature(a.candidate,a.candidate_sig,a.public_key)
    old,new=manifest(a.current),manifest(a.candidate)
    require(new['build_number']>old['build_number'],'not a strictly newer build')
    require(tuple(map(int,new['version'].split('.')))>tuple(map(int,old['version'].split('.'))),'not a newer version')
    filename=f"sodfa-{new['version']}+{new['build_number']}.apk"
    require(a.apk.name==filename and digest(a.apk)==new['sha256'],'wrong APK file')
    # APK URL must be exactly the original channel and expected immutable filename.
    require(new.get('apk_url')==BASE+filename,'wrong candidate URL')
    out=subprocess.check_output([a.apksigner,'verify','--verbose','--print-certs',str(a.apk)],text=True)
    certs=re.findall(r'^Signer #\d+ certificate SHA-256 digest:\s*([a-fA-F0-9]{64})\s*$',out,re.M)
    require([c.lower() for c in certs]==[CERT],'wrong original APK cert or unexpected signers')
    require(a.package=='com.sodfa.sodfa' and a.actual_version==new['version'] and a.actual_build==new['build_number'],'wrong verified APK identity')
    print(json.dumps({'status':'qualified-offline-only','source':a.source,'validation_run':a.qa_run,'build':new['build_number'],'sha256':new['sha256']},sort_keys=True))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('current','current-sig','candidate','candidate-sig','public-key','apk'):p.add_argument('--'+name,type=Path,required=True)
    for name in ('source','reviewed-main','validation-source','original-ota-spki-sha256','apksigner','package','actual-version'):p.add_argument('--'+name,required=True)
    for name in ('qa-run','actual-build'):p.add_argument('--'+name,type=int,required=True)
    qualify(p.parse_args())
