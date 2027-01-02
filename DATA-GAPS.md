# Data coverage and next additions

WorldViz is already strong on political leadership, historical borders, international
memberships, trade and energy. The aim of the following additions is to make the
economic and social comparisons more meaningful. These are data gaps, not promises
that every suggested source may be republished.

## Newly added World Development Indicators

The first set is imported by `python3 -m worldviz update worldbank` into the annual
CSV files and latest available country/territory wiki rows. Each row points to
the country-specific indicator and includes the retrieval or feed-check date.
The metadata links below identify the indicator, full original data providers,
definitions and licence; the licence field in each of these 16 metadata records
was CC BY 4.0 when checked on 2026-12-28. See the World Bank's
[dataset terms](https://data.worldbank.org/summary-terms-of-use) and [LICENCES.md](LICENCES.md).
The imported figures are rounded by the existing World Bank feed. Years without
a value remain absent, including years before the country's recorded start.

| Series (in `series/`) | Indicator and metadata | Original sources (summary) | How to read it |
|---|---|---|---|
| `gdp-ppp` | [NY.GDP.MKTP.PP.KD](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/NY.GDP.MKTP.PP.KD) | World Bank International Comparison Program, Eurostat, OECD and IMF | Total output adjusted for price-level differences; constant 2021 international dollars |
| `gdp-per-person-ppp` | [NY.GDP.PCAP.PP.KD](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/NY.GDP.PCAP.PP.KD) | World Bank International Comparison Program, Eurostat, OECD and IMF | Output per person adjusted for price levels, not personal income; constant 2021 international dollars |
| `gdp-per-person-real` | [NY.GDP.PCAP.KD](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/NY.GDP.PCAP.KD) | National statistical offices, central banks, OECD and World Bank | Output per person at constant 2015 US-dollar prices; distinct from PPP and current US dollars |
| `gini` | [SI.POV.GINI](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/SI.POV.GINI) | World Bank Poverty and Inequality Platform (PIP), national surveys and Luxembourg Income Study | 0 = equality, 100 = maximum inequality; surveys may measure income or consumption, limiting comparability |
| `poverty` | [SI.POV.DDAY](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/SI.POV.DDAY) | World Bank PIP, national surveys and Luxembourg Income Study | Population below the international 3 dollars/day threshold in 2021 PPP, not a national poverty line |
| `government-debt` | [GC.DOD.TOTL.GD.ZS](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/GC.DOD.TOTL.GD.ZS) | IMF Government Finance Statistics | Central government debt as % of GDP, not general government debt; sparse and definitions can vary. Values below 0 or above 500 are mistakes at the source (Somalia, Sudan, Spain before 1990, Namibia 2012, Dominican Republic 2024) and are left out |
| `agriculture` | [NV.AGR.TOTL.ZS](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/NV.AGR.TOTL.ZS) | National accounts, OECD and World Bank | Agriculture, forestry and fishing value added as % of GDP |
| `industry` | [NV.IND.TOTL.ZS](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/NV.IND.TOTL.ZS) | National accounts and World Bank | Industry including construction as % of GDP |
| `manufacturing` | [NV.IND.MANF.ZS](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/NV.IND.MANF.ZS) | National accounts and World Bank | Manufacturing value added as % of GDP; included in industry, not additive to it |
| `services` | [NV.SRV.TOTL.ZS](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/NV.SRV.TOTL.ZS) | National accounts and World Bank | Services value added as % of GDP; taxes less subsidies on products can prevent sector shares from summing to 100 |
| `population-growth` | [SP.POP.GROW](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/SP.POP.GROW) | UN Population Division, national statistical offices and Eurostat | Annual percentage change in midyear population, including migration |
| `population-density` | [EN.POP.DNST](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/EN.POP.DNST) | FAO and World Bank | People per square kilometre of **land area**, not total area |
| `infant-mortality` | [SP.DYN.IMRT.IN](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/SP.DYN.IMRT.IN) | UN Inter-agency Group for Child Mortality Estimation (UNICEF, WHO, World Bank, UN) | Deaths before age one per 1,000 live births |
| `literacy` | [SE.ADT.LITR.ZS](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/SE.ADT.LITR.ZS) | UNESCO Institute for Statistics | Literacy rate among people aged 15 and over; definitions and survey years can differ |
| `internet-use` | [IT.NET.USER.ZS](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/IT.NET.USER.ZS) | International Telecommunication Union | Individuals using the internet as % of population |
| `energy-electricity-access` | [EG.ELC.ACCS.ZS](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/EG.ELC.ACCS.ZS) | World Bank SDG 7.1.1 Electrification Dataset | Population with electricity access, not electricity consumption or reliability |

The country-page facts and CSVs are ready for the wiki/build. The separate
website repository still needs to offer the new series as selectable map layers.

### Coverage at the initial import (2026-12-28)

Coverage is counted in the 217 current country/territory pages eligible for the
World Bank feed. This is not a claim that every location has recent data or that
the source covers every year between the earliest and latest observation.

| Series | Places with data | Yearly observations | First year | Latest year |
|---|---:|---:|---:|---:|
| [agriculture](series/agriculture.csv) | 205 | 8885 | 1960 | 2025 |
| [energy-electricity-access](series/energy-electricity-access.csv) | 214 | 6643 | 1990 | 2024 |
| [gdp-per-person-ppp](series/gdp-per-person-ppp.csv) | 199 | 6925 | 1990 | 2025 |
| [gdp-per-person-real](series/gdp-per-person-real.csv) | 212 | 11083 | 1960 | 2025 |
| [gdp-ppp](series/gdp-ppp.csv) | 199 | 6925 | 1990 | 2025 |
| [gini](series/gini.csv) | 171 | 2420 | 1963 | 2025 |
| [government-debt](series/government-debt.csv) | 107 | 1656 | 1989 | 2025 |
| [industry](series/industry.csv) | 207 | 8866 | 1960 | 2025 |
| [infant-mortality](series/infant-mortality.csv) | 196 | 10750 | 1960 | 2024 |
| [internet-use](series/internet-use.csv) | 213 | 6230 | 1990 | 2025 |
| [literacy](series/literacy.csv) | 169 | 1141 | 1970 | 2025 |
| [manufacturing](series/manufacturing.csv) | 203 | 8069 | 1960 | 2025 |
| [population-density](series/population-density.csv) | 215 | 11807 | 1961 | 2024 |
| [population-growth](series/population-growth.csv) | 216 | 12496 | 1961 | 2025 |
| [poverty](series/poverty.csv) | 171 | 2420 | 1963 | 2025 |
| [services](series/services.csv) | 204 | 8445 | 1960 | 2025 |

## Historical and missing population and GDP (2027-01-02)

[Sources, units, mapping rules, original citations and import instructions](HISTORICAL-SOURCES.md).
The supplemental import adds observations only where a country/year was missing;
new World Bank observations take precedence and the nightly updates retain earlier
supplements in the remaining gaps. Historical GDP estimates are exported separately
in 2011 international dollars, not merged into nominal GDP or 2021 PPP.

| Series | Observations added | Places receiving data | New total |
|---|---:|---:|---:|
| `population` | 5,026 | 137 | 18,339 |
| `gdp` | 728 | 45 | 11,996 |
| `gdp-per-person` | 733 | 45 | 12,025 |
| `gdp-maddison` | 12,017 | 167 | 12,017 |
| `gdp-per-person-maddison` | 12,193 | 167 | 12,193 |

Adds historical observations for Czechoslovakia, the Soviet Union, Yugoslavia,
Germany before 1945, East Germany, Austria-Hungary, the Kingdom of Serbia, Kingdom of Montenegro and the
Ottoman Empire, and fills the population series for the Caribbean Netherlands.
Taiwan now has published nominal GDP and GDP per person through 2025; UN national
accounts fill many earlier or stale values, including those for South Sudan and
North Korea. Some territories still lack comparable nominal figures; French
territories already covered by Eurostat have their separate euro series. The
separate website needs to offer the Maddison GDP layers with correct units and
original-source attribution. Earlier historical state coverage remains incomplete.

## Next priorities (not yet imported)

| Priority | Gap | Source to evaluate | Required work |
|---|---|---|---|
| High | Comparable government debt and fresher GDP where gaps remain | [IMF World Economic Outlook](https://data.imf.org/datasets/WEO) and national statistical offices | Check reuse terms; keep central and general government separate; distinguish actual figures from estimates and forecasts using the source's latest-actual metadata. |
| High | Political institutions, regime types, democracy, civil liberties | [V-Dem Country-Year dataset](https://www.v-dem.net/data/the-v-dem-dataset/) and constitutions | Expert-coded indices are not the same as formal constitutional government type. Verify dates and uncertainty. V-Dem uses [CC BY-SA 4.0](https://www.v-dem.net/about/faq/); keep its data/licence distinct from the NC-SA data and check compatibility before reuse. |
| High | Extend the historical GDP and population now imported from Maddison, especially remaining former states | [Maddison Project Database 2023](https://www.rug.nl/ggdc/historicaldevelopment/maddison/releases/maddison-project-database-2023?lang=en) | Explicitly map historical statistical entities to historical borders; keep the different price base distinct. CC BY 4.0; the project also requests citation of original papers for charting data or subsets of fewer than 12 countries. |
| High | Population projections, median age and detailed age structure (historical estimates now imported) | [UN World Population Prospects](https://population.un.org/wpp/) | Establish terms of reuse, release and scenario metadata; separate estimates from future projections, and avoid mixing variants. |
| Medium | Human development, schooling and inequality-adjusted HDI | [UNDP Human Development data and documentation](https://hdr.undp.org/data-center/documentation-and-downloads) | Check indicator-specific terms; preserve the index methodology/release (historical estimates may change across releases). |
| Medium | Refugees, asylum seekers and internally displaced people | [UNHCR Refugee Data Finder](https://www.unhcr.org/refugee-statistics/) | Confirm redistribution terms, use origin and destination separately, distinguish population stocks from annual flows and missing from zero. |
| Medium | Forest cover, land use, water access and sanitation | [FAOSTAT](https://www.fao.org/faostat/en/#data), [World Bank forest area](https://databank.worldbank.org/metadataglossary/world-development-indicators/series/AG.LND.FRST.ZS), [WHO/UNICEF JMP](https://washdata.org/) | Define environment and infrastructure views; check each indicator's licence and units. Do not silently classify forest coverage as economic activity. |
| Medium | Historical international memberships | Official membership lists: [UN](https://www.un.org/en/about-us/member-states), [WTO](https://www.wto.org/english/thewto_e/whatis_e/tif_e/org6_e.htm), [OECD](https://www.oecd.org/en/about/members-partners.html) | Verify accession, withdrawal and predecessor dates, update the permitted groups and coordinate the frontend controls before publication. |
| Medium | Bilateral trade history and product dependency | [CEPII BACI](https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37) (existing feed) | Keep yearly partner/product totals and directions instead of only the latest top ten. Distinguish merchandise trade from total goods and services. |
| Medium | Broader subnational coverage | [Eurostat regional statistics](https://ec.europa.eu/eurostat/web/regions), national statistical offices and licensed administrative boundaries | Start with countries for which boundary identifiers and statistics match. Document changing regional definitions. |

## Coverage and quality work

- Report missing and stale observations separately for every indicator. An old
  observation is still valid for its year, but should not look like a current value.
- Use explicitly defined fallback and source precedence rules. For example, the
  World Bank's South Sudan GDP observation is from 2015 in this snapshot, while
  Taiwan uses other sources for several indicators. Never change the reference
  year or overwrite a better-sourced manual correction just to fill a gap.
- Add an observation-status field before importing estimates/forecasts that
  cannot be distinguished by existing metadata. Do not present future estimates
  as measurements.
- Treat country and territory identifiers as time-dependent for historical data.
  Do not attach present-day territorial estimates to a former state's shape.
- Preserve the existing review and source rules; a published source can be
  licensed differently from the repository that uses it.

### Leadership gaps

Added 54 individually sourced head-of-state terms across Egypt, Greece, Portugal,
Germany before 1945, the Kingdom of Serbia, the Kingdom of Montenegro, Soviet
Russia, Yugoslavia and San Marino. These distinguish formal offices from real
power; existing feed rows and real-power timelines are left intact. For the
rotating Yugoslav presidency, consecutive terms ending on 15 May and beginning
on 16 May are represented with 16 May as the exclusive end. The 1991 vacancy is
left blank. The San Marino row identifies both joint Captains Regent; its
current source must be revisited at the next semester. All new manually written
leadership citations await the independent second check required by AGENTS.md.
