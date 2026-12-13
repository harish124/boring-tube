"""Labelling through import_hn. Algolia, videos.list and the Claude CLI are all stubbed at the edge."""
import json
import os
import subprocess
import tempfile
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase

from catalog.models import MISCELLANEOUS, Category, ParkedVideo, Video
from catalog.tests.fake_claude import FakeClaude
from catalog.tests.test_import_hn import FakeAlgolia, story, vid, watch
from catalog.tests.test_youtube import FakeYouTube, item

BATCH = 50  # labelling batch size from the ticket
MANY = 120  # 50 + 50 + 20


class Scripted(FakeClaude):
    """Fails the first `failures` calls with `text` (an is_error answer), then behaves like FakeClaude."""

    def __init__(self, failures, text="boom"):
        super().__init__()
        self.failures, self.text = failures, text

    def __call__(self, command, **kwargs):
        if len(self.calls) >= self.failures:
            return super().__call__(command, **kwargs)
        self.calls.append((command, kwargs))
        body = {"is_error": True, "result": self.text}
        return subprocess.CompletedProcess(command, 0, json.dumps(body), "")


class RawAnswer(FakeClaude):
    """Answers with the given raw `labels` rows, whatever their shape."""

    def __init__(self, rows):
        super().__init__()
        self.rows = rows

    def __call__(self, command, **kwargs):
        body = {"is_error": False, "result": "", "structured_output": {"labels": self.rows}}
        return subprocess.CompletedProcess(command, 0, json.dumps(body), "")


class RawBody(FakeClaude):
    """Prints `stdout` as the CLI's whole output, whatever its shape."""

    def __init__(self, stdout):
        super().__init__()
        self.stdout = stdout

    def __call__(self, command, **kwargs):
        return subprocess.CompletedProcess(command, 0, self.stdout, "")


