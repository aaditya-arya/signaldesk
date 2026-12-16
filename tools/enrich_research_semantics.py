"""Local pretrained semantic assistance; numerical facts still require quoted evidence.

Embedding/prototype similarities are not calibrated event or reaction probabilities.
Only public model weights are downloaded; filing text stays on this machine.
"""
import hashlib
import json
import os
import time
from pathlib import Path
from urllib.request import urlopen

from server import research_store as store
from server.fundamental import ROOT,workbench

MODEL='sentence-transformers/all-MiniLM-L6-v2'
REVISION='1110a243fdf4706b3f48f1d95db1a4f5529b4d41'
PROTOTYPES={
 'confirmed_order_win':'The company has secured new confirmed orders and received a contract award for engineering procurement construction of transmission lines and substations.',
 'conditional_or_L1':'The company is the lowest bidder, has signed a nonbinding memorandum of understanding, or received conditional intent subject to approvals. A final contract has not been awarded.',
 'cancellation':'The customer has cancelled or terminated an existing contract or reduced the scope of previously awarded orders.',
 'amendment':'The customer has amended an existing contract, changing its value, execution schedule or scope of work.',
 'financial_results':'The company announced quarterly or annual financial results, revenue, earnings, debt, cash flow and order book.',
 'routine_disclosure':'Notice of a board meeting, trading window closure, shareholder administration, or routine statutory compliance.'}


def main():
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer
    from urllib.request import Request
    snapshot=ROOT/'runtime/models/minilm-onnx';snapshot.mkdir(parents=True,exist_ok=True)
    metadata_path=snapshot/'model-metadata.json'
    if metadata_path.exists():metadata=json.loads(metadata_path.read_text())
    else:
        with urlopen('https://huggingface.co/api/models/'+MODEL+'/revision/'+REVISION+'?blobs=true',timeout=30) as response:metadata=json.load(response)
        metadata_path.write_text(json.dumps(metadata),encoding='utf-8')
    if metadata['sha']!=REVISION:raise ValueError('Pinned model revision mismatch')
    def download(name):
        target=snapshot/name.replace('/','_')
        info=next(r for r in metadata['siblings'] if r['rfilename']==name)
        expected=info.get('lfs',{}).get('sha256')
        if target.exists() and (not expected or hashlib.sha256(target.read_bytes()).hexdigest()==expected):return target
        partial=target.with_suffix('.partial')
        for attempt in range(5):
            start=partial.stat().st_size if partial.exists() else 0
            try:
                headers={'Range':f'bytes={start}-'} if start else {}
                with urlopen(Request('https://huggingface.co/'+MODEL+'/resolve/'+REVISION+'/'+name,headers=headers),timeout=60) as response:
                    append=start and response.status==206
                    with partial.open('ab' if append else 'wb') as output:
                        while chunk:=response.read(65536):output.write(chunk)
                if expected and hashlib.sha256(partial.read_bytes()).hexdigest()!=expected:raise ValueError('Model checksum mismatch')
                partial.replace(target);return target
            except Exception:
                if attempt==4:raise
                time.sleep(2)
        raise RuntimeError('Model acquisition incomplete')
    model_path=download('onnx/model_quint8_avx2.onnx')
    tokenizer_path=download('tokenizer.json')
    tokenizer=Tokenizer.from_file(str(tokenizer_path));tokenizer.enable_truncation(max_length=256);tokenizer.enable_padding()
    options=ort.SessionOptions();options.intra_op_num_threads=2
    session=ort.InferenceSession(str(model_path),options,providers=['CPUExecutionProvider'])
    def encode(texts):
        result=[]
        for start in range(0,len(texts),16):
            enc=tokenizer.encode_batch(texts[start:start+16])
            data={'input_ids':np.array([x.ids for x in enc],dtype=np.int64),'attention_mask':np.array([x.attention_mask for x in enc],dtype=np.int64),'token_type_ids':np.array([x.type_ids for x in enc],dtype=np.int64)}
            hidden=session.run(None,{x.name:data[x.name] for x in session.get_inputs()})[0]
            mask=data['attention_mask'][:,:,None]
            pooled=(hidden*mask).sum(1)/np.maximum(mask.sum(1),1)
            pooled/=np.maximum(np.linalg.norm(pooled,axis=1,keepdims=True),1e-12)
            result.extend(pooled)
        return np.array(result)
    value=workbench();rows=value['events']
    if not rows:raise ValueError('Build real research events first')
    texts=[r['event']['economic_development'] for r in rows]
    embeddings=encode(texts)
    labels=list(PROTOTYPES)
    prototypes=encode(list(PROTOTYPES.values()))
    entries={}
    for row,vector in zip(rows,embeddings):
        scores=vector@prototypes.T
        order=scores.argsort()[::-1]
        entries[row['id']]={'text_sha256':store.fingerprint(row['event']['economic_development'].encode()),'embedding':vector.tolist(),
          'suggested_event_class':labels[int(order[0])], 'prototype_cosine':float(scores[order[0]]),
          'prototype_margin':float(scores[order[0]]-scores[order[1]]),'calibrated_probability':None,
          'method':'pretrained_encoder_prototype_assistance_not_financial_verification'}
    weights={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (model_path,tokenizer_path)}
    result={'model':MODEL,'revision':REVISION,'runtime':'ONNX Runtime CPU; quantized avx2 weights','license':'Apache-2.0 per model card','max_sequence_length':256,
       'weights_sha256':weights,'prototypes':PROTOTYPES,'entries':entries,'source_text_sent_to_external_inference':False,
       'limitation':'Generic sentence encoder, not a finance-trained fact verifier, generative LLM or calibrated classifier. Prototype rankings can be wrong. Pretrained model corpus may contain later information; retrospective semantic scores cannot certify point-in-time model availability.'}
    (ROOT/'runtime/historical/epc-semantics.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'model':MODEL,'revision':REVISION,'real_events_encoded':len(entries)}))


if __name__=='__main__':main()
