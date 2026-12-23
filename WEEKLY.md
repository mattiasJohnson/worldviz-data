# The weekly check

A scheduled run by Claude follows these steps in the night before Monday morning. Change this file to change what it does. The rules in [AGENTS.md](AGENTS.md) apply throughout.

Keep it small. The limits below are the most one run may do, and doing less is fine. Do not start helpers (subagents), and do not run `update` or `nightly`: a GitHub job fetches the databases at 03:17 UTC every night. If it is past 03:00 UTC, finish what you have and leave the rest for next week.

This repository is public. Never write anything private in it, in a commit or in a pull request: no email address, and nothing about the owner. Commit as `Claude <noreply@anthropic.com>`.

## 1. Start

1. Start from the latest `main`. If last week's pull request, "Weekly wiki check: waiting for a yes", is still open, continue on its branch and merge `main` into it.
2. `python3 -m worldviz check` must report 0 errors. If it does not, report that and stop.
3. `python3 -m worldviz due` prints this week's work: who leads the key countries, 10 sources and 2 pages.

## 2. Check

1. **Second check.** `due` lists sources without one first. Facts written by an earlier run, those in the open pull request included, get theirs now. Never give one to a fact that you wrote in this run.
2. **Who holds office.** Compare the list from `due` with Wikipedia's [list of current heads of state and government](https://en.wikipedia.org/wiki/List_of_current_heads_of_state_and_government), one page for all countries. Open the country's own sources only where the two differ. The wiki's `Real power` can differ from the formal offices on purpose.
3. **Broken sources.** `python3 -m worldviz verify` opens every quoted source, which takes several minutes: run it in the background and do the next steps meanwhile. Error 429 means the site is busy: try that country once more with `verify <page>`. A refusal by this machine's own network is not a broken link either.
4. **Oldest sources.** Read the listed ones (at most 10). If the source still says what the row says, set the `(checked ...)` date to today.
5. **Two pages.** Read the listed pages for facts that are out of date, elections that have passed and text that does not match the tables.
6. **Gaps.** Fill at most 5, on those two pages or in the key countries, and only where a source says it plainly. Leave the `(checked ...)` part out.

Read pages as they are now, with `curl` or `verify`. A fetching tool that keeps stored copies can be weeks behind, so do not use it to decide who holds office today.

## 3. Publish

Split the changes into two:

- **May publish by itself:** new check dates, and a better source for a fact that stays the same.
- **Must wait for the owner:** everything else, including any new or changed row, a new page, a change of leader, borders and disputed places.

For the first part: commit it, `git fetch origin main`, rebase on it, and run `check` and `python3 -m worldviz review origin/main`. Push to `main` only if `check` reports 0 errors and `review` says "may publish by itself". If the push is refused because `main` moved, do this step again. Never force it.

For the second part: put it on your own branch and open one pull request, "Weekly wiki check: waiting for a yes", or update the one that is open. List each change in one line, with its source. Never merge it, and do not comment on issues.

## 4. Report

End with a short report to the owner, in plain language:

- what waits for a yes, first, with the link
- what was wrong and is now corrected
- what could not be checked

If nothing changed and nothing waits, one line is enough. Dates are `yyyy-MM-dd`.
