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
A named group of **Videos** in the **Catalog**; opening one shows its **Listing**. The site has no homepage feed.
_Avoid_: Topic, channel, recommendation

**Miscellaneous**:
The built-in **Category** that holds every newly imported **Video** until the owner files it under a topic **Category**.
_Avoid_: Unsorted, inbox, pending, uncategorized

**Search**:
A viewer's query matched against **Video** titles in the **Catalog**; results appear as a **Listing**.
_Avoid_: Discover, explore

**Listing**:
A plain-text, paginated list of **Videos** for a **Category** or a **Search**. Never shows thumbnails.
_Avoid_: Feed, grid, timeline

**Listing row**:
One **Video** in a **Listing**, showing title, duration, views, likes and upload date.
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
