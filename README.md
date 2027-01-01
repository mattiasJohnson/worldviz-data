# worldviz-data

The facts behind [WorldViz](https://worldviz.mattias.tech): who leads each country, its parties and coming elections, economy, trade, energy, people and resources. Every fact is a row in a markdown table with a source.

**This is the source of truth.** The website only shows what is here.

| Folder | What it holds |
|---|---|
| `wiki/countries/` | One page per country, former states included |
| `wiki/territories/` | Places that another country governs, such as Greenland |
| `wiki/regions/` | Regions inside a country, such as the German states |
| `wiki/disputed.md` | Places that more than one state claims |
| `wiki/relations/` | Pages about two countries, written only after the owner accepts a request |
| `series/` | Yearly figures, such as GDP and population |
| `borders/` | Shapes from 1886 onwards, and the list of key countries |
| `swedish/` | Swedish words for places, offices, parties and labels |
| `review/` | Where the sources disagree with the wiki |
| `backend/` | How to add the inbox, where visitors' flags and requests wait for the owner |
| `worldviz/` | The tools that update, check and build |

## Use it

You need Python 3.11 or newer. There is nothing to install.

```
python3 -m worldviz check     # is every fact well formed and sourced?
python3 -m worldviz update    # fetch the public databases
python3 -m worldviz verify    # are the quoted words still on the source pages?
```

How to update the data, by hand or with an agent: [AGENTS.md](AGENTS.md). What each source allows: [LICENCES.md](LICENCES.md). For new indicators, their definitions and sources, and the next data gaps, see [DATA-GAPS.md](DATA-GAPS.md).

## Every week

Claude reads a small part of the wiki again, confirms who leads the key countries and fills a few gaps. The steps and limits are in [WEEKLY.md](WEEKLY.md); change that file to change the check.

## Every night

The job [Nightly update](https://github.com/mattiasJohnson/worldviz-data/actions/workflows/update.yml) runs `python3 -m worldviz nightly`: it fetches the databases, checks everything and publishes what may publish by itself. A change of leader, a border change and other sensitive news waits instead. Then an [issue](https://github.com/mattiasJohnson/worldviz-data/issues) asks the owner, who answers `publish` to let it through.

`review/last-run.json` says when each database last answered. If one is silent for more than a week, the job fails, so GitHub sends a mail.

The same command works on a server or in a session: it only makes commits, on `main` and on the branch `waiting`, and leaves the pushing to you.

The website is made from this repository with `python3 -m worldviz build`. Its own design files are kept elsewhere; `WORLDVIZ_VIEW` names their folder and `WORLDVIZ_DIST` the folder for the result. `WORLDVIZ_WIKI_URL` gives the wiki an address of its own.
