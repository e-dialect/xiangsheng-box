from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .assets import retire_replaced_reference, sync_recording_reference
from .illustrations import sync_illustration_reference, unbind_illustration
from .models import MediaIllustration, MediaReference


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


@receiver(
    post_save,
    sender=MediaIllustration,
    dispatch_uid="files.sync_illustration_reference",
)
def illustration_saved(sender, instance, raw=False, **kwargs):
    if not raw:
        sync_illustration_reference(instance)


@receiver(
    post_delete,
    sender=MediaIllustration,
    dispatch_uid="files.remove_illustration_reference",
)
@transaction.atomic
def illustration_deleted(sender, instance, **kwargs):
    retire_replaced_reference(instance.target_kind, instance.target_id)


@receiver(
    post_delete,
    sender="lexicon.Topic",
    dispatch_uid="files.remove_topic_illustration",
)
@transaction.atomic
def topic_deleted(sender, instance, **kwargs):
    unbind_illustration(MediaReference.Kind.TOPIC, instance.pk)


@receiver(
    post_delete,
    sender="guantou.Collection",
    dispatch_uid="files.remove_collection_illustration",
)
@transaction.atomic
def collection_deleted(sender, instance, **kwargs):
    unbind_illustration(MediaReference.Kind.COLLECTION, instance.pk)


@receiver(
    post_delete,
    sender="guantou.Concept",
    dispatch_uid="files.remove_concept_illustration",
)
@transaction.atomic
def concept_deleted(sender, instance, **kwargs):
    unbind_illustration(MediaReference.Kind.CONCEPT, instance.pk)
