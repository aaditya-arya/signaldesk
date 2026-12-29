"""Install pinned quantized FinBERT with resumable ranges and upstream LFS hash check."""
import concurrent.futures
import hashlib
import json
import time
from pathlib import Path
from urllib.request import Request,urlopen
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'runtime/models/finbert-onnx'
REV='8f269abebfdd9009d7d9b5e96af7e5c6bfe50b20'
REPO='Xenova/finbert'
def main():
 OUT.mkdir(parents=True,exist_ok=True)
 installed=OUT/'PROVENANCE.json'
 if installed.exists():
  previous=json.loads(installed.read_text(encoding='utf-8'))
  if previous.get('revision')==REV and all((OUT/f['name']).exists() and hashlib.sha256((OUT/f['name']).read_bytes()).hexdigest()==f['sha256'] for f in previous.get('files',[])) and previous.get('files'):
   print(json.dumps({'installed':True,'cache_reused':True,'revision':REV}));return
 with urlopen(f'https://huggingface.co/api/models/{REPO}/tree/{REV}/onnx',timeout=20) as response:metadata=json.load(response)
 model=next(x for x in metadata if x['path']=='onnx/model_quantized.onnx');total=model['size'];chunk=2*1024*1024
 parts=OUT/'download-parts';parts.mkdir(exist_ok=True)
 prefix=OUT/'model_quantized.download'
 if prefix.exists():
  with prefix.open('rb') as f:
   for index in range(prefix.stat().st_size//chunk):
    block=f.read(chunk);target=parts/f'{index:03d}.part'
    if not target.exists():target.write_bytes(block)
 def fetch(index):
  first=index*chunk;last=min(total-1,first+chunk-1);target=parts/f'{index:03d}.part'
  if target.exists() and target.stat().st_size==last-first+1:return target
  url=f'https://huggingface.co/{REPO}/resolve/{REV}/onnx/model_quantized.onnx'
  partial=target.with_suffix('.partial')
  for attempt in range(5):
   received=partial.stat().st_size if partial.exists() else 0
   if received==last-first+1:partial.replace(target);return target
   try:
    with urlopen(Request(url,headers={'Range':f'bytes={first+received}-{last}'}),timeout=18) as response:
     if response.status!=206 or response.headers.get('Content-Range')!=f'bytes {first+received}-{last}/{total}':raise ValueError('Provider did not return requested model range')
     with partial.open('ab') as f:
      while block:=response.read(32768):f.write(block);f.flush()
    if partial.stat().st_size==last-first+1:partial.replace(target);return target
   except Exception:
    if attempt==4:raise
    time.sleep(1+attempt)
  raise ValueError('Incomplete model range')
 indices=list(range((total+chunk-1)//chunk))
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:paths=list(pool.map(fetch,indices))
 temp=OUT/'model.verified.download'
 with temp.open('wb') as f:
  for path in paths:f.write(path.read_bytes())
 sha=hashlib.sha256(temp.read_bytes()).hexdigest();expected=model.get('lfs',{}).get('oid')
 if not expected or sha!=expected:raise ValueError('Model differs from upstream LFS SHA-256')
 temp.replace(OUT/'model_quantized.onnx')
 records=[{'name':'model_quantized.onnx','sha256':sha,'bytes':total}]
 for name in ['tokenizer.json','config.json','tokenizer_config.json','special_tokens_map.json']:
  with urlopen(f'https://huggingface.co/{REPO}/resolve/{REV}/{name}',timeout=20) as response:raw=response.read(5000000)
  json.loads(raw);(OUT/name).write_bytes(raw);records.append({'name':name,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})
 (OUT/'PROVENANCE.json').write_text(json.dumps({'repository':REPO,'revision':REV,'upstream_base':'ProsusAI/finbert','files':records,'purpose':'supplementary financial text sentiment, not price forecasts'},indent=2))
 # These verified download chunks are no longer needed; retain model + provenance.
 for path in paths:path.unlink()
 parts.rmdir()
 print(json.dumps({'installed':True,'bytes':total,'sha256':sha}),flush=True)
if __name__=='__main__':main()
