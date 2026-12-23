# worldviz-data

The facts behind [WorldViz](https://github.com/mattiasJohnson/WorldViz): who leads each country, its parties and coming elections, economy, trade, energy, people and resources. Every fact is a row in a markdown table with a source.

**This is the source of truth.** The website only shows what is here.

| Folder | What it holds |
|---|---|
| `wiki/countries/` | One page per country, former states included |
| `wiki/regions/` | Regions inside a country, such as the German states |
| `wiki/disputed.md` | Places that more than one state claims |
| `wiki/relations/` | Pages about two countries, written only after the owner accepts a request |
| `series/` | Yearly figures, such as GDP and population |
| `borders/` | Shapes from 1886 onwards, and the list of key countries |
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

To build the website, put the WorldViz repository beside this one:

```
python3 -m worldviz build     # writes ../WorldViz/dist
python3 -m worldviz serve     # http://localhost:8000
```

How to update the data, by hand or with an agent: [AGENTS.md](AGENTS.md). What each source allows: [LICENCES.md](LICENCES.md).

## Every night

The job [Nightly update](https://github.com/mattiasJohnson/worldviz-data/actions/workflows/update.yml) runs `python3 -m worldviz nightly`: it fetches the databases, checks everything and publishes what may publish by itself. A change of leader, a border change and other sensitive news waits instead. Then an [issue](https://github.com/mattiasJohnson/worldviz-data/issues) asks the owner, who answers `publish` to let it through.

`review/last-run.json` says when each database last answered. If one is silent for more than a week, the job fails, so GitHub sends a mail.

The same command works on a server or in a session: it only makes commits, on `main` and on the branch `waiting`, and leaves the pushing to you.

If the two repositories are not side by side, set `WORLDVIZ_VIEW` to the `view` folder and `WORLDVIZ_DIST` to where the site should go.
