# HARD Parks Equity v2

Builds on `HARD_Final_Deliverable` (one row per park, ACS + CalEnviroScreen in a 10-min walkshed).
v2 builds its own network walk and drive sheds, uses 2020 Census blocks to count only the
people actually inside each shed, adds income tiers relative to AMI, more demographics,
CFF/TPL-style park-access ("park-poor") measures, and an SPPR Community FactFinder replica.

## Run order

```
python scripts/00_park_inventory.py   # 132-park inventory (3/18/26 parks + edits + 9/20/26 amenity acres)
python scripts/01_build_sheds.py      # walk10, walk20, drive10 sheds (OSM, osmnx)
python scripts/02_census.py           # 2020 blocks + ACS 2020-2024 block groups for counties the sheds touch
python scripts/03_aggregate.py        # park x shed indicators
python scripts/04_sppr_halfmile.py    # SPPR / CFF half-mile replica
python scripts/05_district_access.py  # % of residents within a walk of a park + block-group park need
python scripts/06_dashboard_data.py   # package outputs for dashboard/
```

## Dashboard

Open `dashboard/index.html` directly in a browser (no server needed). Toggle Walk 10 / Walk 20 /
Drive 10, color parks by any indicator (darker = more need), filter by type or SPPR
park-poor, click a park to see all four service areas side by side, its SPPR half-mile numbers
and amenity acres. Layers: the selected park's service area, block-group park need, HARD
boundary. Rerun `06_dashboard_data.py` after changing any earlier step. The original
`HARD_Final_Deliverable/hard-parks-equity-dashboard` is left unchanged.

`01` can be limited to some sheds: `python scripts/01_build_sheds.py drive10`.
The first run downloads OpenStreetMap streets (walk ~4 min, drive ~25 min); later runs use the cache.

Setup: `pip install geopandas osmnx pygris python-dotenv requests` and copy `.env.example` to `.env`.
`CENSUS_API_KEY` is required (free: https://api.census.gov/data/key_signup.html). Never commit `.env`.
The Community FactFinder park layer for the study area is committed (`data/raw/parks/cff_parks_region.gpkg`);
`CFF_PARKS_SHP` is only needed to rebuild it from the statewide file.

**Live dashboard:** https://haywardrec.github.io/hard-parks-equity-grant/ (GitHub Pages, serves `dashboard/`).

## Settings (`config.py`)

| Setting | Value | Meaning |
|---|---|---|
| `WALK_SPEED_MPH` | 3.0 | 10 min = 0.5 mi (TPL convention) |
| `DRIVE_SPEED_FACTOR` | 0.7 | 70% of OSM speed limits, approximating typical traffic (1.0 = free-flow) |
| `ACS_YEAR` | 2024 | ACS 5-year 2020-2024 |
| `AMI_METRO_DIVISION` | 36084 | Oakland-Fremont-Berkeley Metro Division, median HH income $128,560 |
| `AMI_OVERRIDE` | None | Put HUD's published AMI here to use it instead |
| `SPPR_ACS_YEAR` | 2023 | CFF currently reports ACS 2019-2023 |

## Park inventory (132)

3/18/26 shapefile (131 parks, Eden Greenway as separate segments), minus Mia's Dream Park
(now part of Tennyson) and Skywest Golf Course, plus Alameda County Agricultural History
Center, Challenge Course and Evalyn Thomas Park. Amenity acres from the 9/20/26 file; Eden
Greenway's amenities are split across segments by area. Hayward Shoreline Interpretive
Center Open Space and Trails has no amenity data.

## Method

**Sheds.** Walk: street nodes within 40 m of the park boundary are entry points; shortest
paths out along OSM walkable streets at 3 mph; reached streets buffered 50 m. Drive: OSM
drivable roads at 70% of speed limits (to approximate traffic and signals); each 2020 block
is snapped to its nearest road node and is in the shed if a driver can reach the park from
there in time. A 10-min drive reaches ~4.6 mi (median). The 20-min drive shed was dropped
(too regional to describe a park's community).

**Census in a shed (dasymetric).** ACS block-group counts are split to 2020 blocks by each
block's 2020 population; blocks count by the share of their area inside the shed. Counts are
summed and shares recomputed. Assumes characteristics are uniform within a block group.

**Race & ethnicity.** ACS B03002, eight mutually exclusive groups that sum to 100%: Hispanic/Latino
(any race) and non-Hispanic White, Black, Asian, Native Hawaiian/Pacific Islander, American Indian/Alaska
Native, some other race, two or more races (`*_share` columns). People of color = everyone except
non-Hispanic White. Step 05 adds each group's district share and % within a 10-min walk of any park
(`race_ethnicity` in `district_access_summary.json`); the park-need layer carries block-group shares.
The dashboard shows a composition bar per service area beside the district baseline. AIAN, Pacific
Islander and some-other-race counts are small; their margins of error are large.

**Median income.** `median_hh_income` = median of pooled household-income brackets (B19001).
`median_hh_income_cff_style` = population-weighted mean of block-group medians (what CFF does).

**AMI tiers.** Households below 30/50/75/80/120% of AMI, from B19001 brackets (linear within
bracket). 75% AMI is TPL ParkServe's low-income definition; 30/50/80/120 are HUD tiers.

**CalEnviroScreen 4.0** is on 2010 tracts, so it is attached by location (block point in
tract polygon), then population-weighted.

**Park acres.** `all_park_acres_in_shed` = every Community FactFinder holding plus the HARD inventory (all agencies,
all access types, overlaps dissolved). `park_acres_per_1000` and `park_poor_lt3` use it.
`hard_park_acres_in_shed` = HARD parks only. Ratios are blank for sheds with < 100 residents.

**SPPR replica (04).** Half-mile circle around a point in the middle of each park, CFF's
method: ACS 2019-2023 block groups apportioned by area, all CFF holdings. Checked against
65 real CFF reports at the same pins: park-poor flag agrees 64/65; median difference ~1%
(population, poverty, acres/1,000) and ~3% (income). Climate vulnerability is not computed.

**District access (05).** Network walking distance from each populated block to the nearest
park. `any_provider` = HARD parks except School Recreation Sites + all non-HARD CFF holdings
within 2 mi of the district. Park need (TPL approach): block groups with >= 25% of residents
outside a 10-min walk, ranked on density of unserved people, children, households < 75% AMI
and people of color; split into thirds.

## Outputs (`outputs/`)

| File | Contents |
|---|---|
| `park_indicators_long.csv` | one row per park x shed |
| `park_indicators_wide.csv` | one row per park; columns prefixed `walk10_`, `walk20_`, `drive10_`; amenity acres |
| `sppr_halfmile.csv` | SPPR/CFF half-mile replica + eligibility flags |
| `district_access_summary.json` | % of residents within 10/20-min walk (any provider / HARD only); walk access by race & ethnicity |
| `park_need_blockgroups.gpkg` | block-group park need map |
| `block_access.gpkg` | walking minutes to nearest park for every block |
| `sheds_*.geojson` | shed outlines (WGS84) for the dashboard |

## Caveats

- ACS block-group margins of error are large; small sheds (Shoreline sites) are noisy.
- Population placement uses 2020 blocks; growth since 2020 is under-weighted.
- Drive sheds use a flat 70% of speed limits, not real traffic data.
- CFF counts all holdings including restricted-access ones (e.g. golf courses).
- School Recreation Sites are excluded from district access (most are closed to the public), except El Rancho Verde Park.