class LabelTests(TestCase):
    def setUp(self):
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        env = {"YOUTUBE_API_KEY": "k", "HN_IMPORT_STATE_FILE": os.path.join(state_dir.name, "last")}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.music = Category.objects.create(name="Music")
        sleeper = mock.patch("catalog.labelling.sleep")  # retries never really wait
        self.sleep = sleeper.start()
        self.addCleanup(sleeper.stop)

    def waits(self):
        return [call.args[0] for call in self.sleep.call_args_list]

    def run_import(self, stories, items, claude):
        with mock.patch("catalog.hacker_news.urlopen", FakeAlgolia([stories])), \
                mock.patch("catalog.youtube.urlopen", FakeYouTube(items)), \
                mock.patch("catalog.claude_cli.subprocess.run", claude):
            call_command("import_hn", stdout=StringIO())

    def category_of(self, youtube_id):
        return Video.objects.get(youtube_id=youtube_id).category.name

    def test_video_is_stored_under_the_category_claude_chose(self):
        claude = FakeClaude({"aaaaaaaaaaa": "Music"})
        self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], claude)
        self.assertEqual(self.category_of("aaaaaaaaaaa"), "Music")

    def test_answer_naming_an_unknown_category_stores_nothing_and_creates_no_category(self):
        claude = FakeClaude({"aaaaaaaaaaa": "Cooking"})
        self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], claude)
        self.assertEqual(Video.objects.count(), 0)
        self.assertFalse(Category.objects.filter(name="Cooking").exists())

    def test_video_missing_from_the_answer_is_left_unstored(self):
        claude = FakeClaude(drop=["aaaaaaaaaaa"])
        self.run_import([story(watch("aaaaaaaaaaa")), story(watch("bbbbbbbbbbb"))],
                        [item("aaaaaaaaaaa"), item("bbbbbbbbbbb")], claude)
        self.assertEqual(list(Video.objects.values_list("youtube_id", flat=True)), ["bbbbbbbbbbb"])

    def test_titles_are_sent_in_batches_of_50_one_call_at_a_time(self):
        ids = [vid(n) for n in range(MANY)]
        claude = FakeClaude()
        self.run_import([story(watch(i)) for i in ids], [item(i) for i in ids], claude)
        self.assertEqual([len(claude.items(kwargs)) for _, kwargs in claude.calls], [BATCH, BATCH, MANY - 2 * BATCH])
        self.assertEqual(Video.objects.count(), MANY)

    def test_prompt_carries_the_hacker_news_title_and_the_youtube_title(self):
        claude = FakeClaude()
        hit = story(watch("aaaaaaaaaaa"))
        hit["title"] = "Show HN: a thing"
        self.run_import([hit], [item("aaaaaaaaaaa")], claude)
        self.assertEqual(claude.items(claude.calls[0][1]),
                         [{"id": "aaaaaaaaaaa", "hn_title": "Show HN: a thing", "youtube_title": "T aaaaaaaaaaa"}])

    def test_label_cli_and_model_come_from_the_environment(self):
        claude = FakeClaude()
        with mock.patch.dict(os.environ, {"LABEL_CLI": "pclaude", "LABEL_MODEL": "claude-haiku-5-5"}):
            self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], claude)
        command = claude.calls[0][0]
        self.assertEqual(command[0], "pclaude")
        self.assertEqual(command[command.index("--model") + 1], "claude-haiku-5-5")

    def test_cli_defaults_to_claude_and_runs_with_a_timeout_and_no_tools(self):
        claude = FakeClaude()
        with mock.patch.dict(os.environ, {"LABEL_CLI": "", "LABEL_MODEL": ""}):
            self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], claude)
        command, kwargs = claude.calls[0]
        self.assertEqual(command[0], "claude")
        self.assertNotIn("--model", command)
        self.assertEqual((command[command.index("--tools") + 1], kwargs["text"]), ("", True))
        self.assertIsInstance(kwargs["timeout"], int)

    def test_schema_limits_category_to_existing_names_including_miscellaneous(self):
        claude = FakeClaude()
        self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], claude)
        command = claude.calls[0][0]
        schema = json.loads(command[command.index("--json-schema") + 1])
        allowed = schema["properties"]["labels"]["items"]["properties"]["category"]["enum"]
        self.assertEqual(sorted(allowed), sorted(["Music", MISCELLANEOUS]))

    def test_non_zero_exit_stores_nothing(self):
        with self.assertRaises(CommandError):
            self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], FakeClaude(returncode=1))
        self.assertEqual(Video.objects.count(), 0)

    def test_is_error_stores_nothing(self):
        with self.assertRaises(CommandError):
            self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], FakeClaude(is_error=True))
        self.assertEqual(Video.objects.count(), 0)

    def scripted_run(self, claude, count=MANY):
        ids = [vid(n) for n in range(count)]
        self.run_import([story(watch(i)) for i in ids], [item(i) for i in ids], claude)

    def test_failed_call_is_retried_after_2_4_then_8_seconds(self):
        claude = Scripted(failures=3)
        self.scripted_run(claude, 1)
        self.assertEqual(self.waits(), [2, 4, 8])
        self.assertEqual((len(claude.calls), Video.objects.count()), (4, 1))

    def test_batch_failing_every_retry_is_skipped_and_later_batches_still_run(self):
        with self.assertRaises(CommandError):  # the run still ends non-zero
            self.scripted_run(Scripted(failures=4))  # first call plus its 3 retries
        self.assertEqual(self.waits(), [2, 4, 8])
        self.assertEqual(Video.objects.count(), MANY - BATCH)

    def test_usage_limit_stops_the_run_without_retrying(self):
        claude = Scripted(failures=99, text="Claude AI usage limit reached|1700000000")
        with self.assertRaises(CommandError):
            self.scripted_run(claude)
        self.assertEqual((len(claude.calls), self.sleep.call_count, Video.objects.count()), (1, 0, 0))

    def test_videos_youtube_rejected_are_never_labelled(self):
        claude = FakeClaude()
        self.run_import([story(watch("shortshorts"))], [item("shortshorts", contentDetails={"duration": "PT59S"})], claude)
        self.assertEqual(claude.calls, [])

    def run_dropping(self, drop=("aaaaaaaaaaa",)):
        claude = FakeClaude(drop=drop)
        self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], claude)
        return claude

    def test_a_skip_creates_a_parked_row_with_one_attempt(self):
        self.run_dropping()
        parked = ParkedVideo.objects.get(youtube_id="aaaaaaaaaaa")
        self.assertEqual((parked.error_code, parked.attempts), (ParkedVideo.ErrorCode.LABEL_SKIPPED, 1))

    def test_a_video_skipped_below_the_limit_is_sent_again_next_run(self):
        self.run_dropping()
        claude = self.run_dropping()
        self.assertEqual(len(claude.calls), 1)
        self.assertEqual(ParkedVideo.objects.get(youtube_id="aaaaaaaaaaa").attempts, 2)

    def test_a_video_labelled_on_a_retry_is_stored(self):
        self.run_dropping()
        self.run_dropping(drop=())
        self.assertEqual(self.category_of("aaaaaaaaaaa"), MISCELLANEOUS)

    def test_third_skip_keeps_it_parked_and_it_is_never_sent_again(self):
        for _ in range(3):
            self.run_dropping()
        claude = self.run_dropping()
        self.assertEqual(claude.calls, [])
        self.assertEqual(ParkedVideo.objects.get(youtube_id="aaaaaaaaaaa").attempts, 3)

    def test_unknown_category_counts_as_a_skip(self):
        self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], FakeClaude({"aaaaaaaaaaa": "Cooking"}))
        self.assertEqual(ParkedVideo.objects.get(youtube_id="aaaaaaaaaaa").attempts, 1)

    def test_youtube_rejection_is_parked_at_once_and_not_retried(self):
        rejected = [item("shortshorts", contentDetails={"duration": "PT59S"})]
        self.run_import([story(watch("shortshorts"))], rejected, FakeClaude())
        self.assertEqual(ParkedVideo.objects.get(youtube_id="shortshorts").error_code, ParkedVideo.ErrorCode.TOO_SHORT)
        claude = FakeClaude()
        self.run_import([story(watch("shortshorts"))], rejected, claude)
        self.assertEqual(claude.calls, [])

    def test_stored_videos_are_not_parked(self):
        self.run_dropping(drop=())
        self.assertFalse(ParkedVideo.objects.exists())

    def run_failing_first_batch(self):
        ids = [vid(n) for n in range(MANY)]
        with mock.patch("catalog.hacker_news.urlopen", FakeAlgolia([[story(watch(i)) for i in ids]])), \
                mock.patch("catalog.youtube.urlopen", FakeYouTube([item(i) for i in ids])), \
                mock.patch("catalog.claude_cli.subprocess.run", Scripted(failures=4)), \
                mock.patch("catalog.hn_state.write_last_run") as checkpoint:
            with self.assertRaises(CommandError):
                call_command("import_hn", "--incremental", stdout=StringIO())
        return checkpoint

    def test_batch_failing_every_retry_counts_no_skips_and_parks_nothing(self):
        self.run_failing_first_batch()
        self.assertFalse(ParkedVideo.objects.exists())

    def test_failed_batch_makes_the_run_fail_and_keeps_the_checkpoint(self):
        checkpoint = self.run_failing_first_batch()
        checkpoint.assert_not_called()
        self.assertEqual(Video.objects.count(), MANY - BATCH)

    def test_malformed_rows_are_ignored_and_count_as_a_skip(self):
        for rows in (["junk", None, 5], [{"id": ["a"], "category": MISCELLANEOUS}]):
            self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], RawAnswer(rows))
        self.assertEqual(ParkedVideo.objects.get(youtube_id="aaaaaaaaaaa").attempts, 2)

    def test_invalid_row_does_not_block_a_later_valid_row_for_the_same_id(self):
        rows = [{"id": "aaaaaaaaaaa", "category": "Cooking"}, {"id": "aaaaaaaaaaa", "category": "Music"}]
        self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], RawAnswer(rows))
        self.assertEqual(self.category_of("aaaaaaaaaaa"), "Music")

    def test_parked_ids_are_reported_apart_from_already_in_catalog(self):
        ParkedVideo.objects.create(youtube_id="aaaaaaaaaaa", error_code=ParkedVideo.ErrorCode.TOO_SHORT)
        out = StringIO()
        with mock.patch("catalog.hacker_news.urlopen", FakeAlgolia([[story(watch("aaaaaaaaaaa"))]])):
            call_command("import_hn", stdout=out)
        self.assertIn("already_in_catalog 0", out.getvalue())
        self.assertIn("parked 1", out.getvalue())

    def test_labels_that_is_not_a_list_counts_as_no_valid_rows(self):
        for rows in (None, 5, {"id": "aaaaaaaaaaa"}):
            self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], RawAnswer(rows))
        self.assertEqual(ParkedVideo.objects.get(youtube_id="aaaaaaaaaaa").attempts, 3)

    def test_json_that_is_not_an_object_is_a_cli_error_not_a_crash(self):
        for text in ("[]", "null", '"text"'):
            with self.assertRaises(CommandError):
                self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], RawBody(text))
        self.assertEqual(Video.objects.count(), 0)

    def test_skipped_id_that_youtube_now_rejects_is_parked_for_good(self):
        ParkedVideo.objects.create(youtube_id="shortshorts", error_code=ParkedVideo.ErrorCode.LABEL_SKIPPED)
        rejected = [item("shortshorts", contentDetails={"duration": "PT59S"})]
        self.run_import([story(watch("shortshorts"))], rejected, FakeClaude())
        self.assertEqual(ParkedVideo.objects.get(youtube_id="shortshorts").error_code, ParkedVideo.ErrorCode.TOO_SHORT)

    def test_successful_answer_mentioning_usage_limit_is_not_a_usage_limit(self):
        body = {"is_error": False, "result": "the usage limit reached text", "structured_output": {"labels": []}}
        self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], RawBody(json.dumps(body)))
        self.assertEqual(ParkedVideo.objects.get(youtube_id="aaaaaaaaaaa").attempts, 1)

    def test_answer_without_structured_output_mentioning_usage_limit_is_a_plain_error(self):
        body = {"is_error": False, "result": "usage limit reached"}
        with self.assertRaises(CommandError):
            self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], RawBody(json.dumps(body)))
        self.assertEqual(self.sleep.call_count, 3)  # retried, so not treated as a usage limit
