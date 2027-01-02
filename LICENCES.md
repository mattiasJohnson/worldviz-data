# Where the data comes from and what its owners ask

Our reading of the published terms, not legal advice.

| Source | Used for | Terms |
|---|---|---|
| [CShapes 2.0](https://icr.ethz.ch/data/cshapes/) | `borders/countries.json` | CC BY-NC-SA 4.0. Non-commercial. Changed versions keep this licence. |
| [Inter-Parliamentary Union, Parline](https://data.ipu.org) | Rows marked `feed:ipu` | CC BY-NC-SA 4.0. Non-commercial, free to the public. |
| [Wikidata](https://www.wikidata.org/wiki/Wikidata:Licensing) | Rows marked `feed:wikidata` | CC0 |
| [Wikimedia Commons](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia) | Photos of leaders in `people/photos/` | Each photo has its own terms: public domain, CC0, CC BY, CC BY-SA or a government's open licence. `people/photos.csv` names the photographer and the licence, and so does the page that shows it. Nothing else is used. |
| [World Bank, World Development Indicators](https://data.worldbank.org/summary-terms-of-use) | Economy, demographics, energy use, CO₂ | CC BY 4.0, each indicator checked on its own: some belong to others. See [individual indicator metadata and upstream providers](DATA-GAPS.md#newly-added-world-development-indicators) for the additional World Development Indicators |
| [UN DESA World Population Prospects 2024](https://population.un.org/wpp/) | Historical population estimates in `series/population.csv` | CC BY 3.0 IGO; attribution to UN DESA Population Division. No projections. See [sources and methods](HISTORICAL-SOURCES.md). |
| [UN Statistics Division National Accounts Estimates of Main Aggregates](https://data.un.org/Data.aspx?d=SNAAMA&f=grID%3A101%3BcurrID%3AUSD%3BpcFlag%3A0) | Missing nominal GDP and GDP per person observations | [UNdata terms](https://data.un.org/Host.aspx?Content=UNdataUse) permit copying and redistribution with attribution. |
| [Maddison Project Database 2023](https://doi.org/10.34894/INZBF2) | Historical population, historical GDP and GDP per person | CC BY 4.0; cite Bolt and Van Zanden (2024), and original papers for graphics or subsets of less than 12 countries. See [sources and original bibliography](HISTORICAL-SOURCES.md). |
| [Taiwan DGBAS](https://eng.stat.gov.tw/News_Content.aspx?n=4302&s=232171) | Taiwan nominal GDP and GDP per person | [OGDL-Taiwan 1.0](https://eng.stat.gov.tw/cp.aspx?n=2313); credit the Directorate-General of Budget, Accounting and Statistics. |
| [Ember, through Our World in Data](https://github.com/owid/energy-data) | Electricity | CC BY 4.0. Only 2000 onwards, because earlier years come from a stricter source. |
| [CEPII, BACI](https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37) | Trade | Etalab 2.0: credit |
| [Eurostat](https://ec.europa.eu/eurostat/help/copyright-notice) | GDP and population of German states and French overseas departments | Free with credit |
| [USGS Mineral Commodity Summaries](https://www.usgs.gov/centers/national-minerals-information-center) | Minerals | US public domain |
| [CIA World Factbook](https://github.com/factbook/factbook.json), last edition | Languages, religions, ethnic groups, oil, gas, coal, capitals, area, soldiers, military spending, and figures for places the World Bank leaves out | US public domain |
| [Natural Earth](https://www.naturalearthdata.com/about/terms-of-use/) | Shapes of disputed places, German states, Palestine and 22 small states (Antigua and Barbuda, Dominica, Grenada, Saint Kitts and Nevis, Saint Lucia, Saint Vincent and the Grenadines, Andorra, Liechtenstein, Monaco, San Marino, Vatican City, Seychelles, São Tomé and Príncipe, Kiribati, the Marshall Islands, Micronesia, Nauru, Palau, Samoa, Tonga, Tuvalu, Vanuatu) and 37 territories, which CShapes leaves out | Public domain |
| Wikipedia | Facts and short quotes as evidence, never its text | Facts are free. The text is CC BY-SA, which cannot be mixed with CC BY-NC-SA. |

Do not add UN Comtrade data: it may not be republished without permission. BACI is built from it and is free.

Do not add military spending from SIPRI, or from the World Bank, which passes on SIPRI's: no more than a tenth may be republished without permission. The World Bank's soldiers come from the IISS, on unclear terms.

Border shapes and party seats stay under CC BY-NC-SA 4.0 wherever they are reused. Everything else keeps the terms above.
