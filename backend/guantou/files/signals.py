from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .assets import retire_replaced_reference, sync_recording_reference
from .models import MediaReference


@receiver(
    post_save, sender="guantou.Recording", dispatch_uid="files.sync_recording_reference"
)
def recording_saved(sender, instance, raw=False, **kwargs):
    if not raw:
        sync_recording_reference(instance)


@receiver(
    post_delete,
    sender="guantou.Recording",
    dispatch_uid="files.remove_recording_reference",
)
@transaction.atomic
def recording_deleted(sender, instance, **kwargs):
    retire_replaced_reference(MediaReference.Kind.RECORDING, instance.pk)


@receiver(
    post_delete, sender="user.UserInfo", dispatch_uid="files.remove_avatar_reference"
)
@transaction.atomic
def user_info_deleted(sender, instance, **kwargs):
    retire_replaced_reference(MediaReference.Kind.AVATAR, instance.pk)
