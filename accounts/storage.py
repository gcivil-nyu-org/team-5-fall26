"""Where profile photos are stored."""

from django.conf import settings
from django.core.files.storage import storages


def profile_photo_storage():
    """Keep profile photos where they survive deploys and can be served (#295).

    The deployed site runs without DEBUG, so Django does not serve ``/media/``,
    and Elastic Beanstalk replaces the app directory on every deploy. When event
    photos use S3, profile photos share that private bucket (under
    ``event_photos/profile_photos/``) and are linked with signed URLs. Local
    development keeps the default ``media/`` storage.
    """
    if settings.EVENT_PHOTO_STORAGE == "s3":
        return storages["event_photos_s3"]
    return storages["default"]


def clear_missing_profile_photos(user_model):
    """Forget photos whose files are gone, so the default avatar shows instead.

    Pictures uploaded before #295 were kept in the app directory and lost on the
    next deploy. A storage error leaves that user's photo unchanged.
    """
    storage = profile_photo_storage()
    cleared = 0
    users = user_model.objects.exclude(profile_photo="").only(
        "pk", "profile_photo", "profile_photo_crop"
    )
    for user in users.iterator():
        try:
            photo_missing = not storage.exists(user.profile_photo.name)
            crop_name = user.profile_photo_crop.name
            crop_missing = bool(crop_name) and not storage.exists(crop_name)
        except Exception:
            continue
        if photo_missing:
            user.profile_photo = ""
            user.profile_photo_crop = ""
        elif crop_missing:
            user.profile_photo_crop = ""
        else:
            continue
        user.save(update_fields=["profile_photo", "profile_photo_crop"])
        cleared += 1
    return cleared
