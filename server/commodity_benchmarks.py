"""Reference mappings for MCX research and exact-contract monitoring."""
BENCHMARKS = {
    'natural_gas': dict(name='NYMEX Henry Hub', code='NG', roots=['NATURALGAS','NATGASMINI'],
        global_unit='USD/MMBtu', mcx_quote_unit='INR/MMBtu', grams=None,
        mcx='https://www.mcxindia.com/products/energy/natural-gas',
        exchange='https://www.cmegroup.com/markets/energy/natural-gas/natural-gas.contractSpecs.html',
        secondary='European TTF and Asian LNG through US export demand'),
    'crude_oil': dict(name='NYMEX WTI', code='CL', roots=['CRUDEOIL','CRUDEOILM'],
        global_unit='USD/barrel', mcx_quote_unit='INR/barrel', grams=None,
        mcx='https://www.mcxindia.com/products/energy/crude-oil',
        exchange='https://www.cmegroup.com/markets/energy/crude-oil/light-sweet-crude.contractSpecs.html',
        secondary='Brent, freight and physical supply as global context'),
    'gold': dict(name='COMEX gold', code='GC', roots=['GOLD','GOLDM','GOLDTEN','GOLDPETAL','GOLDGUINEA'],
        global_unit='USD/troy oz', mcx_quote_unit='INR/10 g', grams=10,
        mcx='https://www.mcxindia.com/products/bullion/gold',
        exchange='https://www.cmegroup.com/markets/metals/precious/gold/specs',
        secondary='Global spot gold, FX and physical premiums'),
    'silver': dict(name='COMEX silver', code='SI', roots=['SILVER','SILVERM','SILVERMIC'],
        global_unit='USD/troy oz', mcx_quote_unit='INR/kg', grams=1000,
        mcx='https://www.mcxindia.com/products/bullion/silver',
        exchange='https://www.cmegroup.com/markets/metals/precious/silver/specs',
        secondary='Global spot silver, physical inventory and industrial demand'),
}


def asset_for_root(root):
    return next((asset for asset,entry in BENCHMARKS.items() if root in entry['roots']),None)


def daily_reference(context):
    fields=context.get('macro') or {}
    selected={}
    for series in ('DEXINUS','DHHNGSP','DCOILWTICO','DCOILBRENTEU'):
        if fields.get(series):
            selected[series]=fields[series]
    wti,brent=selected.get('DCOILWTICO'),selected.get('DCOILBRENTEU')
    if wti and brent and wti['period']==brent['period']:
        selected['brent_wti_spot_spread']={'period':wti['period'],
            'usd_per_barrel':round(brent['value']-wti['value'],3),
            'sources':[brent['source_url'],wti['source_url']]}
    fx=selected.get('DEXINUS')
    if fx:
        for series,unit in (('DHHNGSP','INR/MMBtu'),('DCOILWTICO','INR/barrel')):
            reference=selected.get(series)
            if reference and reference['period']==fx['period']:
                selected[series]={**reference,'indicative_fx_conversion':{
                    'value':round(reference['value']*fx['value'],3),'unit':unit,'fx_source':fx['source_url']}}
    return {'data_basis':'Dated daily reference observations. MCX and international futures expiries are separate.',
            'series':selected}
