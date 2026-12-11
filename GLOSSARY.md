# boring-tube

A deliberately boring way to find and watch YouTube videos: plain text lists, small pages, nothing built to keep a viewer scrolling.

## Language

**Listing**:
A plain-text, paginated list of **Videos** shown for browsing or for a **Search**. Never shows thumbnails.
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

**Search**:
A viewer's query for **Videos**, matched against titles; results appear as a **Listing**.
_Avoid_: Discover, explore

**Video**:
A YouTube video played through YouTube's own player on its own **Video page**.
_Avoid_: Clip, post

**Video page**:
The page for one **Video**: player, title, upload date, views, likes and a plain-text description. No comments, no recommendations.
_Avoid_: Watch page, player page

**Default order**:
Newest first, ties broken by most likes. A viewer can instead sort the **Listing** by any column, either direction.
_Avoid_: Ranking, relevance, trending

**Topic**:
A hand-picked, fixed query a viewer can choose instead of typing a **Search**; opening one shows its **Listing**. The site has no homepage feed.
_Avoid_: Category, channel, recommendation
