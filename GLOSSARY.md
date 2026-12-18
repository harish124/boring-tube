# boring-tube

A deliberately boring way to find and watch YouTube videos: plain text lists, small pages, nothing built to keep a viewer scrolling.

## Language

**Catalog**:
The collection of **Videos** boring-tube knows about, each filed under one **Category**. Browsing and **Search** only ever look inside the **Catalog**.
_Avoid_: Library, index, feed

**Video**:
A public YouTube video in the **Catalog**, played through YouTube's own player on its **Video page**.
_Avoid_: Clip, post

**Category**:
A named group of **Videos** in the **Catalog**. **Labelling** names it freely; the **App** creates it the first time a **Video** is labelled with it, and the owner can rename or merge it in admin. Viewers see it only as a column in the **Listing**; there are no category pages.
_Avoid_: Topic, channel, recommendation

**Miscellaneous**:
The built-in **Category** that holds a newly imported **Video** when **Labelling** finds no topic that fits; the owner can refile it later.
_Avoid_: Unsorted, inbox, pending, uncategorized

**Labelling**:
Claude naming exactly one **Category** for a newly imported **Video**, from its Hacker News title alone, before any YouTube lookup. A label is saved and never asked for twice.
_Avoid_: Tagging, classifying, auto-categorising

**App**:
The hosted boring-tube website. It serves the **Catalog** to viewers and stores what the **Feeder** uploads.
_Avoid_: Server, backend, site

**Feeder**:
The separate program on the owner's Mac that finds new **Videos** on Hacker News, runs **Labelling** and uploads the results to the **App**. Run by hand until **launchd** is set up.
_Avoid_: Import job, Importer, script, pipeline, cron

**Run history**:
What the **Feeder** remembers between runs: when the last run succeeded, and how many times **Labelling** has failed for each video. Kept on the owner's Mac; the **App** never sees it.
_Avoid_: Checkpoint, state

**Upload contract**:
The agreement between the **Feeder** and the **App** on what an upload may contain: which fields a **Video** row carries, how many rows one upload holds, and how many failed **Labelling** attempts before a video is set aside. Defined once; both sides follow it.
_Avoid_: Schema, API spec, protocol

**Import token**:
A secret the owner creates in the **App**'s admin that lets the **Feeder** upload for one day. Shown once, then it expires.
_Avoid_: API key, password, credential

**launchd**:
The macOS scheduler that would start the **Feeder** on a schedule, such as monthly. Not set up yet.
_Avoid_: Cron

**Search**:
A viewer's query matched against **Video** titles in the **Catalog**, ignoring case, forgiving small typos and filler words like "how" and "to"; a title needs at least half the query's words, and exact matches, then more matching words, come first in **Default order**. Results appear as a **Listing**.
_Avoid_: Discover, explore

**Listing**:
A plain-text, paginated list of **Videos**: the **Videos** matching a **Search**; the home page shows only the search bar and an empty table until one is made. Never shows thumbnails.
_Avoid_: Feed, grid, timeline

**Listing row**:
One **Video** in a **Listing**, showing title, **Category**, duration, views, likes and upload date.
_Avoid_: Card, tile, thumbnail

**Page**:
The fixed number of **Listing rows** shown at once, 5 or 10 as the viewer chooses (default 5).
_Avoid_: Batch, chunk

**Pager**:
The numbered control for moving between **Pages**, showing a sliding window of 10 page numbers.
_Avoid_: Load more, infinite scroll

**Video page**:
The page for one **Video**: player, title, upload date, views, likes and a plain-text description. No comments, no recommendations.
_Avoid_: Watch page, player page

**Default order**:
Newest first, ties broken by most likes. A viewer can instead sort the **Listing** by any column, either direction.
_Avoid_: Ranking, relevance, trending
