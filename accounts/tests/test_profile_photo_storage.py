"""Profile photos are stored where the deployed site can serve them (#295)."""

from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.test import TestCase, override_settings

from accounts.models import User
from accounts.storage import clear_missing_profile_photos, profile_photo_storage

S3_STORAGES = {
    **settings.STORAGES,
    "event_photos_s3": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
}


class ProfilePhotoStorageTests(TestCase):
    """Choose the private photo bucket on S3 deployments and media/ otherwise."""

    def test_local_storage_uses_default_media_storage(self):
        with override_settings(EVENT_PHOTO_STORAGE="local"):
            self.assertIs(profile_photo_storage(), storages["default"])

    def test_s3_storage_uses_private_event_photo_bucket(self):
        with override_settings(
            EVENT_PHOTO_STORAGE="s3",
            EVENT_PHOTO_S3_BUCKET="test-photos",
            STORAGES=S3_STORAGES,
        ):
            self.assertIs(profile_photo_storage(), storages["event_photos_s3"])

    def test_profile_photo_fields_resolve_storage_through_the_helper(self):
        for name in ("profile_photo", "profile_photo_crop"):
            field = User._meta.get_field(name)
            self.assertIs(field._storage_callable, profile_photo_storage)


class ClearMissingProfilePhotosTests(TestCase):
    """Old pictures lost on deploy fall back to the default avatar."""

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        media = override_settings(MEDIA_ROOT=directory.name)
        media.enable()
        self.addCleanup(media.disable)
        self.storage = storages["default"]

    def make_user(self, username, photo="", crop=""):
        return User.objects.create_user(
            username,
            f"{username}@example.com",
            profile_photo=photo,
            profile_photo_crop=crop,
        )

    def save_file(self, name):
        return self.storage.save(name, ContentFile(b"picture"))

    def test_missing_photo_clears_photo_and_crop(self):
        crop = self.save_file("profile_photos/crops/kept-crop.jpg")
        user = self.make_user("lost", "profile_photos/gone.jpg", crop)

        self.assertEqual(clear_missing_profile_photos(User), 1)

        user.refresh_from_db()
        self.assertFalse(user.profile_photo)
        self.assertFalse(user.profile_photo_crop)

    def test_missing_crop_clears_only_the_crop(self):
        photo = self.save_file("profile_photos/kept.jpg")
        user = self.make_user("cropless", photo, "profile_photos/crops/gone.jpg")

        self.assertEqual(clear_missing_profile_photos(User), 1)

        user.refresh_from_db()
        self.assertEqual(user.profile_photo.name, photo)
        self.assertFalse(user.profile_photo_crop)

    def test_existing_files_and_users_without_photos_are_unchanged(self):
        photo = self.save_file("profile_photos/kept.jpg")
        crop = self.save_file("profile_photos/crops/kept.jpg")
        kept = self.make_user("kept", photo, crop)
        photo_only = self.make_user("photo-only", photo)
        self.make_user("no-photo")

        self.assertEqual(clear_missing_profile_photos(User), 0)

        kept.refresh_from_db()
        photo_only.refresh_from_db()
        self.assertEqual(kept.profile_photo.name, photo)
        self.assertEqual(kept.profile_photo_crop.name, crop)
        self.assertEqual(photo_only.profile_photo.name, photo)

    def test_storage_errors_leave_the_photo_unchanged(self):
        user = self.make_user("unreachable", "profile_photos/unknown.jpg")

        with patch.object(
            type(self.storage), "exists", side_effect=OSError("unreachable")
        ):
            self.assertEqual(clear_missing_profile_photos(User), 0)

        user.refresh_from_db()
        self.assertEqual(user.profile_photo.name, "profile_photos/unknown.jpg")
