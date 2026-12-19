from uuid import UUID

from django.test import SimpleTestCase
from django.urls import Resolver404, resolve, reverse

from files.recording_media import recording_media
from user.view import wechat_bridge
from user.view.manage import ManagePassword


class RouteBoundaryTests(SimpleTestCase):
    def test_account_aliases_keep_their_namespaces_and_login_only_actions(self):
        for prefix in ("users", "login"):
            match = resolve(f"/{prefix}/7/password")
            self.assertEqual(match.namespace, prefix)
            self.assertIs(match.func.view_class, ManagePassword)
            self.assertTrue(match.func.csrf_exempt)

        for endpoint, action in (
            ("confirm-bound", "bound"),
            ("confirm-register", "register"),
            ("bind-confirm", "bind"),
        ):
            match = resolve(f"/login/wechat/bridge/{endpoint}")
            self.assertIs(match.func, wechat_bridge.confirm)
            self.assertEqual(match.kwargs, {"action": action})
        with self.assertRaises(Resolver404):
            resolve("/users/wechat/bridge/confirm")

    def test_lexicon_extensions_and_root_resources_reverse_independently(self):
        for name, url in (
            ("lexicon:concept-details", "/lexicon/concepts/7/"),
            ("lexicon:concept-recommendations", "/concepts/7/recommendations/"),
            ("lexicon:entry-relations", "/entries/7/relations/"),
            ("entry-detail", "/entries/7/"),
            ("curation-action-detail", "/curation/actions/7/"),
        ):
            with self.subTest(name=name):
                self.assertEqual(reverse(name, kwargs={"pk": 7}), url)
                self.assertEqual(resolve(url).view_name, name)
        self.assertEqual(
            resolve("/concepts/7/recommendations/").kwargs,
            {"pk": 7, "recommend": True},
        )
        self.assertEqual(resolve("/entries/7.json").view_name, "entry-detail")

    def test_file_upload_alias_and_protected_download(self):
        self.assertEqual(reverse("managed-media-upload"), "/files/")
        self.assertIs(resolve("/files").func, resolve("/files/").func)
        self.assertEqual(resolve("/files").namespace, "files")
        asset = UUID(int=7)
        url = reverse("recording-media", kwargs={"asset_id": asset})
        self.assertEqual(url, f"/files/recording-media/{asset}/")
        self.assertIs(resolve(url).func, recording_media)
