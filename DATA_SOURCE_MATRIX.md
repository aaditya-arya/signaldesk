# Commodity source and freshness matrix

Status reflects repository integration on 22 December 2026. Source access and publication lag can change.

| Input | Source in current code | Cadence and evidence state |
| --- | --- | --- |
| Four MCX contracts | Angel One SmartAPI FULL quotes | REST poll at most every 30 seconds in MCX hours. Quote timestamp and acquisition time retained. No WebSocket, quote volume or open interest analysis yet. |
| Natural gas weather, HDD/CDD | Open-Meteo GFS and ECMWF runs | Model release checks and derived population-weighted demand revisions. Initialization time is distinct from independently verified public availability. |
| Natural gas storage | Official EIA weekly CSV | Week ending, EIA release time, Bcf, five-year reference and prior surplus retained. |
| Gas production, consumption, LNG exports | EIA monthly Open Data series | Last fetched September 2026 values. Bcf/day is month-total divided by days. Daily production and LNG feedgas remain missing. |
| Pipeline and LNG operator disruption | Freeport/Cheniere feeds, EIA/NHC news | Source assertions and collection times retained. Coverage is incomplete. |
| Crude inventories and refined products | EIA weekly report | Weekly, with separate pre-release expectation if captured. |
| WTI, Brent, USD and real yields | FRED series in commodity_sources | Delayed daily reference. Not exchange-live futures. |
| OPEC decisions, sanctions and geopolitics | OPEC release page, OFAC, EIA and permitted news feeds | Source-specific timestamps and citations required. Shipping, Russia, Iran/Israel and China coverage is incomplete. |
| Gold | FRED real yields, broad USD, Fed feed, CFTC positioning | DXY, ETF flows, central-bank purchases, rate-cut odds, NFP and complete CPI/PCE release analysis remain unverified. |
| Silver | Gold macro context plus copper and CFTC | Gold/silver ratio, solar, China PMI, industrial production, COMEX inventories, mines and ETF flows remain unverified. |

Each dashboard observation should carry its source, period, publication assertion, acquisition time, units, update cadence and freshness. Missing fields must display as unavailable. The implementation does not yet normalize that complete schema for every source.
