"""The Feeder's two YouTube chores for stored videos: add one from a link, and refresh them all."""
import logging

from feeder import importer, youtube
from feeder.app_client import AppClient, AppError

log = logging.getLogger("feeder.videos")


def add_video(client: AppClient, link: str, category: str) -> None:
    """Upload one video from a YouTube link. Raises AppError or YouTubeError, uploading nothing, if it cannot be added."""
    video_id = youtube.extract_video_id(link)
    if video_id is None:
        raise AppError("that is not a valid YouTube video link")
    if category not in client.fetch_categories():
        raise AppError(f"the App has no Category named {category!r}")
    if video_id in client.fetch_known_ids(videos_only=True):
        raise AppError("that video is already in the Catalog")
    details = youtube.fetch_details([video_id]).get(video_id)
    if details is None:
        raise AppError("that is not a public YouTube video")
    if not details.embeddable:
        raise AppError("that video cannot be embedded, so it cannot be added")
    client.upload([importer.build_video_row(video_id, details, category, None)], [])
    print(f"Added {video_id}: {details.title}")


def refresh_row(video_id: str, details: youtube.VideoDetails | None) -> dict:
    """An update row: the new details, or only the unavailable flag when YouTube no longer serves the video."""
    if details is None or not details.embeddable:
        return {"youtube_id": video_id, "unavailable": True}
    row = importer.build_video_row(video_id, details, "", None)
    del row["category"]  # the owner's refiling stays as it is
    return {**row, "unavailable": False}


def refresh_all(client: AppClient) -> None:
    """Re-fetch every stored video and upload the changes. Raises AppError if any YouTube batch failed."""
    ids = client.fetch_known_ids(videos_only=True)
    failed = []
    step = youtube.MAX_IDS_PER_CALL
    for number, offset in enumerate(range(0, len(ids), step), start=1):
        batch = ids[offset:offset + step]
        try:
            log.debug("trying: found = youtube.fetch_details(batch)")
            found = youtube.fetch_details(batch)
        except youtube.YouTubeNotConfigured as exc:
            log.error("refresh stopped: %s", exc)
            raise  # a missing key fails every batch the same way: stop now
        except youtube.YouTubeError as exc:
            log.error("refresh batch %d failed (%d videos, first id %s): %s", number, len(batch), batch[0], exc)
            failed.append(number)
            continue
        client.upload([refresh_row(video_id, found.get(video_id)) for video_id in batch], [])
    print(f"Refreshed {len(ids)} videos.")
    if failed:
        raise AppError(f"refresh batches {failed} failed; run it again")
